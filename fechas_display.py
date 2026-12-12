"""Formato único de fechas en pantalla.

Los formularios y la base siguen en ISO (aaaa-mm-dd). Esto solo cambia
cómo se ve una fecha ya guardada:

- día solo → ``dd-mm-aaaa``
- día con hora → ``dd-mm-aaaa hh:mm a. m.`` o ``p. m.`` en America/Bogota

Una marca sin zona se toma como UTC (así guarda PostgreSQL en este ERP).
Colombia no cambia de hora.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional
from zoneinfo import ZoneInfo

ZONA_BOGOTA = ZoneInfo("America/Bogota")

_SOLO_FECHA = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def _en_bogota(momento: datetime) -> datetime:
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(ZONA_BOGOTA)


def _texto_fecha(dia: date) -> str:
    return f"{dia.day:02d}-{dia.month:02d}-{dia.year:04d}"


def _texto_hora(momento: datetime) -> str:
    local = _en_bogota(momento)
    sufijo = "a. m." if local.hour < 12 else "p. m."
    hora = local.hour % 12 or 12
    return f"{_texto_fecha(local.date())} {hora:02d}:{local.minute:02d} {sufijo}"


def _parsear_texto(texto: str) -> tuple[Optional[date], Optional[datetime]]:
    """Devuelve (fecha_sola, fecha_con_hora). Una de las dos, o ninguna."""
    limpio = texto.strip()
    if not limpio:
        return None, None
    solo = _SOLO_FECHA.match(limpio)
    if solo:
        try:
            return date(int(solo.group(1)), int(solo.group(2)), int(solo.group(3))), None
        except ValueError:
            return None, None
    candidato = limpio.replace("Z", "+00:00")
    if len(candidato) >= 10 and candidato[10:11] in ("T", " "):
        candidato = candidato[:10] + "T" + candidato[11:]
    try:
        momento = datetime.fromisoformat(candidato)
    except ValueError:
        return None, None
    if momento.tzinfo is None and momento.hour == 0 and momento.minute == 0 and momento.second == 0 and momento.microsecond == 0 and "T" not in limpio and ":" not in limpio:
        return momento.date(), None
    return None, momento


def formatear_fecha(valor) -> str:
    """Filtro de plantilla. Vacío si no hay valor. Si no se entiende, se deja igual."""
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return _texto_hora(valor)
    if isinstance(valor, date):
        return _texto_fecha(valor)
    texto = str(valor).strip()
    if not texto:
        return ""
    dia, momento = _parsear_texto(texto)
    if momento is not None:
        return _texto_hora(momento)
    if dia is not None:
        return _texto_fecha(dia)
    return texto


_TIPOS_DOCUMENTO = {"CC", "NIT", "CE", "TI", "PA", "PEP", "RC", "PPT", "TE"}
_PREFIJO_DOC = re.compile(
    r"^(CC|NIT|CE|TI|PA|PEP|RC|PPT|TE)\s*[:\-]?\s*(.+)$",
    re.IGNORECASE,
)
_NIT_CON_DV = re.compile(r"^\d{9}-\d$")


def formatear_pesos(valor) -> str:
    """Pesos con separador de miles colombiano: ``$7.717.730``."""
    if valor is None:
        return "$0"
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if not texto:
        return "$0"
    negativo = texto.startswith("-")
    if negativo:
        texto = texto[1:]
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        if re.fullmatch(r"\d{1,3}(,\d{3})+", texto):
            texto = texto.replace(",", "")
        else:
            texto = texto.replace(",", ".")
    elif texto.count(".") > 1:
        texto = texto.replace(".", "")
    elif "." in texto:
        entero_txt, fraccion = texto.split(".", 1)
        if len(fraccion) == 3 and entero_txt.isdigit():
            texto = entero_txt + fraccion
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        return f"${valor}"
    if negativo:
        numero = -numero
    signo = "-" if numero < 0 else ""
    cuantizado = abs(numero).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    entero = int(cuantizado.to_integral_value(rounding="ROUND_DOWN"))
    centavos = int((cuantizado - Decimal(entero)) * 100)
    miles = f"{entero:,}".replace(",", ".")
    if centavos:
        return f"{signo}${miles},{centavos:02d}"
    return f"{signo}${miles}"


def _leer_parte(parte, *nombres: str) -> str:
    if parte is None:
        return ""
    for nombre in nombres:
        if isinstance(parte, dict):
            valor = parte.get(nombre)
        else:
            valor = getattr(parte, nombre, None)
        if valor is not None and str(valor).strip():
            return str(valor).strip()
    return ""


def etiqueta_identificacion(parte) -> str:
    """``CC 42016719`` o ``NIT 805001157`` si hay tipo; si no, el número limpio."""
    raw = _leer_parte(parte, "identificacion")
    tipo = _leer_parte(
        parte, "tipo_identificacion", "tipo_documento", "tipo_id"
    ).upper().replace(".", "")
    if tipo in {"CEDULA", "CÉDULA"}:
        tipo = "CC"
    if tipo not in _TIPOS_DOCUMENTO:
        tipo = ""
    coincidencia = _PREFIJO_DOC.match(raw)
    if coincidencia:
        if not tipo:
            tipo = coincidencia.group(1).upper()
        raw = coincidencia.group(2).strip()
    raw = re.sub(r"\s+", "", raw)
    if not tipo and _NIT_CON_DV.fullmatch(raw):
        tipo = "NIT"
    if tipo in _TIPOS_DOCUMENTO and raw:
        return f"{tipo} {raw}"
    return raw


def instalar(*entornos) -> None:
    """Registra los filtros de pantalla en cada entorno Jinja2 o Jinja2Templates."""
    for entorno in entornos:
        if entorno is None:
            continue
        env = getattr(entorno, "env", entorno)
        filtros = getattr(env, "filters", None)
        if filtros is None:
            continue
        filtros["fecha"] = formatear_fecha
        filtros["pesos"] = formatear_pesos
        filtros["doc_id"] = etiqueta_identificacion
