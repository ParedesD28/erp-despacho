"""Varios correos y teléfonos. Lo que ya había queda como principal."""
from __future__ import annotations

FUENTE_MIGRACION = "MIGRACION_ERP"


def canales_iniciales(telefono: str = "", email: str = "") -> list[dict]:
    salida = []
    tel = str(telefono or "").strip()
    correo = str(email or "").strip()
    if tel:
        salida.append({
            "tipo": "TELEFONO",
            "valor": tel,
            "es_principal": True,
            "fuente": FUENTE_MIGRACION,
            "veces_reportado": 1,
        })
    if correo:
        salida.append({
            "tipo": "EMAIL",
            "valor": correo,
            "es_principal": True,
            "fuente": FUENTE_MIGRACION,
            "veces_reportado": 1,
        })
    return salida


def marcar_principal(canales: list[dict], tipo: str, valor: str) -> list[dict]:
    """Un solo principal por tipo."""
    elegido = str(valor or "").strip()
    tipo_n = str(tipo or "").upper()
    for canal in canales:
        if str(canal.get("tipo") or "").upper() != tipo_n:
            continue
        canal["es_principal"] = str(canal.get("valor") or "").strip() == elegido
    return canales
