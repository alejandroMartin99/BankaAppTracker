"""Cliente Supabase en memoria: cubre el subconjunto del query builder que usa la app."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any, Dict, List, Optional


class _Query:
    def __init__(self, db: "FakeSupabase", table: str):
        self._db = db
        self._table = table
        self._op = "select"
        self._payload: Any = None
        self._filters: List = []
        self._order: Optional[tuple] = None
        self._range: Optional[tuple] = None
        self._limit: Optional[int] = None
        self._count = False

    def select(self, _cols: str = "*", count: Optional[str] = None):
        self._op = "select"
        self._count = count is not None
        return self

    def insert(self, payload):
        self._op, self._payload = "insert", payload
        return self

    def update(self, payload):
        self._op, self._payload = "update", payload
        return self

    def upsert(self, payload, on_conflict: str = ""):
        self._op, self._payload = "insert", payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append(lambda r: r.get(col) == val)
        return self

    def in_(self, col, vals):
        allowed = set(vals)
        self._filters.append(lambda r: r.get(col) in allowed)
        return self

    def is_(self, col, val):
        if val == "null":
            self._filters.append(lambda r: r.get(col) is None)
        else:
            self._filters.append(lambda r: r.get(col) is not None)
        return self

    @property
    def not_(self):
        return _Not(self)

    def gte(self, col, val):
        self._filters.append(lambda r: str(r.get(col) or "") >= str(val))
        return self

    def lte(self, col, val):
        self._filters.append(lambda r: str(r.get(col) or "") <= str(val))
        return self

    def order(self, col, desc: bool = False):
        self._order = (col, desc)
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self) -> List[Dict[str, Any]]:
        rows = self._db.tables.setdefault(self._table, [])
        return [r for r in rows if all(f(r) for f in self._filters)]

    def execute(self):
        rows = self._db.tables.setdefault(self._table, [])
        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            out = []
            for item in items:
                row = dict(item)
                if self._table == "transactions":
                    row.setdefault("id", self._db.next_id())
                    row.setdefault("deleted_at", None)
                rows.append(row)
                out.append(copy.deepcopy(row))
            return SimpleNamespace(data=out, count=None)
        matched = self._matches()
        if self._op == "update":
            for r in matched:
                r.update(self._payload)
            return SimpleNamespace(data=copy.deepcopy(matched), count=None)
        if self._op == "delete":
            ids = {id(r) for r in matched}
            self._db.tables[self._table] = [r for r in rows if id(r) not in ids]
            return SimpleNamespace(data=copy.deepcopy(matched), count=None)
        total = len(matched)
        if self._order:
            col, desc = self._order
            matched = sorted(matched, key=lambda r: str(r.get(col) or ""), reverse=desc)
        if self._range:
            matched = matched[self._range[0] : self._range[1] + 1]
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=copy.deepcopy(matched), count=total if self._count else None)


class _Not:
    def __init__(self, q: _Query):
        self._q = q

    def is_(self, col, val):
        if val == "null":
            self._q._filters.append(lambda r: r.get(col) is not None)
        else:
            self._q._filters.append(lambda r: r.get(col) is None)
        return self._q


class FakeSupabase:
    def __init__(self):
        self.tables: Dict[str, List[Dict[str, Any]]] = {}
        self._seq = 0

    def next_id(self) -> int:
        self._seq += 1
        return self._seq

    def table(self, name: str) -> _Query:
        return _Query(self, name)

    def rpc(self, name: str, params: Optional[Dict[str, Any]] = None):
        if name == "latest_balance_per_account":
            ids = set((params or {}).get("account_ids") or [])
            latest: Dict[str, Dict[str, Any]] = {}
            for r in self.tables.get("transactions", []):
                if r.get("deleted_at") is not None or r.get("account_id") not in ids:
                    continue
                cur = latest.get(r["account_id"])
                if cur is None or str(r.get("dt_date")) > str(cur.get("dt_date")):
                    latest[r["account_id"]] = r
            data = [
                {"account_id": aid, "saldo": r.get("saldo"), "dt_date": r.get("dt_date")}
                for aid, r in latest.items()
            ]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        raise NotImplementedError(name)
