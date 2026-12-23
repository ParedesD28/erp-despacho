"""Formulario público de diagnóstico de cartera (gestionlegal.co).

Guarda la solicitud en la tabla nueva `consultas_web`. No toca contactos,
procesos ni el resto del esquema. Los textos de las listas deben coincidir
con las opciones del formulario en templates/landing_gestionlegal.html.
"""
from __future__ import annotations

import html
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

from fastapi.responses import HTMLResponse, JSONResponse
from psycopg2.extras import RealDictCursor

import csrf_guard
import db
from observability import _json_log

WHATSAPP_PUBLICO = "320 293 7064"
ZONA = ZoneInfo("America/Bogota")

TIPOS = ("Empresa o comercio", "Propiedad horizontal", "Otro")
DEUDORES = ("1 a 5", "6 a 20", "21 a 50", "Más de 50", "Todavía no lo sé")
MONTOS = (
    "Menos de 5 millones",
    "5 a 20 millones",
    "20 a 100 millones",
    "Más de 100 millones",
    "Todavía no lo sé",
)
SOPORTES = (
    "Facturas",
    "Pagarés",
    "Contratos",
    "Remisiones o comprobantes",
    "Correos o mensajes",
    "Otro",
)
VIAS = (
    "Con documento firmado (factura, pagaré o contrato)",
    "Sin documento firmado (remisiones, comprobantes, conversaciones)",
    "Con ambos",
    "No estoy seguro",
)
ANTIGUEDAD = (
    "Menos de 3 meses",
    "3 a 12 meses",
    "1 a 3 años",
    "Más de 3 años",
    "Todavía no lo sé",
)

MENSAJE_OK = (
    "Recibimos el diagnóstico. Le escribimos al WhatsApp o al correo que dejó "
    "para coordinar el siguiente paso."
)
MENSAJE_FALLO = (
    f"No pude guardar la solicitud en este momento. Escríbame por WhatsApp "
    f"al {WHATSAPP_PUBLICO} y la reviso por ahí."
)
MENSAJE_CUPO = (
    f"Llegaron varias solicitudes seguidas desde esta conexión. Espere un momento "
    f"o escríbame por WhatsApp al {WHATSAPP_PUBLICO}."
)
MENSAJE_ORIGEN = (
    f"No pude recibir el formulario desde esta página. Escríbame por WhatsApp "
    f"al {WHATSAPP_PUBLICO}."
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u200b]")
_VENTANA_SEG = 3600
_TOPE = 8
_cupos: dict[str, deque] = {}
_cupo_lock = threading.Lock()


class ConsultaInvalida(ValueError):
    """El visitante puede corregir el dato y volver a enviar."""


def reiniciar_cupos() -> None:
    with _cupo_lock:
        _cupos.clear()


def cupo_disponible(ip: str, ahora: Optional[float] = None) -> bool:
    """Como máximo `_TOPE` envíos por IP en una hora, en esta instancia."""
    marca = time.monotonic() if ahora is None else float(ahora)
    clave = (ip or "desconocida").strip() or "desconocida"
    with _cupo_lock:
        cola = _cupos.setdefault(clave, deque())
        while cola and marca - cola[0] > _VENTANA_SEG:
            cola.popleft()
        if len(cola) >= _TOPE:
            return False
        cola.append(marca)
        if len(_cupos) > 20000:
            viejas = [k for k, v in _cupos.items() if not v or marca - v[-1] > _VENTANA_SEG]
            for k in viejas:
                _cupos.pop(k, None)
        return True


def _texto(valor: Any, tope: int) -> str:
    texto = _CONTROL.sub("", str(valor or ""))
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = re.sub(r"[ \t]+", " ", texto).strip()
    return texto[:tope]


def _opcion(valor: Any, permitidas: Iterable[str], mensaje: str) -> str:
    texto = _texto(valor, 80)
    if texto not in permitidas:
        raise ConsultaInvalida(mensaje)
    return texto


