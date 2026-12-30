"""Tipificación de las gestiones del CRM.

Las gestiones anteriores a estas columnas quedan sin tipificar. El carteo y el
correo siguen pudiendo registrarse por sus propios flujos; aquí el encargado
elige canal, resultado de contacto y resultado de gestión.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

CANALES = (
    ("LLAMADA", "Llamada", "Llamada Telefónica"),
    ("WHATSAPP", "WhatsApp", "Mensaje de WhatsApp"),
    ("SMS", "SMS", "SMS"),
    ("CORREO", "Correo", "Correo Electrónico"),
    ("CARTEO", "Carteo", "Carteo físico"),
    ("VISITA", "Visita", "Visita Presencial"),
)

RESULTADOS_CONTACTO = (
    ("CONTACTADO_TITULAR", "Contactado titular"),
    ("CONTACTADO_TERCERO", "Contactado tercero"),
    ("NO_CONTESTA", "No contesta"),
    ("NUMERO_ERRADO", "Número errado o no existe"),
    ("BUZON", "Buzón"),
    ("MENSAJE_LEIDO", "Mensaje leído sin respuesta"),
)

RESULTADOS_GESTION = (
    ("PROMESA_PAGO", "Promesa de pago"),
    ("SOLICITA_ACUERDO", "Solicita acuerdo"),
    ("PAGO_O_SOPORTE", "Pagó o envía soporte"),
    ("SE_NIEGA", "Se niega o discute la deuda"),
    ("DIFICIL_ECONOMIA", "Difícil situación económica"),
    ("INMUEBLE_ARRENDADO", "Inmueble arrendado"),
    ("VENDIO_INMUEBLE", "Vendió el inmueble"),
    ("FALLECIDO", "Fallecido"),
    ("SIN_RESULTADO", "Sin resultado"),
)

CANAL_CODIGOS = {c[0] for c in CANALES}
CONTACTO_CODIGOS = {c[0] for c in RESULTADOS_CONTACTO}
GESTION_CODIGOS = {c[0] for c in RESULTADOS_GESTION}
CANAL_A_TIPO = {c[0]: c[2] for c in CANALES}
TIPO_A_CANAL = {c[2]: c[0] for c in CANALES}
ETIQUETA_CANAL = {c[0]: c[1] for c in CANALES}
ETIQUETA_CONTACTO = {c[0]: c[1] for c in RESULTADOS_CONTACTO}
ETIQUETA_GESTION = {c[0]: c[1] for c in RESULTADOS_GESTION}


def _fecha(valor: Any) -> Optional[date]:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()[:10]
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def validar_promesa(fecha_valor: Any, valor: Any, hoy: date) -> tuple[date, float]:
    fecha = _fecha(fecha_valor)
    if fecha is None:
        raise ValueError("La promesa de pago necesita fecha y valor.")
    try:
        monto = float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("La promesa de pago necesita fecha y valor.")
    if monto <= 0:
        raise ValueError("El valor de la promesa debe ser mayor que cero.")
    if fecha < hoy:
        raise ValueError("La fecha de la promesa no puede estar en el pasado.")
    if fecha.year not in (hoy.year, hoy.year + 1):
        raise ValueError("Revise el año de la promesa: no coincide con el año en curso.")
    if (fecha - hoy).days > 366:
        raise ValueError("La fecha de la promesa queda demasiado lejos.")
    return fecha, round(monto, 2)


def normalizar(
    *,
    canal: Any,
    resultado_contacto: Any,
    resultado_gestion: Any,
    promesa_fecha: Any,
    promesa_valor: Any,
    hoy: date,
    tipo_contacto: Any = None,
) -> dict[str, Any]:
    canal_n = str(canal or "").strip().upper()
    if not canal_n and tipo_contacto:
        canal_n = TIPO_A_CANAL.get(str(tipo_contacto).strip(), "")
    contacto_n = str(resultado_contacto or "").strip().upper()
    gestion_n = str(resultado_gestion or "").strip().upper()
    if canal_n not in CANAL_CODIGOS:
        raise ValueError("Elija el canal de la gestión.")
    if contacto_n not in CONTACTO_CODIGOS:
        raise ValueError("Elija el resultado del contacto.")
    if gestion_n not in GESTION_CODIGOS:
        raise ValueError("Elija el resultado de la gestión.")
    fecha = None
    valor = None
    if gestion_n == "PROMESA_PAGO":
        fecha, valor = validar_promesa(promesa_fecha, promesa_valor, hoy)
    return {
        "canal": canal_n,
        "tipo_contacto": CANAL_A_TIPO[canal_n],
        "resultado_contacto": contacto_n,
        "resultado_gestion": gestion_n,
        "promesa_pago_fecha": fecha,
        "promesa_valor": valor,
    }


def etiqueta_fila(fila: dict[str, Any]) -> str:
    canal = ETIQUETA_CANAL.get(str(fila.get("canal") or ""), "")
    contacto = ETIQUETA_CONTACTO.get(str(fila.get("resultado_contacto") or ""), "")
    gestion = ETIQUETA_GESTION.get(str(fila.get("resultado_gestion") or ""), "")
    partes = [p for p in (canal, contacto, gestion) if p]
    return " · ".join(partes) if partes else "Sin tipificar"
