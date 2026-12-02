from decimal import Decimal
import json
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
import razorpay

from payments.models import PaymentTransaction, Subscription

logger = logging.getLogger('trimrr.payments')

PRO_PRICE_INR = Decimal('399.00')
PRO_PRICE_PAISE = 39900
PRO_CURRENCY = 'INR'
ALLOWED_WEBHOOK_EVENTS = frozenset({'payment.captured', 'order.paid'})


class PaymentError(Exception):
    """Base domain error for billing operations."""


class PaymentConfigError(PaymentError):
    """Raised when Razorpay API credentials are missing."""


class WebhookConfigError(PaymentError):
    """Raised when RAZORPAY_WEBHOOK_SECRET is unset."""


class PaymentOwnershipError(PaymentError):
    """Raised when a payment order does not belong to the requesting user."""


class PaymentVerificationError(PaymentError):
    """Raised when signature, payload, or payment ID verification fails."""


class PaymentOrderNotFoundError(PaymentVerificationError):
    """Raised when no PaymentTransaction matches the supplied order ID."""


def get_razorpay_client() -> razorpay.Client:
    """Instantiate a Razorpay client at call time using configured API credentials."""
    key_id = (getattr(settings, 'RAZORPAY_KEY_ID', '') or '').strip()
    key_secret = (getattr(settings, 'RAZORPAY_KEY_SECRET', '') or '').strip()
    if not key_id or not key_secret:
        raise PaymentConfigError('Razorpay API credentials are not configured.')
    return razorpay.Client(auth=(key_id, key_secret))


def create_pro_checkout_order(user) -> dict:
    """Create a fixed Rs 399.00 Razorpay order outside DB locks and record PaymentTransaction."""
    client = get_razorpay_client()
    order_payload = {
        'amount': PRO_PRICE_PAISE,
        'currency': PRO_CURRENCY,
        'receipt': f'receipt_pro_{user.id}_{int(timezone.now().timestamp())}',
        'payment_capture': '1',
    }
    razorpay_order = client.order.create(data=order_payload)
    order_id = (razorpay_order.get('id') or '').strip()
    if not order_id:
        raise PaymentError('Razorpay order response did not include an order ID.')

    PaymentTransaction.objects.create(
        user=user,
        razorpay_order_id=order_id,
        amount=PRO_PRICE_INR,
        status='created',
    )

    return {
        'razorpay_order_id': order_id,
        'razorpay_key_id': (getattr(settings, 'RAZORPAY_KEY_ID', '') or '').strip(),
        'razorpay_amount': PRO_PRICE_PAISE,
        'currency': PRO_CURRENCY,
    }


def confirm_razorpay_payment(
    order_id: str,
    payment_id: str,
    signature: str | None = None,
    expected_user_id: int | None = None,
) -> tuple[PaymentTransaction, bool]:
    """Atomically mark an order paid and activate 365-day Pro at most once."""
    normalized_order_id = (order_id or '').strip()
    if not normalized_order_id:
        raise PaymentOrderNotFoundError('Missing Razorpay order ID.')

    with transaction.atomic():
        try:
            tx = PaymentTransaction.objects.select_for_update().get(
                razorpay_order_id=normalized_order_id
            )
        except PaymentTransaction.DoesNotExist as exc:
            raise PaymentOrderNotFoundError('Unknown Razorpay order ID.') from exc

        if expected_user_id is not None and tx.user_id != expected_user_id:
            raise PaymentOwnershipError('Order does not belong to the authenticated user.')

        if tx.status == 'paid':
            return tx, False

        normalized_payment_id = (payment_id or '').strip() or None
        if not normalized_payment_id:
            raise PaymentVerificationError('Missing Razorpay payment ID.')

        duplicate_exists = (
            PaymentTransaction.objects.filter(razorpay_payment_id=normalized_payment_id)
            .exclude(pk=tx.pk)
            .exists()
        )
        if duplicate_exists:
            raise PaymentVerificationError('Razorpay payment ID is already bound to another order.')

        # Follow acyclic lock order: PaymentTransaction -> Subscription.
        sub, _ = Subscription.objects.select_for_update().get_or_create(
            user_id=tx.user_id,
            defaults={'plan': 'free'},
        )

        tx.razorpay_payment_id = normalized_payment_id
        if signature is not None:
            tx.razorpay_signature = signature
        tx.status = 'paid'
        tx.paid_at = timezone.now()

        try:
            tx.save(
                update_fields=[
                    'razorpay_payment_id',
                    'razorpay_signature',
                    'status',
                    'paid_at',
                    'updated_at',
                ]
            )
        except IntegrityError as exc:
            raise PaymentVerificationError('Duplicate Razorpay payment ID detected.') from exc

        sub.activate_pro()
        return tx, True


