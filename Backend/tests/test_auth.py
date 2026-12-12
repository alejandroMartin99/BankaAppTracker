import time
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api import deps
from app.api.services.supabase.supabase_service import supabase_service
from app.core.config import settings

SECRET = "test-secret-with-enough-length-for-hs256"


def _token(exp_offset: int = 3600, **claims) -> str:
    payload = {
        "sub": "user-1",
        "email": "a@b.c",
        "aud": "authenticated",
        "exp": int(time.time()) + exp_offset,
        **claims,
    }
    return jwt.encode(payload, SECRET, algorithm="HS256")


def _cred(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


class _AuthSpy:
    def __init__(self, user=None):
        self.calls = 0
        self.user = user

    def get_user(self, token):
        self.calls += 1
        return SimpleNamespace(user=self.user)


@pytest.fixture
def auth_spy(monkeypatch):
    spy = _AuthSpy(SimpleNamespace(id="user-remote", email="r@b.c"))
    monkeypatch.setattr(supabase_service, "supabase", SimpleNamespace(auth=spy))
    return spy


def test_hs256_verified_locally_without_network(monkeypatch, auth_spy):
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", SECRET)
    user = deps.get_current_user(_cred(_token()))
    assert user == {"sub": "user-1", "email": "a@b.c"}
    assert auth_spy.calls == 0


def test_expired_token_rejected(monkeypatch, auth_spy):
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", SECRET)
    with pytest.raises(HTTPException) as exc:
        deps.get_current_user(_cred(_token(exp_offset=-60)))
    assert exc.value.status_code == 401
    assert auth_spy.calls == 0


def test_bad_signature_rejected(monkeypatch, auth_spy):
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", "another-secret-with-enough-length-xx")
    with pytest.raises(HTTPException) as exc:
        deps.get_current_user(_cred(_token()))
    assert exc.value.status_code == 401


def test_falls_back_to_supabase_without_secret(monkeypatch, auth_spy):
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", "")
    user = deps.get_current_user(_cred(_token()))
    assert user == {"sub": "user-remote", "email": "r@b.c"}
    assert auth_spy.calls == 1


def test_missing_token_rejected():
    with pytest.raises(HTTPException) as exc:
        deps.get_current_user(None)
    assert exc.value.status_code == 401
