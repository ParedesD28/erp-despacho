"""Términos judiciales del panel: solo desde hoy, vencidos aparte, sin repetir.

Una fila por expediente y término. Si el mismo término quedó grabado varias
veces, se queda el más útil:

- si hay una fecha de hoy en adelante, la más cercana (sigue vigente);
- si todas ya pasaron, la más reciente (el plazo que de verdad se venció).

No toca la base. ``fecha_vencimiento`` del resultado es un ``date``.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional


def _parse_fecha(valor) -> Optional[date]:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    if len(texto) < 10:
        return None
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        return None


def clave_termino(fila: dict) -> str:
    """Identidad del término: el título, y si no hay, la categoría."""
    titulo = " ".join(str(fila.get("titulo") or "").split()).casefold()
    if titulo:
        return titulo
    categoria = " ".join(str(fila.get("categoria") or "").split()).casefold()
    return categoria or "termino"


def _expediente(fila: dict) -> str:
    radicado = str(fila.get("radicado_interno") or "").strip()
    if radicado:
        return radicado
    obligacion = fila.get("obligacion_id")
    if obligacion:
        return f"obligacion:{obligacion}"
    return f"id:{fila.get('id')}"


def _id_fila(fila: dict) -> int:
    try:
        return int(fila.get("id") or 0)
    except (TypeError, ValueError):
        return 0


def clasificar_terminos(filas, hoy: date) -> dict[str, list[dict]]:
    """Parte los vencimientos abiertos en ``proximos`` (hoy en adelante) y ``vencidos``.

    Cada lista trae una sola fila por (expediente, término), ordenada por fecha.
    """
    if not isinstance(hoy, date) or isinstance(hoy, datetime):
        raise TypeError("hoy debe ser datetime.date")

    grupos: dict[tuple[str, str], list[tuple[date, dict]]] = {}
    for fila in filas or []:
        if not isinstance(fila, dict):
            continue
        fecha = _parse_fecha(fila.get("fecha_vencimiento"))
        if fecha is None:
            continue
        grupos.setdefault((_expediente(fila), clave_termino(fila)), []).append((fecha, fila))

    proximos: list[dict] = []
    vencidos: list[dict] = []
    for items in grupos.values():
        vigentes = [par for par in items if par[0] >= hoy]
        if vigentes:
            vigentes.sort(key=lambda par: (par[0], _id_fila(par[1])))
            fecha, fila = vigentes[0]
            destino = proximos
        else:
            pasados = sorted(items, key=lambda par: (par[0], _id_fila(par[1])))
            fecha, fila = pasados[-1]
            destino = vencidos
        elegido = dict(fila)
        elegido["fecha_vencimiento"] = fecha
        destino.append(elegido)

    proximos.sort(key=lambda fila: (fila["fecha_vencimiento"], str(fila.get("radicado_interno") or "")))
    vencidos.sort(key=lambda fila: (fila["fecha_vencimiento"], str(fila.get("radicado_interno") or "")))
    return {"proximos": proximos, "vencidos": vencidos}


def recortar(filas: list[dict], limite: int) -> tuple[list[dict], int]:
    """Devuelve (visibles, cuántos quedaron por fuera)."""
    tope = max(0, int(limite))
    return filas[:tope], max(0, len(filas) - tope)
