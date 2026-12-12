from app.api.services.supabase.supabase_service import supabase_service
from tests.conftest import ACCOUNT_ID, make_tx


def _ids(client):
    res = client.get("/GET/transactions", params={"page_size": 1000})
    assert res.status_code == 200
    return {row["transaction_id"] for row in res.json()["data"]}


def test_delete_marks_deleted_at(client, db):
    row = make_tx(db, "tx-a")
    res = client.delete(f"/GET/transactions/{row['id']}")
    assert res.status_code == 200
    stored = next(r for r in db.tables["transactions"] if r["id"] == row["id"])
    assert stored["deleted_at"] is not None


def test_batch_delete_marks_deleted_at(client, db):
    a = make_tx(db, "tx-a")
    b = make_tx(db, "tx-b")
    res = client.post("/GET/transactions/batch-delete", json={"ids": [a["id"], b["id"]]})
    assert res.status_code == 200
    assert res.json()["deleted"] == 2
    assert len(db.tables["transactions"]) == 2
    assert all(r["deleted_at"] is not None for r in db.tables["transactions"])


def test_reads_hide_deleted(client, db):
    keep = make_tx(db, "tx-keep", saldo=50.0, date="2026-11-01T09:00:00")
    gone = make_tx(db, "tx-gone", saldo=999.0, date="2026-11-03T09:00:00")
    client.delete(f"/GET/transactions/{gone['id']}")

    assert _ids(client) == {"tx-keep"}
    balances = client.get("/GET/balances").json()["data"]
    assert balances == {"Cuenta test": keep["saldo"]}


def test_reimport_skips_deleted(client, db):
    row = make_tx(db, "tx-dup")
    client.delete(f"/GET/transactions/{row['id']}")

    result = supabase_service.insert_transactions(
        [{"transaction_id": "tx-dup", "account_id": ACCOUNT_ID, "dt_date": "2026-11-02T10:00:00", "importe": -10.0}]
    )
    assert result["inserted"] == 0
    assert len(db.tables["transactions"]) == 1
    assert _ids(client) == set()


def test_dedupe_handles_large_batches(db):
    existing = [make_tx(db, f"old-{i}") for i in range(1200)]
    incoming = [{"transaction_id": r["transaction_id"], "account_id": ACCOUNT_ID} for r in existing]
    incoming.append({"transaction_id": "new-1", "account_id": ACCOUNT_ID})
    result = supabase_service.insert_transactions(incoming)
    assert result["inserted"] == 1


def test_trash_lists_and_restores(client, db):
    row = make_tx(db, "tx-r")
    client.delete(f"/GET/transactions/{row['id']}")

    trash = client.get("/GET/transactions/deleted").json()
    assert [r["transaction_id"] for r in trash["data"]] == ["tx-r"]

    res = client.post("/GET/transactions/restore", json={"ids": [row["id"]]})
    assert res.status_code == 200
    assert res.json()["restored"] == 1
    assert _ids(client) == {"tx-r"}
    assert client.get("/GET/transactions/deleted").json()["data"] == []


def test_purge_only_removes_deleted(client, db):
    active = make_tx(db, "tx-active")
    trashed = make_tx(db, "tx-trashed")
    client.delete(f"/GET/transactions/{trashed['id']}")

    res = client.post("/GET/transactions/purge", json={"ids": [active["id"], trashed["id"]]})
    assert res.status_code == 200
    assert res.json()["purged"] == 1
    assert [r["transaction_id"] for r in db.tables["transactions"]] == ["tx-active"]
