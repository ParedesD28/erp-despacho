"""Días hábiles con suspensiones, y las dos reglas del art. 317."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable, Optional

import desviaciones_procesales_service as dps
from fase2_catalogo import marco_alerta


def _como_fecha(valor) -> date:
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10])


def _mismo_juzgado(a, b) -> bool:
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold() and bool(str(a or "").strip())


def dia_suspendido(dia: date, suspensiones: Iterable[dict] = (), juzgado: Optional[str] = None) -> bool:
    for item in suspensiones or ():
        desde = _como_fecha(item.get("desde") or item.get("fecha_inicial"))
        hasta = _como_fecha(item.get("hasta") or item.get("fecha_final") or desde)
        if not (desde <= dia <= hasta):
            continue
        alcance = str(item.get("alcance") or "NACIONAL").upper()
        if alcance == "NACIONAL":
            return True
        if alcance == "JUZGADO" and _mismo_juzgado(item.get("juzgado"), juzgado):
            return True
    return False


def es_habil(dia: date, suspensiones: Iterable[dict] = (), juzgado: Optional[str] = None) -> bool:
    if not dps.es_dia_habil_judicial(dia):
        return False
    return not dia_suspendido(dia, suspensiones, juzgado)


def sumar_habiles(fecha_inicial: date, dias: int, suspensiones: Iterable[dict] = (), juzgado: Optional[str] = None) -> Optional[date]:
    """El plazo empieza el día hábil siguiente a la fecha inicial."""
    if not isinstance(fecha_inicial, date) or dias <= 0:
        return None
    actual = fecha_inicial
    faltan = int(dias)
    while faltan > 0:
        actual += timedelta(days=1)
        if es_habil(actual, suspensiones, juzgado):
            faltan -= 1
    return actual


def _aniversario(inicio: date, anios: int) -> date:
    try:
        return inicio.replace(year=inicio.year + anios)
    except ValueError:
        return date(inicio.year + anios, 3, 1)


def siguiente_habil(dia: date, suspensiones: Iterable[dict] = (), juzgado: Optional[str] = None) -> date:
    actual = dia
    while not es_habil(actual, suspensiones, juzgado):
        actual += timedelta(days=1)
    return actual


def fin_requerimiento_317(fecha_notificacion: date, suspensiones: Iterable[dict] = (), juzgado: Optional[str] = None) -> Optional[date]:
    """30 días hábiles contados desde el día siguiente a la notificación."""
    return sumar_habiles(fecha_notificacion, 30, suspensiones, juzgado)


def fin_inactividad_317(ultima_actuacion: date, *, con_sentencia: bool = False, suspensiones: Iterable[dict] = (), juzgado: Optional[str] = None) -> date:
    """Uno o dos años de almanaque desde el día siguiente. Si cae inhábil, pasa al hábil."""
    inicio = ultima_actuacion + timedelta(days=1)
    vence = _aniversario(inicio, 2 if con_sentencia else 1)
    return siguiente_habil(vence, suspensiones, juzgado)


def actuacion_reinicia_inactividad(marcada_no_impulsa: bool = False) -> bool:
    return not marcada_no_impulsa


def alerta_317(numero: int, calidad: Optional[str]) -> dict:
    codigo = "ART_317_1" if numero == 1 else "ART_317_2"
    return marco_alerta(codigo, calidad)
