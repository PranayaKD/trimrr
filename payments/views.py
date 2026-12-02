import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
import razorpay

from payments.services import (
    PaymentConfigError,
    PaymentError,
    PaymentOrderNotFoundError,
    PaymentOwnershipError,
    PaymentVerificationError,
    WebhookConfigError,
    confirm_razorpay_payment,
    create_pro_checkout_order,
    fail_unpaid_transaction,
    get_razorpay_client,
    verify_and_process_webhook,
)

logger = logging.getLogger('trimrr.payments')


@require_POST
@login_required
def create_checkout_session(request):
    """Create a server-priced Rs 399 Pro checkout order and render Razorpay modal config."""
    try:
        order_ctx = create_pro_checkout_order(request.user)
    except PaymentConfigError:
        messages.error(request, 'Payments are not configured on this server.')
        return redirect('pricing')
    except PaymentError as exc:
        logger.warning('Checkout initialization failed for user_id=%s: %s', request.user.id, exc)
        messages.error(request, 'Could not initiate payment. Please try again.')
        return redirect('pricing')
    except Exception:
        logger.exception('Unexpected Razorpay checkout error for user_id=%s', request.user.id)
        messages.error(request, 'Could not initiate payment. Please try again.')
        return redirect('pricing')

    razorpay_options = {
        'key': order_ctx['razorpay_key_id'],
        'amount': order_ctx['razorpay_amount'],
        'currency': order_ctx['currency'],
        'name': 'Trimrr Pro',
        'description': 'Annual Precision Links Pro Subscription',
        'image': 'https://img.icons8.com/color/512/url.png',
        'order_id': order_ctx['razorpay_order_id'],
        'prefill': {
            'name': request.user.username or '',
            'email': request.user.email or '',
        },
        'theme': {
            'color': '#0058be',
        },
    }

    context = {
        'razorpay_order_id': order_ctx['razorpay_order_id'],
        'razorpay_key_id': order_ctx['razorpay_key_id'],
        'razorpay_amount': order_ctx['razorpay_amount'],
        'razorpay_options': razorpay_options,
        'user': request.user,
    }
    return render(request, 'payments/checkout.html', context)


@require_POST
@login_required
def razorpay_callback(request):
    """Verify CSRF-protected browser payment callback, enforce ownership, and activate Pro."""
    payment_id = request.POST.get('razorpay_payment_id', '').strip()
    order_id = request.POST.get('razorpay_order_id', '').strip()
    signature = request.POST.get('razorpay_signature', '').strip()

    try:
        client = get_razorpay_client()
    except PaymentConfigError:
        messages.error(request, 'Payments are not configured on this server.')
        return redirect('pricing')

    if not order_id or not payment_id or not signature:
        if order_id:
            try:
                fail_unpaid_transaction(order_id, expected_user_id=request.user.id)
            except PaymentOwnershipError:
                pass
        messages.error(request, 'Invalid payment response returned.')
        return redirect('pricing')

    try:
        client.utility.verify_payment_signature({
            'razorpay_order_id': order_id,
            'razorpay_payment_id': payment_id,
            'razorpay_signature': signature,
        })
    except razorpay.errors.SignatureVerificationError:
        try:
            fail_unpaid_transaction(order_id, expected_user_id=request.user.id)
        except PaymentOwnershipError:
            logger.warning(
                'Foreign order signature failure rejected for user_id=%s',
                request.user.id,
            )
            messages.error(request, 'Invalid order context returned.')
            return redirect('pricing')

        messages.error(
            request,
            'Payment verification failed. If money was deducted, it will be refunded.',
        )
        return redirect('pricing')

    try:
        tx, newly_activated = confirm_razorpay_payment(
            order_id=order_id,
            payment_id=payment_id,
            signature=signature,
            expected_user_id=request.user.id,
        )
    except (PaymentOwnershipError, PaymentOrderNotFoundError):
        messages.error(request, 'Invalid order context returned.')
        return redirect('pricing')
    except PaymentVerificationError:
        messages.error(request, 'Payment verification failed. Please contact support.')
        return redirect('pricing')

    if newly_activated and tx.user.email:
        try:
            from core.tasks import send_welcome_email_task

            send_welcome_email_task.delay(tx.user.email, tx.user.username)
        except Exception:
            logger.warning(
                'Non-fatal upgrade notification dispatch failed for user_id=%s',
                tx.user_id,
            )

    messages.success(
        request,
        f'Payment successful! Welcome to the Pro tier, {tx.user.username}.',
    )
    return redirect('dashboard')


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """Fail-closed server-to-server Razorpay webhook using raw-body HMAC verification."""
    signature = request.headers.get('X-Razorpay-Signature', '')
    try:
        result = verify_and_process_webhook(request.body, signature)
    except WebhookConfigError:
        logger.error('Razorpay webhook invoked while RAZORPAY_WEBHOOK_SECRET is unset.')
        return JsonResponse({'error': 'Webhook secret is not configured.'}, status=503)
    except (PaymentVerificationError, PaymentOwnershipError) as exc:
        logger.warning('Rejected Razorpay webhook: %s', exc)
        return JsonResponse({'error': 'Invalid webhook payload or signature.'}, status=400)

    return JsonResponse({'status': result['status']}, status=200)
