"""Carga inicial de historial_pagos_predictivo (solo para el predictivo).

Carga:
  1. Los movimientos de los estados de cuenta (fuente estado_cuenta).
  2. Todas las facturas mensuales de los PDF indicados (fuente factura), incluidas las
     unidades que están al día y las que no están en el ERP.

No escribe en expensas_ph ni en ninguna otra tabla.

Uso:
  python scripts/cargar_historial_predictivo.py --manifiesto /ruta/carga.json            # solo muestra lo que cargaría
  python scripts/cargar_historial_predictivo.py --manifiesto /ruta/carga.json --aplicar  # escribe en historial_pagos_predictivo
  CARGA_INICIAL_PREDICTIVO=/ruta/carga.json python scripts/cargar_historial_predictivo.py

El manifiesto no se guarda en el repositorio: indica rutas de estados de cuenta y
facturas con datos de deudores. Pase la ruta con --manifiesto o con la variable
de entorno CARGA_INICIAL_PREDICTIVO.

El manifiesto es un JSON:
  {
    "estados":  [{"archivo": "/ruta/124.txt", "conjunto_id": 35, "unidad": "1-24"}],
    "facturas": [{"archivo": "/ruta/facturas.pdf", "conjunto_id": 35}]
  }

Por seguridad no escribe en una base alojada en Neon salvo que se pase
--permitir-produccion, que solo debe usarse cuando Diego apruebe la publicación.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from psycopg2.extras import RealDictCursor, execute_values  # noqa: E402

import db  # noqa: E402
from historial_predictivo_carga import (  # noqa: E402
    clave_unidad,
    filas_desde_facturas,
    insertar_historial_predictivo,
)

DOC_RE = re.compile(
    r"^\s*(?P<con>.+?)\s+(?P<doc>FAC|RDC|CAJ|CDN|NCR|NDE)\s+(?P<num>\d+)\s+"
    r"(?P<fecha>\d{4}[./-]\d{2}[./-]\d{2})\s+(?P<valor>[\d.,-]+)\s+(?P<abono>[\d.,-]+)\s+(?P<saldo>[\d.,-]+)\s*$"
)
DOCS_PAGO = ("RDC", "CAJ")


def _monto(s: str) -> float:
    s = str(s or "").strip().replace(" ", "")
    if not s:
        return 0.0
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) != 3 else s.replace(",", "")
    elif "." in s and len(s.split(".")[-1]) == 3:
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _fecha(s: str) -> Optional[date]:
    m = re.match(r"^(\d{4})[./-](\d{2})[./-](\d{2})$", str(s or "").strip())
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def leer_estado(path: Path) -> tuple[list[dict[str, Any]], Optional[date], int]:
    filas = []
    malas = 0
    texto = path.read_text(encoding="utf-8", errors="replace")
    for linea in texto.splitlines():
        m = DOC_RE.match(linea)
        if not m:
            if re.search(r"\b(FAC|RDC|CAJ|CDN|NCR|NDE)\b\s+\d+\s+\d{4}[./-]\d{2}", linea):
                malas += 1
            continue
        f = _fecha(m.group("fecha"))
        if not f:
            malas += 1
            continue
        filas.append({
            "concepto": m.group("con").strip(),
            "documento": f"{m.group('doc')} {m.group('num')}",
            "doc": m.group("doc"),
            "fecha": f,
            "valor": _monto(m.group("valor")),
            "abono": _monto(m.group("abono")),
            "saldo": _monto(m.group("saldo")),
        })
    m = re.search(r"hasta\s+(\d{4}[./-]\d{2}[./-]\d{2})", texto)
    corte = _fecha(m.group(1)) if m else (filas[-1]["fecha"] if filas else None)
    return filas, corte, malas


def filas_desde_estado(path: Path, conjunto_id: int, unidad: str) -> tuple[list[dict[str, Any]], int]:
    filas, corte, malas = leer_estado(path)
    unidad_c = clave_unidad(unidad)
    salida = []
    for n, f in enumerate(filas, 1):
        pago = f["abono"] if f["doc"] in DOCS_PAGO and f["abono"] > 0 else 0.0
        facturado = f["valor"] if f["doc"] == "FAC" else None
        salida.append({
            "conjunto_id": int(conjunto_id),
            "unidad": unidad_c,
            "ref_pago": None,
            "periodo_anio": f["fecha"].year,
            "periodo_mes": f["fecha"].month,
            "fecha": f["fecha"],
            "concepto": f["concepto"],
            "documento": f["documento"],
            "linea": n,
            "valor_facturado": facturado,
            "valor_pagado": pago,
            "saldo_anterior": None,
            "pago_anio": f["fecha"].year if pago else None,
            "pago_mes": f["fecha"].month if pago else None,
            "fuente": "estado_cuenta",
            "archivo_origen": path.name,
            "corte_estado": corte,
            "lote_facturacion_id": None,
        })
    return salida, malas


def ruta_manifiesto(cli: Optional[str] = None) -> Path:
    """Ruta del manifiesto: --manifiesto, o si falta, CARGA_INICIAL_PREDICTIVO."""
    texto = str(cli or "").strip() or str(os.getenv("CARGA_INICIAL_PREDICTIVO") or "").strip()
    if not texto:
        raise SystemExit(
            "Indique el manifiesto con --manifiesto o la variable de entorno CARGA_INICIAL_PREDICTIVO."
        )
    ruta = Path(texto).expanduser()
    if not ruta.is_file():
        raise SystemExit(f"No se encontró el manifiesto: {ruta}")
    return ruta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--manifiesto",
        default="",
        help="Ruta al JSON del manifiesto. Si se omite, se usa CARGA_INICIAL_PREDICTIVO.",
    )
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--permitir-produccion", action="store_true")
    args = ap.parse_args()

    man = json.loads(ruta_manifiesto(args.manifiesto).read_text(encoding="utf-8"))
    from facturacion_mensual_parser import parse_facturacion_pdf, periodo_desde_facturas

    filas: list[dict[str, Any]] = []
    resumen = {"estados": 0, "filas_estado": 0, "facturas_pdf": 0, "filas_factura": 0, "lineas_no_leidas": 0}
    hashes = set()
    for e in man.get("estados", []):
        p = Path(e["archivo"])
        fs, malas = filas_desde_estado(p, int(e["conjunto_id"]), e["unidad"])
        filas.extend(fs)
        resumen["estados"] += 1
        resumen["filas_estado"] += len(fs)
        resumen["lineas_no_leidas"] += malas
    for fa in man.get("facturas", []):
        p = Path(fa["archivo"])
        data = p.read_bytes()
        h = hashlib.sha256(data).hexdigest()
        if h in hashes:
            print(f"PDF repetido, se omite: {p.name}")
            continue
        hashes.add(h)
        invoices = parse_facturacion_pdf(data)
        anio, mes = periodo_desde_facturas(invoices)
        fs = filas_desde_facturas(invoices, int(fa["conjunto_id"]), anio, mes, p.name)
        filas.extend(fs)
        resumen["facturas_pdf"] += 1
        resumen["filas_factura"] += len(fs)
        print(f"{p.name}: {len(invoices)} facturas, periodo {anio}-{mes:02d}, conjunto {fa['conjunto_id']}")

    unidades = {(f["conjunto_id"], f["unidad"]) for f in filas}
    print(json.dumps({**resumen, "unidades": len(unidades)}, ensure_ascii=False))
    if not args.aplicar:
        print("Modo de prueba: no se escribió nada. Use --aplicar para cargar.")
        return 0

    dsn = os.getenv("DATABASE_URL", "")
    if "neon.tech" in dsn and not args.permitir_produccion:
        print("La base es de producción (Neon). No se carga hasta que Diego lo apruebe.")
        return 2

    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                n = insertar_historial_predictivo(cur, filas)
                print(f"Filas nuevas en historial_pagos_predictivo: {n}")
    finally:
        conn.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
