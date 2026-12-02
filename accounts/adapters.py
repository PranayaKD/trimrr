"""Custom django-allauth account adapter."""
from allauth.account.adapter import DefaultAccountAdapter
from django.urls import reverse


class TrimrrAccountAdapter(DefaultAccountAdapter):
    """Normalize emails on allauth flows and keep app login/signup redirects."""

    def clean_email(self, email):
        cleaned = super().clean_email(email)
        return cleaned.strip().lower() if isinstance(cleaned, str) else cleaned

    def get_signup_redirect_url(self, request):
        return reverse('account_login')

    def get_login_redirect_url(self, request):
        return reverse('home')
