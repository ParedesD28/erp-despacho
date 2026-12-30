#!/usr/bin/env python3
"""Recalcula y guarda la liquidación del mes para el CRM.

Uso:
    python scripts/reconstruir_liquidacion_crm.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import crm_service

if __name__ == "__main__":
    n = crm_service.reconstruir_liquidaciones()
    print(f"Liquidaciones guardadas: {n}")
    import crm_probabilidad_service

    c = crm_probabilidad_service.recalcular_mes()
    print(f"Probabilidad de pago calculada para {c} cuentas")
