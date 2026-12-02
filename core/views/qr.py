"""Public QR code generator and PNG streaming endpoints."""
from io import BytesIO

import qrcode
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render
from django.views import View

from core.services.validation import MAX_URL_LENGTH, validate_url_safety


def _build_qr_png_bytes(url, fill_color='black'):
    """Render a PNG QR code payload for a pre-validated destination URL."""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)

    img = qr.make_image(fill_color=fill_color, back_color='white')
    buffer = BytesIO()
    img.save(buffer, format='PNG')
    return buffer.getvalue()


class QRGeneratorView(View):
    """Public QR generator UI and attachment download handler."""

    template_name = 'qr_generator.html'

    def get(self, request):
        raw_url = request.GET.get('url')
        if 'download' in request.GET:
            is_safe, error_message = validate_url_safety(
                raw_url or '',
                request=request,
                max_length=MAX_URL_LENGTH,
            )
            if not is_safe:
                return HttpResponse(error_message or 'Invalid URL.', status=400)
            return self._generate_qr(raw_url.strip(), download=True)

        if raw_url is None or not raw_url.strip():
            return render(request, self.template_name, {'url': ''})

        cleaned_url = raw_url.strip()
        is_safe, error_message = validate_url_safety(
            cleaned_url,
            request=request,
            max_length=MAX_URL_LENGTH,
        )
        if not is_safe:
            messages.error(request, error_message)
            return render(
                request,
                self.template_name,
                {'url': '', 'error': error_message},
            )

        return render(request, self.template_name, {'url': cleaned_url})

    @staticmethod
    def _generate_qr(url, download=False):
        payload = _build_qr_png_bytes(url, fill_color='black')
        response = HttpResponse(payload, content_type='image/png')
        if download:
            response['Content-Disposition'] = 'attachment; filename="trimrr_qr.png"'
        return response


def qr_image_view(request):
    """Stream an inline QR PNG for a validated http/https URL."""
    raw_url = request.GET.get('url', '')
    is_safe, error_message = validate_url_safety(
        raw_url,
        request=request,
        max_length=MAX_URL_LENGTH,
    )
    if not is_safe:
        return HttpResponse(error_message or 'Invalid URL.', status=400)

    payload = _build_qr_png_bytes(raw_url.strip(), fill_color='#0058be')
    return HttpResponse(payload, content_type='image/png')
