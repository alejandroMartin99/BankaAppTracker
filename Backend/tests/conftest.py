import os
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Starlette 0.36 TestClient still passes `app=` to httpx.Client, removed in httpx 0.28.
_httpx_client_init = httpx.Client.__init__


def _client_init_without_app(self, *args, app=None, **kwargs):
    _httpx_client_init(self, *args, **kwargs)


httpx.Client.__init__ = _client_init_without_app

from app.api.deps import get_current_user  # noqa: E402
from app.api.services.supabase.supabase_service import supabase_service  # noqa: E402
from app.main import app  # noqa: E402
from tests.fake_supabase import FakeSupabase  # noqa: E402

USER_ID = "00000000-0000-0000-0000-000000000001"
ACCOUNT_ID = "acc-1"


@pytest.fixture
def db(monkeypatch):
    fake = FakeSupabase()
    fake.tables["user_accounts"] = [{"user_id": USER_ID, "account_id": ACCOUNT_ID}]
    fake.tables["accounts"] = [
        {"id": ACCOUNT_ID, "display_name": "Cuenta test", "stable_key": "k1", "source": "ibercaja"}
    ]
    fake.tables["transactions"] = []
    monkeypatch.setattr(supabase_service, "supabase", fake)
    supabase_service._category_catalog_cache.clear()
    supabase_service._category_catalog_cache_expires_at.clear()
    return fake


@pytest.fixture
def client(db):
    app.dependency_overrides[get_current_user] = lambda: {"sub": USER_ID, "email": "t@test.dev"}
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_tx(db: FakeSupabase, tx_id: str, importe: float = -10.0, date: str = "2026-11-02T10:00:00", saldo: float = 100.0):
    row = {
        "id": db.next_id(),
        "transaction_id": tx_id,
        "account_id": ACCOUNT_ID,
        "dt_date": date,
        "importe": importe,
        "saldo": saldo,
        "descripcion": f"Mov {tx_id}",
        "categoria": "Supermercado",
        "subcategoria": None,
        "deleted_at": None,
    }
    db.tables["transactions"].append(row)
    return row
