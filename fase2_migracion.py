"""Reglas de revisión para pasar los expedientes viejos al tipo nuevo.

Solo se aplican solas las reglas claras. El resto queda en la lista.
La calidad propuesta de lo que ya existe es demandante, porque son cobros.
"""
from __future__ import annotations

from typing import Optional

CALIDAD_POR_DEFECTO = "DEMANDANTE_EJECUTANTE"


def _txt(valor) -> str:
    return str(valor or "").strip().upper()


def clasificar_existente(
    *,
    naturaleza: str,
    tipo_obligacion: str = "",
    fuente_saldo: str = "",
    tiene_cuotas_ph: bool = False,
    tiene_pagare_o_letra: bool = False,
) -> dict:
    """Devuelve tipo propuesto, si se puede aplicar solo, y el motivo."""
    naturaleza_n = _txt(naturaleza)
    obligacion = _txt(tipo_obligacion)
    fuente = _txt(fuente_saldo)
    es_ph = tiene_cuotas_ph or obligacion == "CUOTAS_ADMINISTRACION" or fuente == "EXPENSAS_PH"
    es_titulo = tiene_pagare_o_letra or obligacion in {"PAGARE", "LETRA_CAMBIO"}
    calidad = {
        "calidad": CALIDAD_POR_DEFECTO,
        "calidad_motivo": "Los expedientes actuales son cobros. Calidad propuesta: demandante o ejecutante.",
    }
    if naturaleza_n != "EJECUTIVO":
        return {
            "tipo": None,
            "auto": False,
            "motivo": "No es ejecutivo. Queda en la lista para elegirlo a mano.",
            **calidad,
        }
    if es_ph and es_titulo:
        return {
            "tipo": None,
            "auto": False,
            "motivo": "Tiene cuotas de administración y también pagaré o letra. No se adivina.",
            **calidad,
        }
    if es_ph:
        return {
            "tipo": "EJECUTIVO_PH",
            "auto": True,
            "motivo": "Obligación de cuotas de administración.",
            **calidad,
        }
    if es_titulo:
        return {
            "tipo": "EJECUTIVO_SINGULAR",
            "auto": True,
            "motivo": "Obligación de pagaré o letra, sin cuotas de administración.",
            **calidad,
        }
    if obligacion == "FACTURA":
        return {
            "tipo": None,
            "auto": False,
            "motivo": "Es factura. No entra sola al ejecutivo singular.",
            **calidad,
        }
    return {
        "tipo": None,
        "auto": False,
        "motivo": "Ejecutivo sin señal clara de cuotas ni de pagaré o letra.",
        **calidad,
    }


def filas_auto(filas: list[dict]) -> list[dict]:
    return [f for f in filas if f.get("auto")]
