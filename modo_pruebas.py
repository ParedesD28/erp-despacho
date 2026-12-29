"""Modo pruebas: aísla el ERP en un esquema Postgres y simula efectos externos.

Se activa con MODO_PRUEBAS=1. El esquema lo indica DB_SCHEMA (por defecto
pruebas_crm). Nunca se usa public como respaldo de escritura.
"""
from __future__ import annotations

import os
import re

_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
BANNER_TEXTO = "MODO PRUEBAS – los cambios no afectan los datos reales"


def activo() -> bool:
    return (os.getenv("MODO_PRUEBAS") or "").strip().lower() in {"1", "true", "yes", "on"}


def esquema() -> str:
    nombre = (os.getenv("DB_SCHEMA") or "pruebas_crm").strip()
    if not _SCHEMA_RE.fullmatch(nombre):
        raise RuntimeError(f"DB_SCHEMA inválido: {nombre!r}")
    if nombre == "public":
        raise RuntimeError("DB_SCHEMA no puede ser public en modo pruebas")
    return nombre


def search_path() -> str:
    """search_path exclusivo del esquema de pruebas, sin public."""
    return esquema()


def simular(accion: str, detalle: str = "") -> None:
    extra = f" | {detalle}" if detalle else ""
    print(f"[MODO PRUEBAS] simulado: {accion}{extra}", flush=True)