def contacto_valido(valor: str) -> bool:
    if "@" in valor:
        return bool(_EMAIL.match(valor)) and len(valor) <= 160
    digitos = re.sub(r"\D", "", valor)
    return 7 <= len(digitos) <= 15 and len(valor) <= 40


def validar(datos: Mapping[str, Any]) -> dict[str, str]:
    """Normaliza el formulario. Lanza ConsultaInvalida con un mensaje claro."""
    nombre = _texto(datos.get("nombre"), 160)
    if len(nombre) < 2:
        raise ConsultaInvalida("Escriba su nombre o el de la empresa.")

    contacto = _texto(datos.get("contacto"), 160)
    if not contacto_valido(contacto):
        raise ConsultaInvalida("Escriba un WhatsApp o un correo donde podamos responderle.")

    tipo = _opcion(datos.get("tipo"), TIPOS, "Elija si escribe por una empresa, un conjunto u otro asunto.")
    deudores = _opcion(
        datos.get("deudores"),
        DEUDORES,
        "Elija un número aproximado de deudores.",
    )
    monto = _opcion(datos.get("monto"), MONTOS, "Elija un monto aproximado vencido.")
    antiguedad = _opcion(
        datos.get("antiguedad"),
        ANTIGUEDAD,
        "Elija desde cuándo, aproximadamente, está vencida la deuda.",
    )

    crudos = datos.get("soportes") or []
    if isinstance(crudos, str):
        crudos = [crudos]
    elegidos = {_texto(item, 40) for item in crudos}
    soportes = [item for item in SOPORTES if item in elegidos]
    if not soportes:
        raise ConsultaInvalida("Marque al menos un soporte.")

    via = _opcion(
        datos.get("via"),
        VIAS,
        "Elija con qué soportes cuenta la deuda.",
    )
    ciudad = _texto(datos.get("ciudad"), 80)
    nota = _texto(datos.get("nota"), 800)
    if _texto(datos.get("autorizacion"), 20).lower() not in {"si", "sí", "1", "on", "true"}:
        raise ConsultaInvalida("Para enviar el diagnóstico necesita autorizar el uso de sus datos.")

    return {
        "tipo": tipo,
        "nombre": nombre,
        "contacto": contacto,
        "deudores": deudores,
        "monto": monto,
        "soportes": ", ".join(soportes),
        "antiguedad": antiguedad,
        "nota": nota,
        "ciudad": ciudad,
        "via_soportes": via,
    }


def guardar(limpio: Mapping[str, str]) -> int:
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO consultas_web
                        (tipo, nombre, contacto, deudores, monto, soportes, antiguedad, nota,
                         ciudad, via_soportes)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        limpio["tipo"],
                        limpio["nombre"],
                        limpio["contacto"],
                        limpio["deudores"],
                        limpio["monto"],
                        limpio["soportes"],
                        limpio["antiguedad"],
                        limpio["nota"] or None,
                        limpio.get("ciudad") or None,
                        limpio.get("via_soportes") or None,
                    ),
                )
                fila = cur.fetchone()
        if not fila:
            raise RuntimeError("insert sin id")
        return int(fila["id"] if isinstance(fila, dict) else fila[0])
    finally:
        conn.release()


def _formato_fecha(valor: Any) -> str:
    if not isinstance(valor, datetime):
        return "" if valor is None else str(valor)
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=timezone.utc)
    return valor.astimezone(ZONA).strftime("%d/%m/%Y %H:%M")


def enlace_respuesta(contacto: str) -> Optional[str]:
    texto = (contacto or "").strip()
    if "@" in texto and _EMAIL.match(texto):
        return "mailto:" + texto
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) == 10:
        digitos = "57" + digitos
    if 11 <= len(digitos) <= 15:
        return "https://wa.me/" + digitos
    return None


