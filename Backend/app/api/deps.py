"""
Dependencies for API endpoints (auth, etc.)
"""

import logging
import threading
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.api.services.supabase.supabase_service import supabase_service

logger = logging.getLogger(__name__)

security = HTTPBearer(auto_error=False)

_JWT_AUDIENCE = "authenticated"
_ASYMMETRIC_ALGS = ("RS256", "ES256")
_jwks_client: Optional[jwt.PyJWKClient] = None
_jwks_lock = threading.Lock()


def _get_jwks_client() -> Optional[jwt.PyJWKClient]:
    global _jwks_client
    if _jwks_client is None and settings.SUPABASE_URL:
        with _jwks_lock:
            if _jwks_client is None:
                headers = {"apikey": settings.SUPABASE_KEY} if settings.SUPABASE_KEY else None
                _jwks_client = jwt.PyJWKClient(
                    f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json",
                    cache_jwk_set=True,
                    lifespan=3600,
                    headers=headers,
                    timeout=5,
                )
    return _jwks_client


def _unauthorized(detail: str = "Token inválido o expirado") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def _verify_locally(token: str) -> Optional[dict]:
    """Devuelve el usuario si el JWT se valida sin red; None si no hay clave local disponible."""
    try:
        alg = jwt.get_unverified_header(token).get("alg")
    except jwt.PyJWTError:
        raise _unauthorized("Token inválido")

    if alg == "HS256":
        if not settings.SUPABASE_JWT_SECRET:
            return None
        key = settings.SUPABASE_JWT_SECRET
    elif alg in _ASYMMETRIC_ALGS:
        client = _get_jwks_client()
        if client is None:
            return None
        try:
            key = client.get_signing_key_from_jwt(token).key
        except jwt.PyJWKClientError as e:
            logger.warning("JWKS no disponible, se usa auth.get_user: %s", e)
            return None
    else:
        return None

    try:
        payload = jwt.decode(token, key, algorithms=[alg], audience=_JWT_AUDIENCE)
    except jwt.PyJWTError:
        raise _unauthorized()
    sub = payload.get("sub")
    if not sub:
        raise _unauthorized("Token inválido")
    return {"sub": str(sub), "email": payload.get("email")}


def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict:
    """Valida el JWT de Supabase (localmente si hay clave; si no, vía API) y devuelve el usuario."""
    if cred is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token requerido",
        )
    local_user = _verify_locally(cred.credentials)
    if local_user is not None:
        return local_user
    if not supabase_service.supabase:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Servicio no disponible",
        )
    try:
        r = supabase_service.supabase.auth.get_user(cred.credentials)
        user = r.user
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token inválido",
            )
        return {"sub": str(user.id), "email": user.email}
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Auth get_user failed: %s: %s", type(e).__name__, e, exc_info=settings.DEBUG)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado",
        )
