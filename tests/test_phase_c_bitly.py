"""Tests for Phase C Bitly parity: CustomDomain and team Workspace models."""
from django.db import IntegrityError
import pytest
from core.models import CustomDomain, Workspace, WorkspaceMembership


@pytest.mark.django_db
def test_custom_domain_normalizes_and_generates_verification_token(user_free):
    dom = CustomDomain.objects.create(owner=user_free, domain='Go.Trimrr.Example ')
    assert dom.domain == 'go.trimrr.example'
    assert dom.is_verified is False
    assert len(dom.verification_token) == 32


@pytest.mark.django_db
def test_workspace_membership_uniqueness(user_free, user_pro):
    ws = Workspace.objects.create(name='Growth Team', slug='growth-team', owner=user_free)
    WorkspaceMembership.objects.create(workspace=ws, user=user_free, role='owner')
    WorkspaceMembership.objects.create(workspace=ws, user=user_pro, role='member')
    assert ws.memberships.count() == 2

    with pytest.raises(IntegrityError):
        WorkspaceMembership.objects.create(workspace=ws, user=user_pro, role='admin')
