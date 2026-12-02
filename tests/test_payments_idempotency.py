"""Tests for Razorpay checkout creation, callback ownership, raw-body HMAC webhooks, and Pro idempotency."""
from datetime import timedelta
import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

from django.test import override_settings
from django.utils import timezone
import pytest

from payments.models import PaymentTransaction, Subscription


def _sign_webhook(secret: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()


def _sign_payment(secret: str, order_id: str, payment_id: str) -> str:
    message = f'{order_id}|{payment_id}'.encode('utf-8')
    return hmac.new(secret.encode('utf-8'), message, hashlib.sha256).hexdigest()


@pytest.mark.django_db
@override_settings(RAZORPAY_KEY_ID='rzp_test_key', RAZORPAY_KEY_SECRET='rzp_test_secret')
def test_checkout_requires_post_and_creates_server_priced_order(client, user_free):
    """GET /payments/checkout/ returns 405; POST creates Rs 399.00 order and uses json_script cleanly."""
    client.force_login(user_free)

    get_resp = client.get('/payments/checkout/')
    assert get_resp.status_code == 405

    fake_rzp = MagicMock()
    fake_rzp.order.create.return_value = {'id': 'order_test_399_001'}

    with patch('payments.services.get_razorpay_client', return_value=fake_rzp):
        post_resp = client.post('/payments/checkout/', data={'amount': '1'})

    assert post_resp.status_code == 200
    call_payload = fake_rzp.order.create.call_args.kwargs['data']
    assert call_payload['amount'] == 39900
    assert call_payload['currency'] == 'INR'

    tx = PaymentTransaction.objects.get(razorpay_order_id='order_test_399_001')
    assert tx.user == user_free
    assert str(tx.amount) == '399.00'
    assert tx.status == 'created'

    html = post_resp.content.decode('utf-8')
    assert 'id="razorpay-checkout-config"' in html


@pytest.mark.django_db
@override_settings(
    RAZORPAY_KEY_ID='rzp_test_key',
    RAZORPAY_KEY_SECRET='rzp_test_secret',
    RAZORPAY_WEBHOOK_SECRET='whsec_test_secret',
)
def test_callback_ownership_bad_hmac_and_idempotent_webhook_activation(client, user_free, user_pro):
    """Enforce ownership on callback, protect paid rows from downgrades, and activate Pro strictly once."""
    tx = PaymentTransaction.objects.create(
        user=user_free,
        razorpay_order_id='order_idem_001',
        amount='399.00',
        status='created',
    )

    # Foreign user callback cannot capture or fail user_free's order.
    client.force_login(user_pro)
    foreign_resp = client.post(
        '/payments/callback/',
        data={
            'razorpay_order_id': tx.razorpay_order_id,
            'razorpay_payment_id': 'pay_foreign_001',
            'razorpay_signature': 'bad_sig',
        },
    )
    assert foreign_resp.status_code == 302
    tx.refresh_from_db()
    assert tx.status == 'created'

    # Legitimate user valid callback activates 365-day Pro once.
    client.force_login(user_free)
    valid_sig = _sign_payment('rzp_test_secret', tx.razorpay_order_id, 'pay_valid_001')
    ok_callback = client.post(
        '/payments/callback/',
        data={
            'razorpay_order_id': tx.razorpay_order_id,
            'razorpay_payment_id': 'pay_valid_001',
            'razorpay_signature': valid_sig,
        },
    )
    assert ok_callback.status_code == 302
    assert ok_callback.url.endswith('/dashboard/')

    tx.refresh_from_db()
    assert tx.status == 'paid'
    sub = Subscription.objects.get(user=user_free)
    assert sub.is_pro_active is True
    first_period_end = sub.current_period_end
    assert first_period_end > timezone.now() + timedelta(days=360)

    # Replay callback with bad signature does NOT downgrade 'paid' transaction.
    tampered_replay = client.post(
        '/payments/callback/',
        data={
            'razorpay_order_id': tx.razorpay_order_id,
            'razorpay_payment_id': 'pay_valid_001',
            'razorpay_signature': 'tampered_sig',
        },
    )
    assert tampered_replay.status_code == 302
    tx.refresh_from_db()
    assert tx.status == 'paid'

    # Duplicate valid callback leaves current_period_end unchanged (zero double extension).
    dup_callback = client.post(
        '/payments/callback/',
        data={
            'razorpay_order_id': tx.razorpay_order_id,
            'razorpay_payment_id': 'pay_valid_001',
            'razorpay_signature': valid_sig,
        },
    )
    assert dup_callback.status_code == 302
    sub.refresh_from_db()
    assert sub.current_period_end == first_period_end

    # Server webhook replay (payment.captured) verifies raw-body HMAC and stays idempotent.
    webhook_payload = {
        'event': 'payment.captured',
        'payload': {
            'payment': {
                'entity': {
                    'id': 'pay_valid_001',
                    'order_id': tx.razorpay_order_id,
                    'amount': 39900,
                    'currency': 'INR',
                }
            }
        },
    }
    raw_body = json.dumps(webhook_payload).encode('utf-8')
    wh_sig = _sign_webhook('whsec_test_secret', raw_body)
    wh_resp = client.post(
        '/payments/webhook/',
        data=raw_body,
        content_type='application/json',
        HTTP_X_RAZORPAY_SIGNATURE=wh_sig,
    )
    assert wh_resp.status_code == 200
    sub.refresh_from_db()
    assert sub.current_period_end == first_period_end


@pytest.mark.django_db
def test_webhook_fails_closed_without_secret_and_rejects_tampered_payload(client, user_free):
    """Unconfigured webhook returns 503; wrong HMAC or mismatched amount returns 400."""
    tx = PaymentTransaction.objects.create(
        user=user_free,
        razorpay_order_id='order_wh_002',
        amount='399.00',
        status='created',
    )
    body_obj = {
        'event': 'order.paid',
        'payload': {
            'payment': {'entity': {'id': 'pay_wh_002', 'order_id': tx.razorpay_order_id, 'amount': 39900, 'currency': 'INR'}},
            'order': {'entity': {'id': tx.razorpay_order_id, 'amount': 39900, 'currency': 'INR'}},
        },
    }
    raw_body = json.dumps(body_obj).encode('utf-8')

    with override_settings(RAZORPAY_WEBHOOK_SECRET=''):
        unconfigured = client.post(
            '/payments/webhook/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE='anything',
        )
        assert unconfigured.status_code == 503

    with override_settings(RAZORPAY_WEBHOOK_SECRET='whsec_strict'):
        tampered = client.post(
            '/payments/webhook/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE='0000invalid',
        )
        assert tampered.status_code == 400

        # Valid HMAC but wrong amount fails verification.
        underpaid_obj = {
            'event': 'payment.captured',
            'payload': {
                'payment': {'entity': {'id': 'pay_wh_bad', 'order_id': tx.razorpay_order_id, 'amount': 100, 'currency': 'INR'}}
            },
        }
        underpaid_raw = json.dumps(underpaid_obj).encode('utf-8')
        underpaid_sig = _sign_webhook('whsec_strict', underpaid_raw)
        wrong_amt = client.post(
            '/payments/webhook/',
            data=underpaid_raw,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=underpaid_sig,
        )
        assert wrong_amt.status_code == 400

        # Valid order.paid webhook captures and activates Pro cleanly.
        good_sig = _sign_webhook('whsec_strict', raw_body)
        ok_wh = client.post(
            '/payments/webhook/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=good_sig,
        )
        assert ok_wh.status_code == 200
        tx.refresh_from_db()
        assert tx.status == 'paid'
        assert Subscription.objects.get(user=user_free).is_pro_active is True