def listar(limite: int = 200) -> list[dict[str, Any]]:
    tope = max(1, min(int(limite), 200))
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, creado_en, tipo, nombre, contacto, deudores, monto,
                       soportes, antiguedad, nota, ciudad, via_soportes
                FROM consultas_web
                ORDER BY creado_en DESC, id DESC
                LIMIT %s
                """,
                (tope,),
            )
            filas = cur.fetchall() or []
        salida = []
        for fila in filas:
            item = dict(fila)
            item["cuando"] = _formato_fecha(item.get("creado_en"))
            item["respuesta"] = enlace_respuesta(str(item.get("contacto") or ""))
            salida.append(item)
        return salida
    finally:
        conn.release()


async def _leer_formulario(request) -> dict[str, Any]:
    form = await request.form()
    return {
        "nombre": form.get("nombre"),
        "contacto": form.get("contacto"),
        "tipo": form.get("tipo"),
        "deudores": form.get("deudores"),
        "monto": form.get("monto"),
        "soportes": form.getlist("soporte"),
        "antiguedad": form.get("antiguedad"),
        "nota": form.get("nota"),
        "ciudad": form.get("ciudad"),
        "via": form.get("via"),
        "autorizacion": form.get("autorizacion"),
        "sitio_web": form.get("sitio_web"),
    }


def _pagina(ok: bool, mensaje: str) -> str:
    titulo = "Diagnóstico recibido" if ok else "No se pudo enviar"
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(titulo)} | Gestión Legal</title>
  <link rel="icon" href="/static/img/marca-despacho.svg" type="image/svg+xml">
  <style>
    body {{ margin: 0; background: #f6f1e7; color: #1c2430;
      font-family: "Segoe UI", sans-serif; font-size: 1.125rem; line-height: 1.55; }}
    main {{ width: min(40rem, 100%); margin: 0 auto; padding: 2.5rem 1.25rem; }}
    h1 {{ font-family: Georgia, serif; color: #1c3348; font-weight: 560; line-height: 1.15; }}
    a {{ color: #1c3348; font-weight: 650; }}
  </style>
</head>
<body>
  <main>
    <p>Gestión Legal</p>
    <h1>{html.escape(titulo)}</h1>
    <p>{html.escape(mensaje)}</p>
    <p><a href="/#diagnostico">Volver al formulario</a></p>
    <p><a href="https://wa.me/573202937064?text=Hola%2C%20quiero%20revisar%20la%20cartera%20de%20mi%20empresa">WhatsApp {WHATSAPP_PUBLICO}</a></p>
  </main>
</body>
</html>
"""


def _empaquetar(request, status: int, ok: bool, mensaje: str):
    accept = (request.headers.get("accept") or "").lower()
    if "application/json" in accept:
        return JSONResponse({"ok": ok, "mensaje": mensaje}, status_code=status)
    return HTMLResponse(_pagina(ok, mensaje), status_code=status)


async def responder(request):
    """POST público. El middleware no aplica CSRF a rutas públicas: se revisa aquí."""
    if not csrf_guard.origen_permitido(request.headers):
        _json_log("WARNING", "consulta_web_origen_rechazado")
        return _empaquetar(request, 403, False, MENSAJE_ORIGEN)

    ip = getattr(request.state, "client_ip", None) or "desconocida"
    if not cupo_disponible(str(ip)):
        _json_log("INFO", "consulta_web_rate_limit")
        return _empaquetar(request, 429, False, MENSAJE_CUPO)

    datos = await _leer_formulario(request)
    if _texto(datos.get("sitio_web"), 200):
        _json_log("INFO", "consulta_web_descartada", motivo="honeypot")
        return _empaquetar(request, 200, True, MENSAJE_OK)

    try:
        limpio = validar(datos)
    except ConsultaInvalida as exc:
        return _empaquetar(request, 400, False, str(exc) or "Revise los datos e intente de nuevo.")

    try:
        consulta_id = guardar(limpio)
    except Exception as exc:
        _json_log("ERROR", "consulta_web_guardar_fallo", error=type(exc).__name__)
        return _empaquetar(request, 503, False, MENSAJE_FALLO)

    _json_log("INFO", "consulta_web_recibida", id=consulta_id, tipo=limpio["tipo"])
    return _empaquetar(request, 200, True, MENSAJE_OK)
