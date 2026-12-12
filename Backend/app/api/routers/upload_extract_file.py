import asyncio
import logging
import math
from typing import Dict, Any

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException

import pandas as pd

from app.api.deps import get_current_user
from app.api.services.pipe_extract_transactions.main import main_file_parser
from app.api.services.supabase.supabase_service import supabase_service

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/upload",
    tags=["Upload"]
)

ALLOWED_EXTENSIONS = {".xlsx", ".xls", ".csv"}
# Límite para mitigar DoS por memoria (pandas + Excel)
MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def _sanitize_for_json(records: list[dict]) -> list[dict]:
    """Reemplaza NaN/Inf por None para que Supabase/JSON los acepte (Revolut: subcategoria vacía)."""
    out = []
    for d in records:
        clean = {}
        for k, v in d.items():
            if pd.isna(v) or (isinstance(v, float) and math.isinf(v)):
                clean[k] = None
            else:
                clean[k] = v
        out.append(clean)
    return out


@router.post(
    "/Transactions",
    summary="Subir archivo Excel de transacciones y extraer datos",
    response_model=Dict[str, Any]
)
async def upload_transactions_file(
    file: UploadFile = File(...),
    _user: dict = Depends(get_current_user),
) -> Dict[str, Any]:

    # Validar extensión del archivo
    if not any(file.filename.lower().endswith(ext) for ext in ALLOWED_EXTENSIONS):
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Solo Excel (.xlsx, .xls, .csv)"
        )

    file_bytes = await file.read()
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Archivo demasiado grande (máximo {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)",
        )

    user_id = _user.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Usuario no identificado")

    return await asyncio.to_thread(_ingest_file, file_bytes, file.filename, user_id)


def _ingest_file(file_bytes: bytes, filename: str, user_id: str) -> Dict[str, Any]:
    is_csv = filename.lower().endswith('.csv')

    try:
        df_transactions, source_type, account_identifier, display_name = main_file_parser(
            file_bytes, is_csv=is_csv, user_id=user_id
        )
    except Exception as e:
        logger.exception("upload parse failed: %s", e)
        raise HTTPException(
            status_code=400,
            detail="No se pudo procesar el archivo. Comprueba formato y que no esté corrupto.",
        )

    # Validar resultado no vacío
    if df_transactions.empty:
        raise HTTPException(
            status_code=422,
            detail="El fichero no contiene transacciones válidas"
        )

    # Verificar conexión a base de datos
    if not supabase_service.is_connected():
        logger.error("Supabase no conectado")
        raise HTTPException(
            status_code=503,
            detail="Servicio de base de datos no disponible"
        )

    # Crear/obtener cuenta y vincular al usuario
    account_id = supabase_service.get_or_create_account(
        stable_key=account_identifier,
        source=source_type.lower(),
        display_name=display_name,
    )
    supabase_service.link_user_account(user_id=user_id, account_id=account_id)

    # Añadir account_id (UUID) a cada transacción
    transactions_list = df_transactions.to_dict(orient="records")
    for t in transactions_list:
        t["account_id"] = account_id

    # Limpiar NaN/Inf (no son JSON válidos; Revolut puede tener subcategoria/categoria vacías)
    transactions_list = _sanitize_for_json(transactions_list)

    result = supabase_service.insert_transactions(transactions_list)

    # Retornar resumen de la operación
    return {
        "success": True,
        "filename": filename,
        "source_type": source_type,
        "summary": {
            "total_received": result["received"],
            "total_inserted": result["inserted"],
            "total_duplicates": len(result["duplicates"])
        },
    }