def fail_unpaid_transaction(order_id: str, expected_user_id: int | None = None) -> PaymentTransaction | None:
    """Transition an unpaid order from created to failed without ever downgrading paid orders."""
    normalized_order_id = (order_id or '').strip()
    if not normalized_order_id:
        return None

    with transaction.atomic():
        tx = (
            PaymentTransaction.objects.select_for_update()
            .filter(razorpay_order_id=normalized_order_id)
            .first()
        )
        if tx is None:
            return None
        if expected_user_id is not None and tx.user_id != expected_user_id:
            raise PaymentOwnershipError('Order does not belong to the authenticated user.')
        if tx.status == 'created':
            tx.status = 'failed'
            tx.save(update_fields=['status', 'updated_at'])
        return tx


def _extract_entity(container: dict, key: str) -> dict:
    section = container.get(key)
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise PaymentVerificationError(f'Invalid webhook {key} structure.')
    entity = section.get('entity')
    if entity is None:
        return {}
    if not isinstance(entity, dict):
        raise PaymentVerificationError(f'Invalid webhook {key} entity structure.')
    return entity


def verify_and_process_webhook(raw_body: bytes, signature: str) -> dict:
    """Verify raw-body Razorpay webhook HMAC fail-closed and idempotently confirm payment."""
    webhook_secret = (getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '') or '').strip()
    if not webhook_secret:
        raise WebhookConfigError('RAZORPAY_WEBHOOK_SECRET is not configured.')

    if not signature or not isinstance(signature, str):
        raise PaymentVerificationError('Missing X-Razorpay-Signature header.')

    try:
        raw_body_str = raw_body.decode('utf-8')
    except (AttributeError, UnicodeDecodeError) as exc:
        raise PaymentVerificationError('Invalid UTF-8 webhook body.') from exc

    try:
        client = get_razorpay_client()
    except PaymentConfigError:
        # Webhook HMAC uses only RAZORPAY_WEBHOOK_SECRET; avoid failing webhook-only setups.
        client = razorpay.Client(auth=('', ''))

    try:
        client.utility.verify_webhook_signature(raw_body_str, signature, webhook_secret)
    except razorpay.errors.SignatureVerificationError as exc:
        raise PaymentVerificationError('Invalid webhook signature.') from exc

    try:
        payload = json.loads(raw_body_str)
    except (ValueError, TypeError) as exc:
        raise PaymentVerificationError('Malformed webhook JSON payload.') from exc

    if not isinstance(payload, dict):
        raise PaymentVerificationError('Webhook JSON root must be an object.')

    event = payload.get('event')
    if event not in ALLOWED_WEBHOOK_EVENTS:
        return {'status': 'ignored', 'newly_activated': False}

    event_payload = payload.get('payload')
    if not isinstance(event_payload, dict):
        raise PaymentVerificationError('Missing webhook payload object.')

    payment_entity = _extract_entity(event_payload, 'payment')
    order_entity = _extract_entity(event_payload, 'order')
    if not payment_entity and not order_entity:
        raise PaymentVerificationError('Webhook payload lacks payment and order entities.')

    primary_entity = payment_entity or order_entity
    amount = primary_entity.get('amount')
    currency = primary_entity.get('currency')
    if (
        isinstance(amount, bool)
        or amount != PRO_PRICE_PAISE
        or currency != PRO_CURRENCY
    ):
        raise PaymentVerificationError('Webhook payment amount or currency mismatch.')

    if order_entity:
        order_amount = order_entity.get('amount')
        order_currency = order_entity.get('currency')
        if order_amount is not None and (isinstance(order_amount, bool) or order_amount != PRO_PRICE_PAISE):
            raise PaymentVerificationError('Webhook order amount mismatch.')
        if order_currency is not None and order_currency != PRO_CURRENCY:
            raise PaymentVerificationError('Webhook order currency mismatch.')

    order_id = (payment_entity.get('order_id') or order_entity.get('id') or '').strip()
    payment_id = (payment_entity.get('id') or '').strip()
    if not order_id or not payment_id:
        raise PaymentVerificationError('Webhook payload missing order_id or payment_id.')

    _, newly_activated = confirm_razorpay_payment(
        order_id=order_id,
        payment_id=payment_id,
        signature=None,
        expected_user_id=None,
    )
    return {'status': 'ok', 'newly_activated': newly_activated}
