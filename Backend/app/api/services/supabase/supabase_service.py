"""
Supabase Service - Conexión y operaciones sobre cuentas y transacciones.
"""

import logging
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Set
from supabase import create_client, Client
from app.core.config import settings

logger = logging.getLogger(__name__)


def _uuid_str(val: str) -> str:
    return str(val).strip()


class SupabaseService:
    """Conexión a Supabase. Usa Service Role Key para bypass RLS."""

    def __init__(self):
        self.supabase: Optional[Client] = None
        self._uses_service_role: bool = False
        self._share_eligible_cache_ttl_s = 60
        self._share_eligible_cache_expires_at = 0.0
        self._share_eligible_cache: Set[str] = set()
        self._category_catalog_cache_ttl_s = 60
        self._category_catalog_cache: Dict[str, Dict[str, Any]] = {}
        self._category_catalog_cache_expires_at: Dict[str, float] = {}
        key = settings.SUPABASE_SERVICE_ROLE_KEY or settings.SUPABASE_KEY
        if settings.SUPABASE_URL and key:
            try:
                self.supabase = create_client(settings.SUPABASE_URL, key)
                self._uses_service_role = bool(settings.SUPABASE_SERVICE_ROLE_KEY)
            except Exception as e:
                logger.error("[Supabase] Error al conectar", exc_info=False)

    def is_connected(self) -> bool:
        return self.supabase is not None

    def uses_service_role(self) -> bool:
        """True si estamos usando service_role (necesario para inserts con RLS)."""
        return self._uses_service_role

    def get_or_create_account(
        self, stable_key: str, source: str, display_name: str
    ) -> str:
        """
        Obtiene o crea una cuenta por stable_key. Devuelve account.id (UUID).
        """
        if not self.supabase:
            raise RuntimeError("Supabase no inicializado")
        try:
            r = (
                self.supabase.table("accounts")
                .select("id")
                .eq("stable_key", stable_key)
                .limit(1)
                .execute()
            )
            if r.data and len(r.data) > 0:
                return r.data[0]["id"]
        except Exception:
            pass
        # Crear nueva cuenta
        new_id = str(uuid.uuid4())
        self.supabase.table("accounts").insert({
            "id": new_id,
            "stable_key": stable_key,
            "display_name": display_name or stable_key,
            "source": source.lower(),
        }).execute()
        return new_id

    def link_user_account(self, user_id: str, account_id: str) -> None:
        """Vincula usuario a cuenta. Ignora si ya existe."""
        if not self.supabase:
            raise RuntimeError("Supabase no inicializado")
        uid = _uuid_str(user_id)
        try:
            self.supabase.table("user_accounts").upsert(
                {"user_id": uid, "account_id": account_id},
                on_conflict="user_id,account_id",
            ).execute()
        except Exception as e:
            # Si la tabla no soporta upsert, intentar insert
            try:
                self.supabase.table("user_accounts").insert({
                    "user_id": uid,
                    "account_id": account_id,
                }).execute()
            except Exception:
                raise e

    def get_user_account_ids(self, user_id: str) -> List[str]:
        """Devuelve los account_id (UUID) de las cuentas del usuario."""
        if not self.supabase:
            return []
        uid = _uuid_str(user_id)
        try:
            r = (
                self.supabase.table("user_accounts")
                .select("account_id")
                .eq("user_id", uid)
                .execute()
            )
            return [x["account_id"] for x in (r.data or [])]
        except Exception:
            return []

    def get_owned_account_ids(self, user_id: str) -> List[str]:
        """Alias explícito para cuentas propias (owner directo en user_accounts)."""
        return self.get_user_account_ids(user_id)

    def _get_share_eligible_account_ids(self) -> Set[str]:
        """
        Cuentas elegibles para compartición: solo bancos con IBAN identificable.
        Regla actual: source in ('ibercaja', 'santander').
        """
        if not self.supabase:
            return set()
        now = time.time()
        if now < self._share_eligible_cache_expires_at and self._share_eligible_cache:
            return set(self._share_eligible_cache)
        try:
            r = (
                self.supabase.table("accounts")
                .select("id")
                .in_("source", ["ibercaja", "santander"])
                .execute()
            )
            ids = {str(x["id"]) for x in (r.data or []) if x.get("id")}
            self._share_eligible_cache = set(ids)
            self._share_eligible_cache_expires_at = now + self._share_eligible_cache_ttl_s
            return ids
        except Exception:
            return set()

    def get_share_eligible_account_ids(self) -> List[str]:
        """Listado público de cuentas elegibles para lógica de compartidas (solo IBAN)."""
        return sorted(self._get_share_eligible_account_ids())

    def get_shared_account_ids(self, user_id: str, permission: str = "view") -> List[str]:
        """
        Cuentas compartidas explícitamente hacia este usuario.
        permission: view | edit | delete
        """
        if not self.supabase:
            return []
        uid = _uuid_str(user_id)
        perm_col = {
            "view": "can_view",
            "edit": "can_edit",
            "delete": "can_delete",
        }.get((permission or "view").strip().lower(), "can_view")
        try:
            r = (
                self.supabase.table("user_account_shares")
                .select("account_id")
                .eq("viewer_user_id", uid)
                .eq(perm_col, True)
                .execute()
            )
            ids = [x["account_id"] for x in (r.data or []) if x.get("account_id")]
            eligible = self._get_share_eligible_account_ids()
            if not eligible:
                return []
            return list(dict.fromkeys([aid for aid in ids if aid in eligible]))
        except Exception:
            return []

    def get_user_ids_sharing_accounts_with(self, user_id: str) -> List[str]:
        """Usuarios que comparten cuentas explícitamente con este usuario."""
        if not self.supabase:
            return []
        uid = _uuid_str(user_id)
        try:
            r = (
                self.supabase.table("user_account_shares")
                .select("owner_user_id, account_id")
                .eq("viewer_user_id", uid)
                .eq("can_view", True)
                .execute()
            )
            eligible = self._get_share_eligible_account_ids()
            owners = [
                x.get("owner_user_id")
                for x in (r.data or [])
                if x.get("owner_user_id") and x.get("account_id") in eligible
            ]
            return list(dict.fromkeys([o for o in owners if o != uid]))
        except Exception:
            return []

    def get_linked_partner_user_ids(self, user_id: str) -> List[str]:
        """Usuarios vinculados por compartir al menos una cuenta (p. ej. Conjunta)."""
        if not self.supabase:
            return []
        uid = _uuid_str(user_id)
        my_accounts = self.get_user_account_ids(uid)
        if not my_accounts:
            return []
        try:
            r = (
                self.supabase.table("user_accounts")
                .select("user_id")
                .in_("account_id", my_accounts)
                .execute()
            )
            partners = [
                x.get("user_id")
                for x in (r.data or [])
                if x.get("user_id") and x.get("user_id") != uid
            ]
            return list(dict.fromkeys(partners))
        except Exception:
            return []

    def get_partner_personal_account_ids(self, user_id: str) -> List[str]:
        """
        Cuentas personales elegibles (IBAN) de la pareja vinculada por cuenta común.
        Excluye cuentas que el usuario actual ya tiene (p. ej. Conjunta compartida).
        """
        if not self.supabase:
            return []
        uid = _uuid_str(user_id)
        partners = self.get_linked_partner_user_ids(uid)
        if not partners:
            return []
        my_ids = set(self.get_owned_account_ids(uid))
        eligible = self._get_share_eligible_account_ids()
        if not eligible:
            return []
        try:
            r = (
                self.supabase.table("user_accounts")
                .select("account_id")
                .in_("user_id", partners)
                .execute()
            )
            out: List[str] = []
            for row in r.data or []:
                aid = row.get("account_id")
                if not aid or aid in my_ids or aid not in eligible:
                    continue
                out.append(aid)
            return list(dict.fromkeys(out))
        except Exception:
            return []

    def get_household_joint_account_ids(self, user_id: str) -> List[str]:
        """Cuentas del usuario enlazadas a más de un user_id (cuenta común, sin depender del nombre)."""
        if not self.supabase:
            return []
        uid = _uuid_str(user_id)
        my_accounts = self.get_user_account_ids(uid)
        if not my_accounts:
            return []
        try:
            r = (
                self.supabase.table("user_accounts")
                .select("account_id, user_id")
                .in_("account_id", my_accounts)
                .execute()
            )
            users_by_account: Dict[str, Set[str]] = {}
            for row in r.data or []:
                aid = row.get("account_id")
                ouid = row.get("user_id")
                if not aid or not ouid:
                    continue
                users_by_account.setdefault(str(aid), set()).add(str(ouid))
            return [aid for aid, users in users_by_account.items() if len(users) > 1]
        except Exception:
            return []

    def get_account_owner_user_ids(self, account_ids: List[str]) -> Dict[str, str]:
        """account_id -> user_id del primer vínculo en user_accounts."""
        if not self.supabase or not account_ids:
            return {}
        try:
            r = (
                self.supabase.table("user_accounts")
                .select("account_id, user_id")
                .in_("account_id", account_ids)
                .execute()
            )
            owners: Dict[str, str] = {}
            for row in r.data or []:
                aid = row.get("account_id")
                ouid = row.get("user_id")
                if aid and ouid and aid not in owners:
                    owners[str(aid)] = str(ouid)
            return owners
        except Exception:
            return {}

    def get_user_display_name(self, user_id: str) -> str:
        """
        Intenta resolver el nombre visible de un usuario.
        Orden: public.profiles -> auth.users metadata/email -> id abreviado.
        """
        if not self.supabase:
            return str(user_id)[:8]
        uid = _uuid_str(user_id)
        # 1) Tabla pública opcional `profiles`
        try:
            r = (
                self.supabase.table("profiles")
                .select("full_name, first_name, last_name, display_name, name, email")
                .eq("id", uid)
                .limit(1)
                .execute()
            )
            if r.data:
                row = r.data[0]
                first = str(row.get("first_name") or "").strip()
                last = str(row.get("last_name") or "").strip()
                if first and last:
                    return f"{first} {last}"
                for key in ("display_name", "full_name", "name"):
                    v = str(row.get(key) or "").strip()
                    if v:
                        return v
                email = str(row.get("email") or "").strip()
                if email and "@" in email:
                    return email.split("@")[0]
        except Exception:
            pass
        # 2) auth.users (requiere service role y permisos)
        try:
            r = (
                self.supabase.schema("auth")
                .table("users")
                .select("email, raw_user_meta_data")
                .eq("id", uid)
                .limit(1)
                .execute()
            )
            if r.data:
                row = r.data[0]
                meta = row.get("raw_user_meta_data") or {}
                first = str(meta.get("first_name") or meta.get("given_name") or "").strip()
                last = str(
                    meta.get("last_name")
                    or meta.get("family_name")
                    or meta.get("surnames")
                    or ""
                ).strip()
                if first and last:
                    return f"{first} {last}"
                for key in ("display_name", "full_name", "name", "user_name"):
                    v = str(meta.get(key) or "").strip()
                    if v:
                        return v
                email = str(row.get("email") or "").strip()
                if email and "@" in email:
                    return email.split("@")[0]
        except Exception:
            pass
        # 3) Admin API de Auth (service role): suele exponer metadata/email sin depender de PostgREST en schema auth
        try:
            admin_res = self.supabase.auth.admin.get_user_by_id(uid)
            user = getattr(admin_res, "user", None)
            if user:
                meta = getattr(user, "user_metadata", None) or {}
                first = str(meta.get("first_name") or meta.get("given_name") or "").strip()
                last = str(
                    meta.get("last_name")
                    or meta.get("family_name")
                    or meta.get("surnames")
                    or ""
                ).strip()
                if first and last:
                    return f"{first} {last}"
                for key in ("display_name", "full_name", "name", "user_name"):
                    v = str(meta.get(key) or "").strip()
                    if v:
                        return v
                email = str(getattr(user, "email", "") or "").strip()
                if email and "@" in email:
                    return email.split("@")[0]
        except Exception:
            pass
        return uid[:8]

    def get_account_ids_by_user(self, user_ids: List[str]) -> Dict[str, List[str]]:
        """user_id -> account_ids, en una sola consulta."""
        if not self.supabase or not user_ids:
            return {}
        try:
            r = (
                self.supabase.table("user_accounts")
                .select("user_id, account_id")
                .in_("user_id", [_uuid_str(u) for u in user_ids])
                .execute()
            )
        except Exception:
            return {}
        out: Dict[str, List[str]] = defaultdict(list)
        for row in r.data or []:
            if row.get("user_id") and row.get("account_id"):
                out[str(row["user_id"])].append(row["account_id"])
        return dict(out)

    def get_account_ids_for_users(self, user_ids: List[str]) -> List[str]:
        """Devuelve todos los account_id de los usuarios indicados."""
        if not self.supabase or not user_ids:
            return []
        uids = [_uuid_str(u) for u in user_ids]
        try:
            r = (
                self.supabase.table("user_accounts")
                .select("account_id")
                .in_("user_id", uids)
                .execute()
            )
            return list(dict.fromkeys([x["account_id"] for x in (r.data or [])]))
        except Exception:
            return []

    def get_transaction_account_id(self, row_id: int, include_deleted: bool = False) -> Optional[str]:
        """account_id de una transacción, o None si no existe (o está en la papelera)."""
        if not self.supabase:
            return None
        q = (
            self.supabase.table("transactions")
            .select("id, account_id")
            .eq("id", int(row_id))
        )
        if not include_deleted:
            q = q.is_("deleted_at", "null")
        rows = q.limit(1).execute().data or []
        return rows[0].get("account_id") if rows else None

    def can_access_account(self, user_id: str, account_id: Optional[str], permission: str = "view") -> bool:
        """Propiedad directa o cuenta compartida con el permiso indicado."""
        if not account_id:
            return False
        if account_id in set(self.get_owned_account_ids(user_id)):
            return True
        return account_id in set(self.get_shared_account_ids(user_id, permission=permission))

    def get_mutable_account_ids(self, user_id: str, permission: str) -> Set[str]:
        """Cuentas sobre las que el usuario puede editar/borrar (propias + compartidas con permiso)."""
        owned = set(self.get_owned_account_ids(user_id))
        return owned.union(self.get_shared_account_ids(user_id, permission=permission))

    def can_access_transaction(self, user_id: str, row_id: int, permission: str = "view") -> bool:
        """Valida si el usuario puede operar sobre una transacción según ownership/compartición."""
        try:
            return self.can_access_account(user_id, self.get_transaction_account_id(row_id), permission)
        except Exception:
            return False

    def get_account_display_names(self, account_ids: List[str]) -> Dict[str, str]:
        """Mapeo account_id -> display_name para mostrar en la UI."""
        if not self.supabase or not account_ids:
            return {}
        try:
            r = (
                self.supabase.table("accounts")
                .select("id, display_name, stable_key")
                .in_("id", account_ids)
                .execute()
            )
            return {
                row["id"]: (row.get("display_name") or row.get("stable_key") or "Cuenta")
                for row in (r.data or [])
            }
        except Exception:
            return {}

    def get_category_catalog_from_user_transactions(self, user_id: str) -> Dict[str, Any]:
        """
        Categorías y subcategorías distintas presentes en transacciones de las cuentas del usuario.
        Paginado para cubrir más allá del límite por petición de PostgREST.
        """
        if not self.supabase:
            return {"categories": [], "subcategories_by_category": {}}
        uid = _uuid_str(user_id)
        now = time.time()
        if now < self._category_catalog_cache_expires_at.get(uid, 0):
            cached = self._category_catalog_cache.get(uid)
            if cached is not None:
                return cached
        account_ids = self.get_user_account_ids(user_id)
        if not account_ids:
            return {"categories": [], "subcategories_by_category": {}}
        subs_by_cat: Dict[str, Set[str]] = defaultdict(set)
        offset = 0
        batch = 1000
        while True:
            try:
                r = (
                    self.supabase.table("transactions")
                    .select("categoria, subcategoria")
                    .in_("account_id", account_ids)
                    .is_("deleted_at", "null")
                    .order("id")
                    .range(offset, offset + batch - 1)
                    .execute()
                )
            except Exception:
                break
            rows = r.data or []
            for row in rows:
                raw_c = row.get("categoria")
                raw_s = row.get("subcategoria")
                cat = str(raw_c).strip() if raw_c is not None else ""
                sub = str(raw_s).strip() if raw_s is not None else ""
                if not cat:
                    continue
                if sub:
                    subs_by_cat[cat].add(sub)
                else:
                    subs_by_cat.setdefault(cat, set())
            if len(rows) < batch:
                break
            offset += batch
            if offset > 500_000:
                break
        categories = sorted(subs_by_cat.keys(), key=lambda x: (x.lower(), x))
        result = {
            "categories": categories,
            "subcategories_by_category": {c: sorted(subs_by_cat[c]) for c in categories},
        }
        self._category_catalog_cache[uid] = result
        self._category_catalog_cache_expires_at[uid] = now + self._category_catalog_cache_ttl_s
        return result

    def get_existing_transaction_ids(self, transaction_ids: List[str]) -> Set[str]:
        """transaction_id ya guardados, incluidos los de la papelera (así no se reimportan)."""
        if not self.supabase or not transaction_ids:
            return set()
        unique_ids = list(dict.fromkeys(transaction_ids))
        found: Set[str] = set()
        chunk_size = 500
        for i in range(0, len(unique_ids), chunk_size):
            r = (
                self.supabase.table("transactions")
                .select("transaction_id")
                .in_("transaction_id", unique_ids[i : i + chunk_size])
                .execute()
            )
            found.update(row["transaction_id"] for row in (r.data or []))
        return found

    def get_latest_balances(self, account_ids: List[str]) -> Dict[str, Optional[float]]:
        """account_id -> saldo del último movimiento activo de esa cuenta."""
        if not self.supabase or not account_ids:
            return {}
        try:
            r = self.supabase.rpc("latest_balance_per_account", {"account_ids": account_ids}).execute()
            return {
                str(row["account_id"]): (float(row["saldo"]) if row.get("saldo") is not None else None)
                for row in (r.data or [])
            }
        except Exception as e:
            logger.warning("latest_balance_per_account no disponible (¿migración 39?): %s", e)
        out: Dict[str, Optional[float]] = {}
        for aid in account_ids:
            rows = (
                self.supabase.table("transactions")
                .select("saldo")
                .eq("account_id", aid)
                .is_("deleted_at", "null")
                .order("dt_date", desc=True)
                .limit(1)
                .execute()
                .data
                or []
            )
            if rows:
                saldo = rows[0].get("saldo")
                out[aid] = float(saldo) if saldo is not None else None
        return out

    def insert_transactions(
        self, transactions: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Inserta transacciones. Devuelve {received, inserted, duplicates}.
        """
        if not self.supabase:
            raise RuntimeError("Supabase no inicializado")
        if not transactions:
            return {"received": 0, "inserted": 0, "duplicates": []}
        ids = [t["transaction_id"] for t in transactions]
        existing = self.get_existing_transaction_ids(ids)
        new_ones = [t for t in transactions if t["transaction_id"] not in existing]
        if new_ones:
            try:
                self.supabase.table("transactions").insert(new_ones).execute()
            except Exception as e:
                print(f"[Supabase] Error insert: {e}")
                if not self._uses_service_role:
                    print("[Supabase] HINT: Si ves 'permission denied' o RLS, configura SUPABASE_SERVICE_ROLE_KEY en Render")
                raise
        return {
            "received": len(transactions),
            "inserted": len(new_ones),
            "duplicates": list(existing),
        }

    # --- Inversión: ISIN por usuario ---

    def list_user_investment_funds(self, user_id: str) -> List[Dict[str, Any]]:
        """Filas ordenadas: sort_order, luego creación."""
        if not self.supabase:
            return []
        uid = _uuid_str(user_id)
        try:
            r = (
                self.supabase.table("user_investment_funds")
                .select("isin, sort_order, created_at")
                .eq("user_id", uid)
                .order("sort_order", desc=False)
                .execute()
            )
            return list(r.data or [])
        except Exception as e:
            print(f"[Supabase] list_user_investment_funds: {e}")
            return []

    def count_user_investment_funds(self, user_id: str) -> int:
        if not self.supabase:
            return 0
        uid = _uuid_str(user_id)
        try:
            r = (
                self.supabase.table("user_investment_funds")
                .select("*", count="exact")
                .eq("user_id", uid)
                .execute()
            )
            return int(r.count or 0)
        except Exception:
            return 0

    def add_user_investment_fund(self, user_id: str, isin: str) -> None:
        if not self.supabase:
            raise RuntimeError("Supabase no inicializado")
        uid = _uuid_str(user_id)
        isin_u = isin.strip().upper()
        rows = self.list_user_investment_funds(user_id)
        if any((r.get("isin") or "").upper() == isin_u for r in rows):
            raise ValueError("ISIN ya está en tu lista")
        max_ord = max((int(r.get("sort_order") or 0) for r in rows), default=-1)
        self.supabase.table("user_investment_funds").insert(
            {"user_id": uid, "isin": isin_u, "sort_order": max_ord + 1}
        ).execute()

    def remove_user_investment_fund(self, user_id: str, isin: str) -> bool:
        """True si se borró al menos una fila."""
        if not self.supabase:
            return False
        uid = _uuid_str(user_id)
        isin_u = isin.strip().upper()
        try:
            r = (
                self.supabase.table("user_investment_funds")
                .delete()
                .eq("user_id", uid)
                .eq("isin", isin_u)
                .execute()
            )
            data = r.data or []
            return len(data) > 0
        except Exception as e:
            print(f"[Supabase] remove_user_investment_fund: {e}")
            return False

    # --- Caché global ficha fondo (solo backend / service role) ---

    def get_investment_fund_detail_cache(self, cache_key: str) -> Optional[Dict[str, Any]]:
        if not self.supabase:
            return None
        try:
            r = (
                self.supabase.table("investment_fund_detail_cache")
                .select("payload, updated_at, yahoo_symbol")
                .eq("cache_key", cache_key.strip())
                .limit(1)
                .execute()
            )
            rows = r.data or []
            if not rows:
                return None
            return dict(rows[0])
        except Exception as e:
            print(f"[Supabase] get_investment_fund_detail_cache: {e}")
            return None

    def upsert_investment_fund_detail_cache(
        self, cache_key: str, yahoo_symbol: str, payload: Dict[str, Any]
    ) -> None:
        if not self.supabase:
            return
        row = {
            "cache_key": cache_key.strip(),
            "yahoo_symbol": (yahoo_symbol or "").strip(),
            "payload": payload,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self.supabase.table("investment_fund_detail_cache").upsert(
                row,
                on_conflict="cache_key",
            ).execute()
        except Exception as e:
            print(f"[Supabase] upsert_investment_fund_detail_cache: {e}")

    # --- Caché global series benchmark (Inversión, horizonte 5y en JSON) ---

    def list_distinct_investment_isins(self) -> List[str]:
        """Todos los ISIN distintos guardados por usuarios (para refresco periódico)."""
        if not self.supabase:
            return []
        try:
            r = self.supabase.table("user_investment_funds").select("isin").execute()
            out: Set[str] = set()
            for row in r.data or []:
                raw = row.get("isin")
                if isinstance(raw, str) and len(raw.strip()) == 12:
                    out.add(raw.strip().upper())
            return sorted(out)
        except Exception as e:
            print(f"[Supabase] list_distinct_investment_isins: {e}")
            return []

    def get_investment_benchmark_series_batch(
        self, instrument_keys: List[str]
    ) -> Dict[str, Dict[str, Any]]:
        """Devuelve instrument_key -> payload (copia) para claves encontradas."""
        if not self.supabase or not instrument_keys:
            return {}
        keys = [str(k).strip().upper() for k in instrument_keys if k and str(k).strip()]
        if not keys:
            return {}
        # PostgREST puede fallar o truncar con `.in_` muy largo; troceamos y fusionamos.
        chunk_size = 80
        out: Dict[str, Dict[str, Any]] = {}
        for i in range(0, len(keys), chunk_size):
            chunk = keys[i : i + chunk_size]
            try:
                r = (
                    self.supabase.table("investment_benchmark_series_cache")
                    .select("instrument_key, payload, updated_at")
                    .in_("instrument_key", chunk)
                    .execute()
                )
                for row in r.data or []:
                    k = row.get("instrument_key")
                    pl = row.get("payload")
                    if k and isinstance(pl, dict):
                        out[str(k).strip().upper()] = dict(pl)
            except Exception as e:
                print(f"[Supabase] get_investment_benchmark_series_batch chunk {i // chunk_size}: {e}")
        return out

    def clear_investment_benchmark_series_cache(self) -> int:
        """Borra todas las filas de la caché de series de benchmarks. Devuelve cuántas claves se borraron."""
        if not self.supabase:
            return 0
        try:
            r = (
                self.supabase.table("investment_benchmark_series_cache")
                .select("instrument_key")
                .execute()
            )
            keys = [row["instrument_key"] for row in (r.data or []) if row.get("instrument_key")]
            if not keys:
                return 0
            deleted = 0
            chunk_size = 40
            for i in range(0, len(keys), chunk_size):
                chunk = keys[i : i + chunk_size]
                self.supabase.table("investment_benchmark_series_cache").delete().in_(
                    "instrument_key", chunk
                ).execute()
                deleted += len(chunk)
            return deleted
        except Exception as e:
            print(f"[Supabase] clear_investment_benchmark_series_cache: {e}")
            return 0

    def get_latest_benchmark_cache_updated_at(self) -> Optional[datetime]:
        """Última escritura en la caché global de benchmarks (UTC). None si vacía o error."""
        if not self.supabase:
            return None
        try:
            r = (
                self.supabase.table("investment_benchmark_series_cache")
                .select("updated_at")
                .order("updated_at", desc=True)
                .limit(1)
                .execute()
            )
            rows = r.data or []
            if not rows:
                return None
            raw = rows[0].get("updated_at")
            if not raw:
                return None
            if isinstance(raw, datetime):
                dt = raw
            else:
                s = str(raw).strip().replace("Z", "+00:00")
                dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception as e:
            print(f"[Supabase] get_latest_benchmark_cache_updated_at: {e}")
            return None

    def upsert_investment_benchmark_series(
        self, instrument_key: str, yahoo_symbol: str, payload: Dict[str, Any]
    ) -> None:
        if not self.supabase:
            return
        row = {
            "instrument_key": instrument_key.strip(),
            "yahoo_symbol": (yahoo_symbol or "").strip(),
            "payload": payload,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self.supabase.table("investment_benchmark_series_cache").upsert(
                row,
                on_conflict="instrument_key",
            ).execute()
        except Exception as e:
            print(f"[Supabase] upsert_investment_benchmark_series: {e}")

    def list_dismissed_recurring_pattern_keys(self, user_id: str) -> Set[str]:
        if not self.supabase:
            return set()
        try:
            r = (
                self.supabase.table("user_recurring_payment_dismissed")
                .select("pattern_key")
                .eq("user_id", _uuid_str(user_id))
                .execute()
            )
            return {str(x["pattern_key"]).strip() for x in (r.data or []) if x.get("pattern_key")}
        except Exception as e:
            print(f"[Supabase] list_dismissed_recurring_pattern_keys: {e}")
            return set()

    def dismiss_recurring_pattern(self, user_id: str, pattern_key: str, label: str = "") -> None:
        if not self.supabase:
            return
        try:
            self.supabase.table("user_recurring_payment_dismissed").upsert(
                {
                    "user_id": _uuid_str(user_id),
                    "pattern_key": pattern_key.strip(),
                    "label": (label or pattern_key)[:200],
                    "dismissed_at": datetime.now(timezone.utc).isoformat(),
                },
                on_conflict="user_id,pattern_key",
            ).execute()
        except Exception as e:
            print(f"[Supabase] dismiss_recurring_pattern: {e}")
            raise

    def copy_public_transactions_to_recovery(self) -> Dict[str, Any]:
        """Ejecuta RPC SQL para copiar public.transactions a recovery.transactions."""
        if not self.supabase:
            raise RuntimeError("Supabase no inicializado")
        res = self.supabase.rpc("copy_public_transactions_to_recovery").execute()
        data = res.data
        if isinstance(data, list) and data:
            first = data[0]
            if isinstance(first, dict):
                return first
        if isinstance(data, dict):
            return data
        return {"ok": True, "raw": data}


supabase_service = SupabaseService()
