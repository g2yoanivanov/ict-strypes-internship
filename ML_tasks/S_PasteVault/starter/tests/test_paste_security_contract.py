"""Acceptance checks: these SHOULD fail until the candidate implements endpoints."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from pastes.models import Paste

@pytest.mark.django_db
def test_private_paste_is_hidden_from_another_user():
    owner = get_user_model().objects.create_user(username='owner', password='password123!')
    stranger = get_user_model().objects.create_user(username='stranger', password='password123!')
    paste = Paste.objects.create(author=owner, title='Sensitive', content='Do not disclose', visibility='PRIVATE')
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION='Token ' + Token.objects.create(user=stranger).key)
    r = client.get(f'/api/v1/pastes/{paste.id}')
    assert r.status_code == 404
    assert 'Do not disclose' not in str(r.content)
