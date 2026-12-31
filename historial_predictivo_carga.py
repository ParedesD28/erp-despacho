"""Escritura del historial de facturas en historial_pagos_predictivo (solo predictivo).

Lo usan la carga inicial (scripts/cargar_historial_predictivo.py) y la facturación mensual.
Este módulo solo ESCRIBE en historial_pagos_predictivo; la lectura es exclusiva de
crm_probabilidad_service.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Optional

from psycopg2.extras import execute_values

from certificados_deuda_repository import clave_canonica_unidad


def _fecha(s: str) -> Optional[date]:
    m = re.match(r"^(\d{4})[./-](\d{2})[./-](\d{2})$", str(s or "").strip())
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None



def clave_unidad(texto: Any) -> str:
    t = str(texto or "").strip()
    return clave_canonica_unidad(t) or t.upper()



# Dígitos del apartamento en la REF.PAGO de cada conjunto.
ANCHO_APARTAMENTO = {35: 2, 37: 3, 2: 3, 1: 3}


def unidad_de_factura(inv: dict[str, Any], conjunto_id: Optional[int] = None) -> str:
    """Unidad de la factura, en la forma bloque-apartamento del ERP.

    La REF.PAGO es bloque + apartamento (apartamento de 2 dígitos en Mirador, de 3 en
    Los Alcázares y Santa Clara). Si la dirección impresa contradice la REF.PAGO
    (p. ej. dice Bloque 01 pero la referencia es 1042) o viene como dirección postal,
    se usa la REF.PAGO.
    """
    unidad = clave_unidad(inv.get("unidad_dir") or "")
    ref = str(inv.get("ref_pago") or "").strip()
    if not ref.isdigit():
        return unidad or ref
    partes = unidad.split("-")
    if len(partes) == 2 and all(p.isdigit() for p in partes):
        bloque, apto = partes
        ancho = ANCHO_APARTAMENTO.get(int(conjunto_id or 0)) or _ancho_apartamento(inv.get("unidad_dir") or "", apto)
        ref_n = ref.lstrip("0")
        if any((bloque + apto.zfill(w)).lstrip("0") == ref_n for w in ({ancho} if int(conjunto_id or 0) in ANCHO_APARTAMENTO else {ancho, 2, 3, 4})):
            return unidad
        ancho_ref = ancho
        if len(ref) > ancho_ref:
            return f"{int(ref[:-ancho_ref])}-{int(ref[-ancho_ref:])}"
        return unidad
    m = re.search(r"(?:APTO|APARTAMENTO)\s*0*(\d+)", str(inv.get("unidad_dir") or "").upper())
    ancho_ref = ANCHO_APARTAMENTO.get(int(conjunto_id or 0)) or (3 if (m and len(m.group(1)) >= 3) or len(ref) >= 5 else 2)
    if len(ref.lstrip("0")) > ancho_ref:
        r = ref.lstrip("0")
        return f"{int(r[:-ancho_ref])}-{int(r[-ancho_ref:])}"
    return unidad or ref


def _ancho_apartamento(texto: str, apto: str) -> int:
    """Dígitos del apartamento tal como está impreso (con ceros a la izquierda)."""
    grupos = re.findall(r"\d+", texto)
    if grupos:
        return max(2, len(grupos[-1]))
    return max(2, len(apto))



def mes_anterior(anio: int, mes: int) -> tuple[int, int]:
    return (anio - 1, 12) if mes == 1 else (anio, mes - 1)



def filas_desde_facturas(
    invoices: list[dict[str, Any]],
    conjunto_id: int,
    periodo_anio: int,
    periodo_mes: int,
    archivo: str,
    lote_id: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Una fila por factura del PDF, de todas las unidades."""
    pa, pm = mes_anterior(periodo_anio, periodo_mes)
    salida = []
    vistas = set()
    for inv in invoices:
        unidad = unidad_de_factura(inv, conjunto_id)
        if not unidad or unidad in vistas:
            continue
        vistas.add(unidad)
        facturado = sum(
            float(c.get("valor_mes") or 0)
            for c in inv.get("conceptos") or []
            if "ABONO" not in str(c.get("concepto") or "").upper()
        )
        salida.append({
            "conjunto_id": int(conjunto_id),
            "unidad": unidad,
            "ref_pago": str(inv.get("ref_pago") or "") or None,
            "periodo_anio": int(periodo_anio),
            "periodo_mes": int(periodo_mes),
            "fecha": _fecha(inv.get("fecha_comprobante")),
            "concepto": "Factura mensual",
            "documento": str(inv.get("factura_no") or "") or None,
            "valor_facturado": facturado,
            "valor_pagado": float(inv.get("abono_ultimo_mes") or 0),
            "saldo_anterior": None if inv.get("saldo_anterior_pie") is None else float(inv.get("saldo_anterior_pie")),
            "pago_anio": pa,
            "pago_mes": pm,
            "fuente": "factura",
            "archivo_origen": archivo,
            "corte_estado": None,
            "lote_facturacion_id": lote_id,
        })
    return salida



COLUMNAS = [
    "conjunto_id", "unidad", "ref_pago", "inmueble_id", "obligacion_id", "periodo_anio", "periodo_mes", "fecha",
    "concepto", "documento", "linea", "valor_facturado", "valor_pagado", "saldo_anterior", "pago_anio", "pago_mes",
    "fuente", "archivo_origen", "corte_estado", "lote_facturacion_id",
]


def vincular_unidades(cur, filas: list[dict[str, Any]]) -> None:
    """Asigna inmueble y obligación cuando la unidad existe en el ERP. Las demás quedan sin vínculo."""
    cur.execute(
        """
        SELECT i.id AS inmueble_id, i.conjunto_id, i.torre_apto,
               (SELECT o.id FROM obligaciones o WHERE o.inmueble_id = i.id ORDER BY o.id DESC LIMIT 1) AS obligacion_id
        FROM inmuebles_ph i
        """
    )
    idx: dict[tuple[int, str], list] = {}
    for r in cur.fetchall():
        idx.setdefault((int(r["conjunto_id"]), clave_unidad(r["torre_apto"])), []).append(r)
    for f in filas:
        m = idx.get((int(f["conjunto_id"]), f["unidad"]), [])
        f["inmueble_id"] = int(m[0]["inmueble_id"]) if len(m) == 1 else None
        f["obligacion_id"] = int(m[0]["obligacion_id"]) if len(m) == 1 and m[0]["obligacion_id"] else None


def insertar_historial_predictivo(cur, filas: list[dict[str, Any]]) -> int:
    if not filas:
        return 0
    vincular_unidades(cur, filas)
    sql = (
        f"INSERT INTO historial_pagos_predictivo ({', '.join(COLUMNAS)}) VALUES %s "
        "ON CONFLICT DO NOTHING"
    )
    execute_values(cur, sql, [tuple((0 if c == "linea" and f.get(c) is None else f.get(c)) for c in COLUMNAS) for f in filas], page_size=1000)
    return cur.rowcount


