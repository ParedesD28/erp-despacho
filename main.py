"""Sistema de Gestión Judicial y ERP Inmobiliario.

Módulo principal de producción que consolida todas las rutas operativas,
liquidador de expensas PH, supervisión de agente y administración de expedientes.
"""
from __future__ import annotations

from dbrows import first_value, names_set, rows_as_dicts
import sms_router
import cartas_cobro_router
import certificados_deuda_router
import asyncio
import hmac
import io
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, List, Optional
from urllib.parse import urlencode, urlparse

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd
from psycopg2.extras import RealDictCursor
from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.encoders import jsonable_encoder
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import db
import rate_limit
import csrf_guard
import consultas_web
import session_store
import security
from security import (
    SESSION_COOKIE,
    clear_session_cookie,
    set_session_cookie,
    verify_password,
    verify_session,
)
import observability
from observability import _json_log
import tasas
import liquidador
import exportaciones
import expedientes_service
import catalogos_service
import crm_service
import acuerdo_export
import obligaciones_service
import obligacion_saldo_service
import radicacion_service
import bot_api
import grok_api
import m2m_keys
from vencimientos_estado import sql_abierto
import agent_supervision
import estado_cuenta_pdf_service
from estado_cuenta_pdf_service import (
    EstadoCuentaPdfError,
    MAX_ARCHIVOS_LOTE,
    MAX_PDF_BYTES,
)
import bolsa_global_estado_cuenta_service
import permisos
import usuarios_service
import usuarios_router
import portal_ph_router
import sync_rama_router
import facturacion_mensual_router
import tareas_router

app = FastAPI(title="Gestión Judicial ERP", version="2.0.0")
templates = Jinja2Templates(directory="templates")


@app.middleware("http")
async def _banner_modo_pruebas(request, call_next):
    response = await call_next(request)
    import modo_pruebas

    if not modo_pruebas.activo():
        return response
    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type:
        return response
    body = b""
    async for chunk in response.body_iterator:
        body += chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")
    html = body.decode("utf-8", errors="replace")
    if "banner-modo-pruebas" not in html:
        marca = html.lower().find("<body")
        if marca >= 0:
            cierre = html.find(">", marca)
            if cierre >= 0:
                banner = (
                    '<div id="banner-modo-pruebas" style="position:fixed;top:0;left:0;right:0;z-index:90;'
                    "background:#b45309;color:#fff;text-align:center;font:700 13px/1.4 sans-serif;"
                    'padding:8px 12px;">'
                    + modo_pruebas.BANNER_TEXTO
                    + '</div><style>body{padding-top:36px !important;}</style>'
                )
                html = html[: cierre + 1] + banner + html[cierre + 1 :]
    from starlette.responses import Response

    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(
        content=html,
        status_code=response.status_code,
        headers=headers,
        media_type=content_type.split(";")[0],
    )

import fechas_display

fechas_display.instalar(
    templates,
    sms_router.templates,
    cartas_cobro_router.templates,
    usuarios_router.templates,
    portal_ph_router.templates,
    sync_rama_router.templates,
    facturacion_mensual_router.templates,
    tareas_router.templates,
    agent_supervision.templates,
)

import api_recaudos

app.include_router(api_recaudos.router)
app.include_router(sync_rama_router.router)

def render_template(name: str, context: dict, status_code: int = 200):
    """Renderiza plantillas Jinja2 siendo compatible con cualquier versión de Starlette/FastAPI."""
    try:
        return templates.TemplateResponse(name, context, status_code=status_code)
    except TypeError:
        return templates.TemplateResponse(request=context.get("request"), name=name, context=context, status_code=status_code)


# Montaje de archivos estáticos (PDFs sensibles viven en private_pdfs/, no aquí).
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Inclusión de routers modulares M2M y supervisión
app.include_router(bot_api.router)
app.include_router(grok_api.router)
app.include_router(agent_supervision.router)
app.include_router(sms_router.router)
app.include_router(cartas_cobro_router.router)
app.include_router(certificados_deuda_router.router)
app.include_router(usuarios_router.router)
app.include_router(portal_ph_router.router)
app.include_router(facturacion_mensual_router.router)
app.include_router(tareas_router.router)
import fase2_router
app.include_router(fase2_router.router)

# Configuración global de observabilidad y captura de excepciones
observability.install_exception_handling(app)


# ==============================================================================
# MIDDLEWARE DE SEGURIDAD PRODUCTIVA
# ==============================================================================
# La clasificación de rutas (públicas / permiso requerido / default-deny) vive en
# permisos.py. Públicas: "/", "/login", "/health", "/landing", "/politica-de-datos",
# "/diagnostico-cartera", "/robots.txt", "/sitemap.xml", "/favicon.ico",
# /static/ (salvo /static/pdfs/), /api/bot/, /sms/api/ y /api/v1/cron/ (auth propia
# por key/secreto).
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
_JSON_PATH_PREFIXES = ("/api/", "/sms/api/", "/sms/wizard/", "/supervision-agente/api/")
_DUMMY_BCRYPT_HASH = security.hash_password("dummy-password-for-timing-equalization")


def _is_public_path(path: str) -> bool:
    return permisos.es_ruta_publica(path)


def _es_ruta_json(path: str) -> bool:
    return path.startswith(_JSON_PATH_PREFIXES)


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else None
    try:
        return rate_limit.client_ip(request.headers, str(peer) if peer else None)
    except Exception:
        return str(peer or "desconocida")


def _respuesta_error(request: Request, status_code: int, mensaje: str, headers: Optional[dict] = None):
    if _es_ruta_json(request.url.path):
        return JSONResponse({"error": mensaje}, status_code=status_code, headers=headers)
    return HTMLResponse(
        f"<!doctype html><meta charset='utf-8'><title>{status_code}</title>"
        f"<link rel='icon' href='/static/img/marca-despacho.svg' type='image/svg+xml'>"
        f"<p>{mensaje}</p>",
        status_code=status_code,
        headers=headers,
    )


def _redirect_login(clear_cookie: bool = True) -> RedirectResponse:
    response = RedirectResponse(url="/login", status_code=303)
    if clear_cookie:
        clear_session_cookie(response)
    return response


def _aplicar_contexto_permisos(request: Request, user_id: str) -> Optional[RedirectResponse]:
    """Carga perfil/permisos en request.state (fail-closed).

    Devuelve un redirect a /login (y borra la cookie) si el usuario no existe,
    está inactivo o no tiene un perfil válido. Si la BD no responde propaga
    ContextoAuthNoDisponible (el middleware contesta 503, nunca otorga acceso).
    """
    ctx = usuarios_service.contexto_auth_usuario(user_id)
    if not ctx.get("activo", False) or ctx.get("bloqueado"):
        _json_log("INFO", "sesion_bloqueada", motivo=ctx.get("motivo") or "inactivo")
        return _redirect_login()
    request.state.user_id = ctx["user_id"]
    request.state.user_nombre = ctx.get("nombre") or ""
    request.state.user_email = ctx.get("email") or ""
    request.state.perfil_codigo = ctx.get("perfil_codigo") or permisos.PERFIL_SIN_ACCESO
    request.state.perfil_nombre = ctx.get("perfil_nombre") or ""
    request.state.permisos = frozenset(ctx.get("permisos") or ())
    return None


def _revocar_sesion_presentada(request: Request) -> None:
    datos = security.parse_session(request.cookies.get(SESSION_COOKIE))
    if datos:
        if not session_store.revocar(datos.sid, datos.user_id, datos.expires_at):
            _json_log("ERROR", "sesion_revocacion_fallida")


def _login_error(request: Request, mensaje: str, status_code: int = 401, headers: Optional[dict] = None):
    response = render_template("login.html", {"request": request, "error": mensaje}, status_code=status_code)
    for k, v in (headers or {}).items():
        response.headers[k] = v
    return response


async def _procesar_login(request: Request, ip: str):
    import time

    try:
        form = await request.form()
        email = str(form.get("email") or "").strip().lower()
        password = str(form.get("password") or "")
        if not email or not password:
            rate_limit.limiter.login_failure(ip, "")
            return _login_error(request, "Credenciales incorrectas.")

        espera = rate_limit.limiter.login_blocked_for(ip, email)
        if espera:
            _json_log("INFO", "login_rate_limited", ip=ip, espera=espera)
            return _login_error(
                request,
                "Demasiados intentos. Espera unos minutos e inténtalo de nuevo.",
                status_code=429,
                headers={"Retry-After": str(espera)},
            )

        t_db = time.perf_counter()
        usuario = usuarios_service.obtener_usuario_por_email(email)
        db_ms = round((time.perf_counter() - t_db) * 1000, 1)
        # Se verifica siempre un bcrypt (hash ficticio si no existe) para no
        # revelar por tiempos si el correo está registrado.
        hash_guardado = usuario.get("password") if usuario else _DUMMY_BCRYPT_HASH
        t_hash = time.perf_counter()
        password_ok = verify_password(password, hash_guardado)
        bcrypt_ms = round((time.perf_counter() - t_hash) * 1000, 1)
        _json_log("INFO", "login_timing", db_ms=db_ms, bcrypt_ms=bcrypt_ms)
        if not usuario or not password_ok:
            rate_limit.limiter.login_failure(ip, email)
            _json_log("INFO", "login_failed", ip=ip)
            return _login_error(request, "Credenciales incorrectas.")

        if usuario.get("activo") is False:
            _json_log("INFO", "login_inactive")
            return _login_error(
                request, "Esta cuenta está desactivada. Contacta al administrador."
            )

        if not permisos.perfil_valido(usuario.get("perfil_codigo")):
            _json_log("WARNING", "login_sin_perfil", usuario_id=usuario.get("id"))
            return _login_error(
                request,
                "Tu cuenta no tiene un perfil asignado. Contacta al administrador.",
                status_code=403,
            )

        rate_limit.limiter.login_success(ip, email)
        _revocar_sesion_presentada(request)
        destino = permisos.home_path_para_perfil(usuario.get("perfil_codigo"))
        response = RedirectResponse(url=destino, status_code=303)
        set_session_cookie(response, str(usuario["id"]))
        _json_log("INFO", "login_success", perfil=usuario.get("perfil_codigo"))
        return response
    except Exception as exc:
        _json_log("ERROR", "login_error", error=repr(exc))
        return _login_error(request, "No fue posible iniciar sesión.", status_code=500)


def _auditar_m2m(request: Request, path: str, ip: str, status_code: int) -> None:
    """Log de auditoría de las llamadas hechas con la llave de Grok Bot.

    Solo consumidor, método, ruta (sin query), estado e IP: nunca cuerpo ni llaves.
    """
    if getattr(request.state, "m2m_consumer", None) != m2m_keys.CONSUMER_GROK:
        return
    _json_log(
        "INFO",
        "m2m_audit",
        consumidor=m2m_keys.CONSUMER_GROK,
        metodo=request.method,
        ruta=path,
        estado=status_code,
        ip=ip,
    )


async def _flujo_seguridad(request: Request, call_next):
    path = request.url.path
    ip = _client_ip(request)
    request.state.client_ip = ip

    espera = rate_limit.limiter.check_request(ip, path)
    if espera:
        _json_log("INFO", "rate_limit_global", ip=ip, path=path)
        return _respuesta_error(
            request, 429, "Demasiadas solicitudes. Inténtalo de nuevo en unos segundos.",
            headers={"Retry-After": str(espera)},
        )

    if (
        request.method not in _SAFE_METHODS
        and (path == "/login" or not _is_public_path(path))
        and not csrf_guard.origen_permitido(request.headers)
    ):
        _json_log("WARNING", "csrf_origen_rechazado", path=path, method=request.method)
        return _respuesta_error(request, 403, "Solicitud rechazada: origen no permitido.")

    if path == "/login" and request.method == "POST":
        return await _procesar_login(request, ip)

    if path == "/logout":
        _revocar_sesion_presentada(request)
        return _redirect_login()

    if not _is_public_path(path):
        token = request.cookies.get(SESSION_COOKIE)
        user_id = verify_session(token)
        if not user_id:
            return _redirect_login()
        try:
            sid = security.session_id_from_token(token)
            if sid and session_store.esta_revocada(sid):
                return _redirect_login()
            bloqueo = _aplicar_contexto_permisos(request, user_id)
        except (session_store.SesionNoVerificable, usuarios_service.ContextoAuthNoDisponible) as exc:
            _json_log("ERROR", "auth_no_disponible", error=repr(exc))
            return _respuesta_error(request, 503, "Servicio no disponible. Inténtalo de nuevo.")
        if bloqueo is not None:
            return bloqueo
        if permisos.denegar_acceso(request.state.permisos, request.method, path):
            _json_log(
                "INFO",
                "permiso_denegado",
                path=path,
                method=request.method,
                perfil=getattr(request.state, "perfil_codigo", None),
            )
            if _es_ruta_json(path):
                return JSONResponse({"error": "No autorizado"}, status_code=403)
            home = permisos.home_path_para_perfil(
                getattr(request.state, "perfil_codigo", None)
            )
            return _redirect(home, error="No tienes permiso para esa pantalla")
    elif path in permisos.PUBLIC_EXACT_PATHS and path != "/favicon.ico":
        # Ruta pública con sesión válida: hidrata permisos para vistas condicionales.
        token = request.cookies.get(SESSION_COOKIE)
        user_id = verify_session(token)
        if user_id:
            try:
                sid = security.session_id_from_token(token)
                if not (sid and session_store.esta_revocada(sid)):
                    _aplicar_contexto_permisos(request, user_id)
            except Exception as exc:
                _json_log("WARNING", "hidratacion_publica_omitida", error=repr(exc))

    try:
        response = await call_next(request)
    except Exception:
        _auditar_m2m(request, path, ip, 500)
        raise
    rate_limit.limiter.record_api_response(ip, path, response.status_code)
    _auditar_m2m(request, path, ip, response.status_code)
    return response


@app.middleware("http")
async def production_security_middleware(request: Request, call_next):
    response = await _flujo_seguridad(request, call_next)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# ==============================================================================
# HELPERS COMUNES
# ==============================================================================
def _redirect(path: str, **params) -> RedirectResponse:
    if not params:
        return RedirectResponse(url=path, status_code=303)
    sep = "&" if "?" in path else "?"
    query = urlencode(params)
    return RedirectResponse(url=f"{path}{sep}{query}", status_code=303)


def _generar_radicado_interno(cur) -> str:
    """Genera el ID interno secuencial EXP-xxxx, independiente del radicado Rama."""
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (71302541,))
    cur.execute(
        """
        SELECT COALESCE(
            MAX(CAST(SUBSTRING(radicado_interno FROM 5) AS BIGINT)),
            0
        ) AS max
        FROM procesos
        WHERE radicado_interno ~ '^EXP-[0-9]+$'
        """
    )
    row = cur.fetchone()
    # crear_expediente_completo usa RealDictCursor, por lo que la fila
    # debe leerse por nombre de columna, no por índice numérico.
    ultimo = int(row["max"] or 0) if row else 0
    return f"EXP-{ultimo + 1:04d}"

def cargar_inmuebles_ph(conn=None) -> list[dict]:
    external_conn = conn is not None
    if not external_conn:
        conn = db.get_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT i.id, i.conjunto_residencial, i.torre_apto, c.identificacion, c.nombre,
                   COALESCE(p.radicado_interno, 'SIN EXPEDIENTE') AS expediente,
                   (
                       SELECT o.id
                       FROM obligaciones o
                       WHERE o.inmueble_id=i.id
                         AND UPPER(COALESCE(o.fuente_saldo,''))='EXPENSAS_PH'
                         AND UPPER(COALESCE(o.estado,'ACTIVA')) NOT IN ('CANCELADA','ANULADA')
                       ORDER BY o.id DESC
                       LIMIT 1
                   ) AS obligacion_id
            FROM inmuebles_ph i
            JOIN contactos c ON i.contacto_id = c.id
            LEFT JOIN procesos p ON p.inmueble_id = i.id
            UNION
            SELECT i.id, i.conjunto_residencial, i.torre_apto, c.identificacion, c.nombre,
                   COALESCE(p.radicado_interno, 'SIN EXPEDIENTE') AS expediente,
                   (
                       SELECT o.id
                       FROM obligaciones o
                       WHERE o.inmueble_id=i.id
                         AND UPPER(COALESCE(o.fuente_saldo,''))='EXPENSAS_PH'
                         AND UPPER(COALESCE(o.estado,'ACTIVA')) NOT IN ('CANCELADA','ANULADA')
                       ORDER BY o.id DESC
                       LIMIT 1
                   ) AS obligacion_id
            FROM inmuebles_ph i
            JOIN procesos p ON p.inmueble_id = i.id
            JOIN proceso_partes pp ON pp.radicado_interno = p.radicado_interno
                                   AND pp.rol='DEMANDADO'
            JOIN contactos c ON c.id = pp.contacto_id
            ORDER BY expediente DESC, nombre ASC
        """)
        lista = [
            {"id": r[0], "conjunto_residencial": r[1], "torre_apto": r[2], "apto": r[2], "cedula": r[3], "nombre": r[4], "expediente": r[5], "obligacion_id": r[6]}
            for r in cur.fetchall()
        ]
        cur.close()
        return lista
    except Exception as e:
        print(f"[INMUEBLES] Error cargando inmuebles: {e}", flush=True)
        return []
    finally:
        if not external_conn and conn:
            conn.release()


def sumar_dias_habiles(fecha_inicial: date, dias: int) -> date:
    fecha_actual = fecha_inicial
    dias_agregados = 0
    while dias_agregados < dias:
        fecha_actual += timedelta(days=1)
        if fecha_actual.weekday() < 5:
            dias_agregados += 1
    return fecha_actual


# ==============================================================================
# RUTAS BÁSICAS / VISTAS DE NAVEGACIÓN
# ==============================================================================
@app.get("/", include_in_schema=False)
def root_compat(request: Request):
    """
    Ruta raíz: Si el usuario ya cuenta con sesión activa autenticada,
    lo redirige a su módulo correspondiente del ERP. Si no ha iniciado
    sesión (público general / visitantes de gestionlegal.co), muestra el portal institucional.
    """
    user_id = verify_session(request.cookies.get(SESSION_COOKIE))
    if user_id:
        destino = permisos.home_path_para_perfil(
            getattr(request.state, "perfil_codigo", None)
        )
        return RedirectResponse(url=destino, status_code=303)
    return render_template("landing_gestionlegal.html", {"request": request})


_FAVICON_SVG = Path(__file__).resolve().parent / "static" / "img" / "marca-despacho.svg"


@app.head("/favicon.ico", include_in_schema=False)
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(
        _FAVICON_SVG,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/health")
def health():
    # Respuesta inmediata para el health check de Render (evita timeouts de 5s)
    return {"status": "ok", "service": "erp-despacho"}


@app.head("/login", include_in_schema=False)
@app.get("/login")
def vista_login(request: Request):
    return render_template("login.html", {"request": request})


@app.get("/dashboard")
def vista_dashboard(request: Request):
    from observability import log_msg
    import time

    log_msg("🔍 [DASHBOARD]", "Petición recibida, solicitando conexión a BD...")
    t0 = time.perf_counter()
    conn = db.get_connection()
    log_msg("🔌 [DASHBOARD]", "Conexión a BD lista", ms=round((time.perf_counter() - t0) * 1000, 1))
    
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # 1. Total Procesos Activos (excluye INACTIVO)
            cur.execute(
                """
                SELECT COUNT(*) AS total
                FROM procesos
                WHERE UPPER(COALESCE(estado, 'ACTIVO')) <> 'INACTIVO'
                """
            )
            row_p = cur.fetchone()
            total_procesos = row_p["total"] if row_p else 0

            # 2. Total Inmuebles
            cur.execute("SELECT COUNT(*) AS total FROM inmuebles_ph")
            row_i = cur.fetchone()
            total_inmuebles = row_i["total"] if row_i else 0

            # 3. Acuerdos de Pago (excluye cuentas/procesos inactivos)
            hoy = date.today()
            acuerdos_hoy = []
            acuerdos_vencidos = []
            acuerdos_proximos = []
            monto_acuerdos_vigentes = 0.0
            excluye_proceso_inactivo = """
                AND NOT EXISTS (
                    SELECT 1
                    FROM proceso_obligaciones po_inact
                    JOIN procesos p_inact ON p_inact.radicado_interno = po_inact.radicado_interno
                    WHERE po_inact.obligacion_id = a.obligacion_id
                      AND UPPER(COALESCE(p_inact.estado, 'ACTIVO')) = 'INACTIVO'
                )
                AND NOT EXISTS (
                    SELECT 1
                    FROM procesos p_inm
                    WHERE a.inmueble_id IS NOT NULL
                      AND p_inm.inmueble_id = a.inmueble_id
                      AND UPPER(COALESCE(p_inm.estado, 'ACTIVO')) = 'INACTIVO'
                      AND NOT EXISTS (
                          SELECT 1
                          FROM procesos p_act
                          WHERE p_act.inmueble_id = a.inmueble_id
                            AND UPPER(COALESCE(p_act.estado, 'ACTIVO')) <> 'INACTIVO'
                      )
                )
            """

            if expedientes_service._table_exists(cur, "acuerdos_pago"):
                cur.execute(f"""
                    SELECT a.*, i.conjunto_residencial, i.torre_apto
                    FROM acuerdos_pago a
                    LEFT JOIN inmuebles_ph i ON a.inmueble_id = i.id
                    WHERE a.fecha_compromiso = %s AND a.estado = 'PENDIENTE'
                    {excluye_proceso_inactivo}
                    ORDER BY a.valor_acordado DESC
                """, (hoy,))
                acuerdos_hoy = [dict(r) for r in cur.fetchall()]

                cur.execute(f"""
                    SELECT a.*, i.conjunto_residencial, i.torre_apto
                    FROM acuerdos_pago a
                    LEFT JOIN inmuebles_ph i ON a.inmueble_id = i.id
                    WHERE a.fecha_compromiso < %s AND a.estado = 'PENDIENTE'
                    {excluye_proceso_inactivo}
                    ORDER BY a.fecha_compromiso DESC LIMIT 20
                """, (hoy,))
                acuerdos_vencidos = [dict(r) for r in cur.fetchall()]

                cur.execute(f"""
                    SELECT a.*, i.conjunto_residencial, i.torre_apto
                    FROM acuerdos_pago a
                    LEFT JOIN inmuebles_ph i ON a.inmueble_id = i.id
                    WHERE a.fecha_compromiso > %s AND a.fecha_compromiso <= %s + INTERVAL '7 days' AND a.estado = 'PENDIENTE'
                    {excluye_proceso_inactivo}
                    ORDER BY a.fecha_compromiso ASC LIMIT 20
                """, (hoy, hoy))
                acuerdos_proximos = [dict(r) for r in cur.fetchall()]

                cur.execute(f"""
                    SELECT COALESCE(SUM(valor_acordado), 0) AS suma
                    FROM acuerdos_pago a
                    WHERE a.estado = 'PENDIENTE'
                    {excluye_proceso_inactivo}
                """)
                row_s = cur.fetchone()
                monto_acuerdos_vigentes = float(row_s["suma"]) if row_s else 0.0

            # 4. Términos judiciales: desde hoy en «próximos»; los ya pasados
            # en «vencidos». Una fila por expediente y término.
            terminos_proximos = []
            terminos_vencidos = []
            terminos_proximos_ocultos = 0
            terminos_vencidos_ocultos = 0
            if expedientes_service._table_exists(cur, "vencimientos"):
                cur.execute(f"""
                    SELECT v.*
                    FROM vencimientos v
                    WHERE {sql_abierto('v')}
                      AND COALESCE(v.anulado, FALSE) = FALSE
                      AND COALESCE(v.tipo, 'PROCESAL') = 'PROCESAL'
                      AND NOT EXISTS (
                          SELECT 1
                          FROM proceso_obligaciones po_inact
                          JOIN procesos p_inact ON p_inact.radicado_interno = po_inact.radicado_interno
                          WHERE po_inact.obligacion_id = v.obligacion_id
                            AND UPPER(COALESCE(p_inact.estado, 'ACTIVO')) = 'INACTIVO'
                      )
                      AND NOT EXISTS (
                          SELECT 1
                          FROM procesos p_rad
                          WHERE v.radicado_interno IS NOT NULL
                            AND p_rad.radicado_interno = v.radicado_interno
                            AND UPPER(COALESCE(p_rad.estado, 'ACTIVO')) = 'INACTIVO'
                      )
                    ORDER BY v.fecha_vencimiento ASC
                """)
                import terminos_dashboard

                clasificados = terminos_dashboard.clasificar_terminos(
                    [dict(r) for r in cur.fetchall()],
                    hoy,
                )
                terminos_proximos, terminos_proximos_ocultos = terminos_dashboard.recortar(
                    clasificados["proximos"], 15
                )
                terminos_vencidos, terminos_vencidos_ocultos = terminos_dashboard.recortar(
                    clasificados["vencidos"], 15
                )

            # 4b. Alertas de sync Rama (in-ERP)
            import sync_procesos_service

            alertas_sync_unread = sync_procesos_service.contar_alertas_no_leidas(cur)
            alertas_sync_recientes = sync_procesos_service.listar_alertas_recientes(
                cur, limit=5, solo_no_leidas=True
            )

        # 5. Totales de cartera: snapshot (sin liquidar en cada refresh).
        try:
            totales_cartera = obligacion_saldo_service.leer_snapshot_cartera()
        except Exception as exc:
            log_msg("⚠️ [DASHBOARD CARTERA]", f"No se pudo leer snapshot: {exc}")
            totales_cartera = {
                "capital": 0.0,
                "intereses": 0.0,
                "honorarios": 0.0,
                "valor_cartera": 0.0,
                "total_actualizado": 0.0,
                "obligaciones_incluidas": 0,
                "obligaciones_sin_deuda": 0,
                "obligaciones_error": 0,
                "saldo_calculado_en": None,
                "fecha_corte": None,
                "actualizado": False,
            }

        log_msg("📊 [DASHBOARD BD]", f"Procesos={total_procesos} | Inmuebles={total_inmuebles} | Acuerdos Hoy={len(acuerdos_hoy)}")

        t_render = time.perf_counter()
        resp = render_template(
            "dashboard.html",
            {
                "request": request,
                "total_procesos": total_procesos,
                "total_inmuebles": total_inmuebles,
                "acuerdos_hoy": acuerdos_hoy,
                "acuerdos_vencidos": acuerdos_vencidos,
                "acuerdos_proximos": acuerdos_proximos,
                "monto_acuerdos_vigentes": monto_acuerdos_vigentes,
                "terminos_proximos": terminos_proximos,
                "terminos_vencidos": terminos_vencidos,
                "terminos_proximos_ocultos": terminos_proximos_ocultos,
                "terminos_vencidos_ocultos": terminos_vencidos_ocultos,
                "alertas_sync_unread": alertas_sync_unread,
                "alertas_sync_recientes": alertas_sync_recientes,
                "totales_cartera": totales_cartera,
                "hoy": str(hoy),
            },
        )
        log_msg("🎨 [DASHBOARD HTML]", "Plantilla generada exitosamente", ms=round((time.perf_counter() - t_render) * 1000, 1))
        return resp
    finally:
        conn.release()


@app.post("/dashboard/actualizar-cartera")
def dashboard_actualizar_cartera(request: Request):
    """Recalcula capital/intereses/honorarios y guarda el snapshot del dashboard."""
    from observability import log_msg
    import time

    t0 = time.perf_counter()
    try:
        user_id = str(getattr(request.state, "user_id", "") or "").strip() or None
        totales = obligacion_saldo_service.actualizar_snapshot_cartera(
            fecha_corte=date.today(),
            actualizado_por=user_id,
        )
        log_msg(
            "💰 [DASHBOARD CARTERA UPDATE]",
            (
                f"Cartera={totales.get('valor_cartera')} | "
                f"Capital={totales.get('capital')} | "
                f"Incluidas={totales.get('obligaciones_incluidas')}"
            ),
            ms=round((time.perf_counter() - t0) * 1000, 1),
        )
        return _redirect("/dashboard", mensaje="Cartera+actualizada")
    except Exception as exc:
        log_msg("⚠️ [DASHBOARD CARTERA UPDATE]", f"Error: {exc}")
        return _redirect("/dashboard", error="No+fue+posible+actualizar+la+cartera")


@app.get("/logout")
def cerrar_sesion():
    resp = RedirectResponse(url="/login", status_code=303)
    clear_session_cookie(resp)
    return resp


# ==============================================================================
# CONTACTOS
# ==============================================================================
@app.get("/contactos")
def contactos(request: Request, buscar_cedula: str | None = None):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cols = expedientes_service._cols(cur, "contactos")
            wanted = ["id", "identificacion", "nombre", "tipo", "telefono", "email", "direccion", "ciudad"]
            select_cols = [c for c in wanted if c in cols]
            if not select_cols:
                select_cols = ["id", "identificacion", "nombre", "tipo", "telefono", "email", "direccion", "ciudad"]
            sql = f"SELECT {', '.join(select_cols)} FROM contactos"
            args = []
            if buscar_cedula:
                term = buscar_cedula.split(" - ", 1)[0].strip()
                sql += " WHERE identificacion ILIKE %s OR nombre ILIKE %s"
                args = [f"%{term}%", f"%{buscar_cedula}%"]
            sql += " ORDER BY nombre ASC LIMIT 500"
            cur.execute(sql, args)
            rows = [dict(r) for r in cur.fetchall()]
            contacto_actual = rows[0] if buscar_cedula and rows else None
            canales = []
            if contacto_actual and expedientes_service._table_exists(cur, "contacto_canales"):
                cur.execute(
                    """
                    SELECT tipo, valor, es_principal, fuente, COALESCE(veces_reportado, 1) AS veces_reportado
                    FROM contacto_canales
                    WHERE contacto_id=%s
                    ORDER BY tipo, es_principal DESC, id
                    """,
                    (contacto_actual["id"],),
                )
                canales = [dict(r) for r in cur.fetchall()]
            return render_template(
                "contactos.html",
                {"request": request, "lista_contactos": rows, "contacto_actual": contacto_actual, "canales": canales},
            )
    finally:
        conn.release()


@app.post("/contactos/guardar")
def guardar_contacto(
    request: Request,
    identificacion: str = Form(...),
    nombre: str = Form(...),
    tipo: str = Form(...),
    telefono: str = Form(""),
    email: str = Form(""),
    direccion: str = Form(""),
    ciudad: str = Form("PEREIRA"),
    id_contacto: str | None = Form(None),
):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                cols = expedientes_service._cols(cur, "contactos")
                values = {
                    "identificacion": identificacion.strip(),
                    "nombre": nombre.strip(),
                    "tipo": tipo,
                    "telefono": telefono.strip(),
                    "email": email.strip(),
                    "direccion": direccion.strip(),
                    "ciudad": ciudad.strip() or "PEREIRA",
                }
                usable = [c for c in values if c in cols]
                if id_contacto and "id" in cols:
                    sets = ", ".join(f"{c}=%s" for c in usable)
                    cur.execute(f"UPDATE contactos SET {sets} WHERE id=%s", [values[c] for c in usable] + [id_contacto])
                else:
                    names = ", ".join(usable)
                    marks = ", ".join(["%s"] * len(usable))
                    if "identificacion" in cols:
                        cur.execute(
                            f"INSERT INTO contactos ({names}) VALUES ({marks}) "
                            f"ON CONFLICT (identificacion) DO UPDATE SET nombre=EXCLUDED.nombre, tipo=EXCLUDED.tipo",
                            [values[c] for c in usable],
                        )
                    else:
                        cur.execute(f"INSERT INTO contactos ({names}) VALUES ({marks})", [values[c] for c in usable])
        return _redirect("/contactos", mensaje="Contacto+guardado")
    except Exception as exc:
        print(f"[CONTACTOS] Error guardando contacto: {exc}", flush=True)
        return _redirect("/contactos", error="No+fue+posible+guardar+el+contacto")
    finally:
        conn.release()


# ==============================================================================
# RADICACIÓN Y PROCESOS
# ==============================================================================

@app.get("/conjuntos")
def conjuntos(request: Request, id: int | None = None):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            conjuntos = catalogos_service.listar_conjuntos(cur, activos=True)
            conjunto_actual = catalogos_service.obtener_conjunto(cur, id) if id else None
            unidades = (
                catalogos_service.listar_unidades_conjunto(cur, int(id))
                if id and conjunto_actual
                else []
            )
        return render_template(
            "conjuntos.html",
            {
                "request": request,
                "conjuntos": conjuntos,
                "conjunto_actual": conjunto_actual,
                "unidades": unidades,
            },
        )
    finally:
        conn.release()


@app.post("/conjuntos/guardar")
def guardar_conjunto(
    request: Request,
    nombre: str = Form(...),
    nit: str = Form(...),
    telefono: str = Form(""),
    email: str = Form(""),
    direccion: str = Form(""),
    ciudad: str = Form("PEREIRA"),
    id: str | None = Form(None),
):
    nombre = nombre.strip()
    nit = nit.strip()
    if not nombre or not nit:
        return _redirect("/conjuntos", error="Nombre+y+NIT+son+obligatorios")

    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                if id:
                    cur.execute(
                        "SELECT contacto_id FROM conjuntos_residenciales WHERE id=%s FOR UPDATE",
                        (int(id),),
                    )
                    actual = cur.fetchone()
                    if not actual:
                        raise ValueError("El conjunto no existe")
                    contacto_id = actual[0]
                else:
                    contacto_id = None

                cur.execute(
                    """
                    INSERT INTO contactos
                        (identificacion,nombre,tipo,telefono,email,direccion,ciudad)
                    VALUES (%s,%s,'Cliente',%s,%s,%s,%s)
                    ON CONFLICT (identificacion)
                    DO UPDATE SET
                        nombre=EXCLUDED.nombre,
                        tipo='Cliente',
                        telefono=EXCLUDED.telefono,
                        email=EXCLUDED.email,
                        direccion=EXCLUDED.direccion,
                        ciudad=EXCLUDED.ciudad
                    RETURNING id
                    """,
                    (
                        nit,
                        nombre,
                        telefono.strip(),
                        email.strip(),
                        direccion.strip(),
                        ciudad.strip().upper() or "PEREIRA",
                    ),
                )
                contacto_id = cur.fetchone()[0]

                if id:
                    cur.execute(
                        """
                        UPDATE conjuntos_residenciales
                        SET nombre=%s, contacto_id=%s, activo=TRUE
                        WHERE id=%s
                        """,
                        (nombre, contacto_id, int(id)),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO conjuntos_residenciales (nombre,contacto_id,activo)
                        VALUES (%s,%s,TRUE)
                        ON CONFLICT (nombre)
                        DO UPDATE SET contacto_id=EXCLUDED.contacto_id,activo=TRUE
                        """,
                        (nombre, contacto_id),
                    )

        return _redirect("/conjuntos", mensaje="Conjunto+guardado")
    except Exception as exc:
        print(f"[CONJUNTOS] Error guardando conjunto: {exc!r}", flush=True)
        return _redirect("/conjuntos", error="No+fue+posible+guardar+el+conjunto")
    finally:
        conn.release()


@app.get("/procesos")
def procesos(request: Request):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT identificacion, nombre FROM contactos WHERE tipo='Cliente' ORDER BY nombre LIMIT 500")
            clientes = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT identificacion, nombre FROM contactos WHERE tipo='Contraparte' ORDER BY nombre LIMIT 500")
            contrapartes = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT id, nombre FROM abogados ORDER BY nombre")
            abogados = [dict(r) for r in cur.fetchall()]
            tipos_proceso = catalogos_service.listar_tipos_proceso(cur, activos=True)
            tipos_obligacion = catalogos_service.listar_tipos_obligacion(cur, activos=True)
            conjuntos = catalogos_service.listar_conjuntos(cur, activos=True)
        import fase2_catalogo as _tramite

        return render_template("procesos.html", {
            "request": request,
            "contactos_clientes": clientes,
            "contactos_contrapartes": contrapartes,
            "abogados": abogados,
            "tipos_proceso": tipos_proceso,
            "tipos_obligacion": tipos_obligacion,
            "conjuntos": conjuntos,
            **_tramite.contexto_tramite(),
        })
    finally:
        conn.release()


@app.post("/crear_expediente_completo")
async def crear_expediente_completo(request: Request):
    """Adaptador HTTP del servicio canónico de radicación."""
    form = await request.form()

    naturaleza = str(form.get("naturaleza") or "").strip().upper()
    tipo_tramite_codigo = str(form.get("tipo_tramite_codigo") or "").strip().upper()
    calidad = str(form.get("calidad") or "").strip().upper()
    tipo_obligacion_codigo = str(form.get("tipo_obligacion") or "").strip().upper()
    tipo_cartera = str(form.get("tipo_cartera") or "").strip().upper()
    radicado_rama = str(form.get("radicado_rama") or "").strip().upper()

    abogado_raw = str(form.get("abogado_id") or "").strip()
    abogado_id = int(abogado_raw) if abogado_raw.isdigit() else None
    if abogado_id is None:
        session_user = getattr(request.state, "user_id", None)
        if str(session_user or "").isdigit():
            abogado_id = int(session_user)

    medidas = str(form.get("medidas_cautelares") or "").strip()
    conjunto_id_raw = str(form.get("conjunto_id") or "").strip()
    conjunto_nombre = str(form.get("conjunto_residencial") or "").strip()
    from certificados_deuda_repository import componer_torre_apto_form

    apto = componer_torre_apto_form(
        bloque=str(form.get("bloque") or "").strip(),
        apartamento=str(form.get("apartamento") or "").strip(),
        texto_legacy=str(form.get("apto") or "").strip(),
    )

    juzgado = None
    if tipo_cartera == "JURIDICO":
        numero = str(form.get("juzgado_numero") or "").strip()
        tipo_juzgado = str(form.get("juzgado_tipo") or "").strip()
        ciudad_juzgado = str(form.get("juzgado_ciudad") or "").strip()
        if numero:
            juzgado = " ".join(
                x for x in (numero, tipo_juzgado, ciudad_juzgado) if x
            ).strip() or None

    pretensiones = expedientes_service._parse_money(
        form.get("pretensiones_general"),
        default=0,
    )
    capital_titulo = expedientes_service._parse_money(
        form.get("capital_titulo"),
        default=0,
    )
    documento_referencia = str(form.get("documento_referencia") or "").strip()
    fecha_exigibilidad = str(form.get("fecha_exigibilidad") or "").strip()

    def split_values(name, new_id, new_name):
        vals = [x.strip() for x in form.getlist(name) if str(x).strip()]
        ids = [x.strip() for x in form.getlist(new_id) if str(x).strip()]
        names = [x.strip() for x in form.getlist(new_name) if str(x).strip()]
        if len(ids) != len(names):
            raise ValueError(
                "Hay nuevos contactos con identificación y nombre incompletos"
            )
        return vals, list(zip(ids, names))

    try:
        demandantes, nuevos_dem = split_values(
            "demandantes_existentes",
            "nuevo_dem_id",
            "nuevo_dem_nombre",
        )
        demandados, nuevos_ddo = split_values(
            "demandados_existentes",
            "nuevo_ddo_id",
            "nuevo_ddo_nombre",
        )

        resultado = radicacion_service.radicar_proceso(
            naturaleza=naturaleza,
            tipo_obligacion_codigo=tipo_obligacion_codigo,
            tipo_cartera=tipo_cartera,
            radicado_rama=radicado_rama,
            juzgado=juzgado,
            apto=apto,
            conjunto_id_raw=conjunto_id_raw,
            conjunto_nombre=conjunto_nombre,
            abogado_id=abogado_id,
            medidas=medidas,
            pretensiones=pretensiones,
            capital_titulo=capital_titulo,
            documento_referencia=documento_referencia,
            fecha_exigibilidad=fecha_exigibilidad,
            demandantes=demandantes,
            nuevos_dem=nuevos_dem,
            demandados=demandados,
            nuevos_ddo=nuevos_ddo,
            tipo_tramite_codigo=tipo_tramite_codigo,
            calidad=calidad,
        )
        print(
            f"[RADICACION] Proceso={resultado['radicado_interno']} | "
            f"Obligación={resultado['obligacion_id'] or 'NINGUNA'} | "
            f"Procedimiento={resultado['naturaleza']} | "
            f"Cartera={resultado['tipo_cartera']} | "
            f"Rama={resultado['estado_rama']}",
            flush=True,
        )
        return _redirect("/expedientes", mensaje="Proceso+radicado+exitosamente")
    except ValueError as exc:
        print(f"[PROCESOS] Validación en radicación: {exc!r}", flush=True)
        return _redirect("/procesos", error=str(exc) or "Datos de radicación no válidos")
    except Exception as exc:
        print(f"[PROCESOS] Error creando expediente: {exc!r}", flush=True)
        return _redirect("/procesos", error="No+fue+posible+radicar+el+proceso")


@app.post("/crear_proceso_cascada")
async def crear_proceso_cascada_compat(request: Request):
    """Compatibilidad explícita: la creación legacy ya no escribe procesos.

    Toda nueva radicación debe pasar por /crear_expediente_completo, que aplica
    el modelo canónico Proceso + Obligación en una sola transacción.
    """
    return _redirect(
        "/procesos",
        error="La+ruta+legacy+está+deshabilitada.+Use+Radicar+proceso.",
    )


# ==============================================================================
# EXPEDIENTES Y DETALLE
# ==============================================================================
@app.get("/expedientes")
def ver_expedientes(request: Request, estado: str = "ACTIVOS"):
    estado_filtro = str(estado or "ACTIVOS").strip().upper()
    if estado_filtro not in {"ACTIVOS", "INACTIVOS", "TODOS"}:
        estado_filtro = "ACTIVOS"
    # El combo Activos/Inactivos/Todos filtra en el navegador. Si solo se
    # pintan ACTIVOS, elegir Inactivos deja la tabla vacía.
    procesos_lista = expedientes_service.cargar_procesos_general_sin_duplicados("TODOS")
    import fase2_catalogo as _tramite

    return render_template(
        "expedientes.html",
        {
            "request": request,
            "procesos": procesos_lista,
            "estado_filtro": estado_filtro,
            **_tramite.contexto_tramite(),
        },
    )


@app.get("/expediente/{radicado}", include_in_schema=False)
def detalle_expediente(request: Request, radicado: str):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                proceso = expedientes_service._get_process(cur, radicado)
                if not proceso:
                    raise HTTPException(status_code=404, detail="Expediente no encontrado")
                stage = expedientes_service._sync_stage(cur, radicado)
                if stage:
                    proceso["etapa_actual"] = stage
                demandantes = expedientes_service._get_demandantes(cur, proceso)
                demandados = expedientes_service._get_demandados(cur, radicado)
                actuaciones = expedientes_service._get_actuaciones(cur, radicado)
                timeline = {"eventos": actuaciones, "tramos": [], "abierto": None, "totales": {"despacho": 0, "firma": 0}}
                import reloj_listado

                reloj = reloj_listado.reloj_sin_termino()
                reloj["totales"] = timeline["totales"]
                try:
                    import desviaciones_procesales_service as dps

                    dps.procesar_pendientes(cur, radicado)
                    timeline = dps.timeline_unificada(cur, radicado)
                    reloj = dps.reloj_abierto(timeline)
                    if timeline.get("eventos"):
                        actuaciones = timeline["eventos"]
                except Exception as exc:
                    print(f"[EXPEDIENTE] timeline/desviaciones {radicado}: {exc!r}", flush=True)
                import sync_procesos_service

                alertas_expediente = []
                if sync_procesos_service._table_exists(cur, "alertas_seguimiento"):
                    ap_drive = (
                        sync_procesos_service._table_exists(cur, "actuaciones_proceso")
                        and "drive_url"
                        in sync_procesos_service._cols(cur, "actuaciones_proceso")
                    )
                    if ap_drive:
                        cur.execute(
                            """
                            SELECT
                                a.id, a.titulo, a.detalle, a.leida, a.atendida,
                                a.created_at, ap.drive_url, ap.drive_file_id
                            FROM alertas_seguimiento a
                            LEFT JOIN actuaciones_proceso ap
                              ON ap.id = a.actuacion_proceso_id
                            WHERE a.radicado_interno = %s
                            ORDER BY a.created_at DESC
                            LIMIT 20
                            """,
                            (radicado,),
                        )
                    else:
                        cur.execute(
                            """
                            SELECT id, titulo, detalle, leida, atendida, created_at
                            FROM alertas_seguimiento
                            WHERE radicado_interno = %s
                            ORDER BY created_at DESC
                            LIMIT 20
                            """,
                            (radicado,),
                        )
                    alertas_expediente = rows_as_dicts(cur)
                tareas_proceso = []
                usuarios_tareas = []
                try:
                    import tareas_service as _tareas_svc

                    todas_tareas = _tareas_svc.listar_tareas_proceso(
                        cur, radicado, incluir_cerradas=True
                    )
                    tareas_proceso = _tareas_svc.filtrar_tareas_abiertas(todas_tareas)
                    usuarios_tareas = _tareas_svc.listar_usuarios_asignables(cur)
                    eventos_tl = timeline.get("eventos") or actuaciones
                    _tareas_svc.adjuntar_tareas_completadas_a_timeline(
                        eventos_tl, todas_tareas
                    )
                except Exception as exc:
                    print(f"[EXPEDIENTE] tareas {radicado}: {exc!r}", flush=True)
                contactos_opts = expedientes_service._contact_options(cur)
                abogados_opts = expedientes_service._get_abogados(cur)
                obligaciones = obligaciones_service.obtener_obligaciones_proceso(cur, radicado)
                obligacion_principal = obligaciones[0] if obligaciones else None
                ids = [x.get("identificacion") for x in demandantes + demandados]
                acuerdos = expedientes_service._get_crm_agreements(
                    cur,
                    proceso.get("inmueble_id"),
                    ids,
                    obligacion_principal.get("id") if obligacion_principal else None,
                )
                audit = expedientes_service._audit(cur, radicado)
                conjuntos = catalogos_service.listar_conjuntos(cur, activos=True)
                from certificados_deuda_repository import partir_bloque_apto

                torre_actual = str(
                    (proceso.get("inmueble") or {}).get("torre_apto") or ""
                ).strip()
                inmueble_bloque, inmueble_apartamento = partir_bloque_apto(torre_actual)
                reloj_tipo = None
                tipo_cod = proceso.get("tipo_tramite_codigo")
                calidad_cod = proceso.get("calidad")
                if tipo_cod and calidad_cod:
                    import fase2_catalogo as _cat

                    for codigo_plazo in ("EXCEPCIONES", "CONTESTACION", "REQUERIMIENTO", "IMPUGNACION", "TRASLADO"):
                        plazo_tipo = _cat.plazo(tipo_cod, codigo_plazo)
                        if plazo_tipo:
                            reloj_tipo = _cat.duenio_plazo(plazo_tipo["lado"], calidad_cod)
                            reloj_tipo["texto"] = plazo_tipo["nombre"]
                            break
                    aviso_121 = _cat.marco_alerta("ART_121", calidad_cod)
                    if reloj_tipo is not None:
                        reloj_tipo["aviso_121"] = aviso_121["texto"]
                import fase2_catalogo as _tramite

                proceso["tipo_tramite_nombre"] = _tramite.nombre_tipo(
                    proceso.get("tipo_tramite_codigo")
                )
                proceso["calidad_etiqueta"] = _tramite.ETIQUETA_CALIDAD.get(
                    proceso.get("calidad") or "", ""
                )
                tipo_tramite_seleccionado = _tramite.sugerir_tipo_inicial(
                    proceso, obligacion_principal
                )
                calidad_seleccionada = _tramite.sugerir_calidad_inicial(
                    proceso, tipo_tramite_seleccionado
                )
                return render_template(
                    "detalle_expediente_v4.html",
                    {
                        "request": request,
                        "proceso": proceso,
                        "reloj_tipo": reloj_tipo,
                        "demandantes": demandantes,
                        "demandados": demandados,
                        "obligaciones": obligaciones,
                        "obligacion_principal": obligacion_principal,
                        "contactos": contactos_opts,
                        "abogados": abogados_opts,
                        "actuaciones": actuaciones,
                        "timeline": timeline.get("eventos") or actuaciones,
                        "tramos_reloj": timeline.get("tramos") or [],
                        "reloj": reloj,
                        "totales_reloj": (timeline.get("totales") or {"despacho": 0, "firma": 0}),
                        "etapas_actuacion": expedientes_service.CANONICAL_STAGES,
                        "alertas_expediente": alertas_expediente,
                        "tareas_proceso": tareas_proceso,
                        "usuarios_tareas": usuarios_tareas,
                        "acuerdos_crm": acuerdos,
                        "audit_ediciones": audit,
                        "conjuntos": conjuntos,
                        "inmueble_bloque": inmueble_bloque,
                        "inmueble_apartamento": inmueble_apartamento,
                        "tipo_tramite_seleccionado": tipo_tramite_seleccionado,
                        "calidad_seleccionada": calidad_seleccionada,
                        "excluir_crm_disponible": "excluir_crm" in proceso,
                        **_tramite.contexto_tramite(),
                        "demandante_ids": {str(x.get("identificacion")) for x in demandantes if x.get("identificacion")},
                        "demandado_ids": {str(x.get("identificacion")) for x in demandados if x.get("identificacion")},
                    },
                )
    finally:
        conn.release()


@app.post("/expediente/guardar-estructurado", include_in_schema=False)
async def guardar_expediente_estructurado(request: Request):
    form = await request.form()
    radicado = str(form.get("radicado_interno") or "").strip()
    if not radicado:
        return _redirect("/expedientes", error="Expediente+sin+radicado+interno")

    demandante_ids = list(dict.fromkeys(str(x).strip() for x in form.getlist("demandante_id") if str(x).strip()))
    demandado_ids = list(dict.fromkeys(str(x).strip() for x in form.getlist("demandado_id") if str(x).strip()))
    medidas = list(dict.fromkeys(str(x).strip() for x in form.getlist("medida") if str(x).strip()))

    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                proceso = expedientes_service._get_process(cur, radicado)
                if not proceso:
                    raise HTTPException(status_code=404, detail="Expediente no encontrado")
                cols = expedientes_service._cols(cur, "procesos")
                if not expedientes_service._table_exists(cur, "contactos"):
                    raise ValueError("No existe la tabla de contactos")
                if not demandante_ids:
                    raise ValueError("Debe existir al menos un demandante")
                if not demandado_ids:
                    raise ValueError("Debe existir al menos un demandado")

                all_ids = list(dict.fromkeys(demandante_ids + demandado_ids))
                placeholders = ",".join(["%s"] * len(all_ids))
                cur.execute(
                    f"SELECT id, identificacion, nombre FROM contactos WHERE identificacion IN ({placeholders})",
                    all_ids,
                )
                contact_rows = [dict(r) for r in cur.fetchall()]
                contacts = {str(r["identificacion"]): r["nombre"] for r in contact_rows}
                contact_records = {str(r["identificacion"]): r for r in contact_rows}
                missing = [x for x in all_ids if x not in contacts]
                if missing:
                    raise ValueError("Hay una parte seleccionada que no existe en Contactos")
                if set(demandante_ids) & set(demandado_ids):
                    raise ValueError(
                        "Una misma persona no puede ser demandante y demandado en el mismo proceso"
                    )

                before = {
                    "proceso": jsonable_encoder(proceso),
                    "demandantes": [dict(x) for x in expedientes_service._get_demandantes(cur, proceso)],
                    "demandados": [dict(x) for x in expedientes_service._get_demandados(cur, radicado)],
                }

                tipo_cartera_form = str(
                    form.get("tipo_cartera") or proceso.get("tipo_cartera") or "JURIDICO"
                ).strip().upper()
                if tipo_cartera_form not in {"JURIDICO", "PREJURIDICO"}:
                    raise ValueError("Tipo de cartera no válido")

                obligaciones_actuales = obligaciones_service.obtener_obligaciones_proceso(
                    cur,
                    radicado,
                )
                obl_cod = ""
                if obligaciones_actuales:
                    obl_cod = str(
                        obligaciones_actuales[0].get("tipo_obligacion_codigo") or ""
                    )
                import fase2_catalogo as _tramite

                clasif = None
                envia_tramite = (
                    "tipo_tramite_codigo" in form
                    or str(form.get("tipo_tramite_codigo") or "").strip()
                    or str(form.get("calidad") or "").strip()
                )
                if envia_tramite:
                    clasif = _tramite.preparar_clasificacion(
                        tipo_tramite_codigo=str(form.get("tipo_tramite_codigo") or ""),
                        calidad=str(form.get("calidad") or ""),
                        naturaleza=str(
                            form.get("naturaleza") or proceso.get("naturaleza") or ""
                        ),
                        tipo_obligacion_codigo=obl_cod,
                        exigir_tramite=True,
                    )
                    naturaleza = clasif["naturaleza"]
                else:
                    naturaleza = str(form.get("naturaleza") or "").strip().upper()
                if naturaleza not in {"EJECUTIVO", "VERBAL"}:
                    raise ValueError("La naturaleza debe ser EJECUTIVO o VERBAL")
                if naturaleza == "VERBAL" and tipo_cartera_form == "PREJURIDICO":
                    raise ValueError("Un proceso VERBAL no puede quedar PREJURÍDICO")

                if naturaleza == "EJECUTIVO" and not obligaciones_actuales:
                    raise ValueError(
                        "Un proceso ejecutivo debe tener al menos una obligación financiera vinculada"
                    )
                if naturaleza == "VERBAL" and obligaciones_actuales:
                    raise ValueError(
                        "No se puede convertir a VERBAL un proceso que ya tiene obligaciones financieras vinculadas"
                    )

                principal_demandante_id = demandante_ids[0]
                if obligaciones_actuales:
                    principal_obligacion = obligaciones_actuales[0]
                    if principal_obligacion.get("tipo_obligacion_codigo") == "CUOTAS_ADMINISTRACION":
                        acreedor_id = principal_obligacion.get("acreedor_contacto_id")
                        cur.execute(
                            "SELECT identificacion FROM contactos WHERE id=%s LIMIT 1",
                            (acreedor_id,),
                        )
                        acreedor_row = cur.fetchone()
                        acreedor_ident = (
                            acreedor_row["identificacion"]
                            if isinstance(acreedor_row, dict) and acreedor_row
                            else acreedor_row[0] if acreedor_row else None
                        )
                        if not acreedor_ident or acreedor_ident not in demandante_ids:
                            raise ValueError(
                                "La persona jurídica acreedora del conjunto debe permanecer como demandante"
                            )
                        principal_demandante_id = str(acreedor_ident)

                tipo_proceso_editado = catalogos_service.obtener_tipo_proceso(
                    cur,
                    naturaleza,
                )
                if not tipo_proceso_editado:
                    raise ValueError("El procedimiento seleccionado no está configurado")

                rama_form = str(form.get("radicado_rama") or "").strip().upper()
                if rama_form in {"EN REPARTO", "PREJURIDICO", "PRE-JURIDICO"}:
                    rama_form = ""

                if tipo_cartera_form == "PREJURIDICO":
                    rama = None
                    estado_rama = "NO_APLICA"
                    juzgado = None
                else:
                    rama = rama_form or None
                    estado_rama = "ASIGNADO" if rama else "PENDIENTE_REPARTO"
                    juzgado = str(form.get("juzgado") or "").strip() or None
                    if rama and not juzgado:
                        raise ValueError(
                            "Cuando existe radicado Rama debe existir juzgado de conocimiento"
                        )

                if "radicado_rama" in cols and rama:
                    cur.execute(
                        "SELECT 1 FROM procesos WHERE radicado_rama=%s AND radicado_interno<>%s LIMIT 1",
                        (rama, radicado),
                    )
                    if cur.fetchone():
                        raise ValueError("El radicado Rama ya pertenece a otro expediente")

                if "pretensiones" in form:
                    pretensiones = expedientes_service._parse_money(form.get("pretensiones"))
                else:
                    pretensiones = proceso.get("pretensiones")

                editable = {
                    "radicado_rama": rama,
                    "estado_rama": estado_rama,
                    "tipo_cartera": tipo_cartera_form,
                    "tipo_proceso_id": tipo_proceso_editado["id"],
                    "naturaleza": naturaleza,
                    "juzgado": juzgado,
                    "pretensiones": pretensiones,
                }
                if "estado_rama" in cols:
                    editable["estado_rama"] = estado_rama
                if "etapa_actual" in cols and tipo_cartera_form == "PREJURIDICO":
                    editable["etapa_actual"] = None
                if "medidas_cautelares" in cols:
                    editable["medidas_cautelares"] = "\n".join(medidas)
                if "abogado_id" in cols:
                    abogado = str(form.get("abogado_id") or "").strip()
                    editable["abogado_id"] = int(abogado) if abogado.isdigit() else None
                if clasif:
                    for campo in (
                        "tipo_tramite_codigo",
                        "tipo_tramite_motivo",
                        "calidad",
                        "calidad_motivo",
                    ):
                        if campo in cols and clasif.get(campo):
                            editable[campo] = clasif[campo]
                usable = [k for k in editable if k in cols and k != "radicado_interno"]
                if usable:
                    cur.execute(
                        f"UPDATE procesos SET {', '.join(f'{k}=%s' for k in usable)} WHERE radicado_interno=%s",
                        [editable[k] for k in usable] + [radicado],
                    )

                # Fuente canónica de partes: reconstruir proceso_partes según la edición.
                if expedientes_service._table_exists(cur, "proceso_partes"):
                    cur.execute(
                        "DELETE FROM proceso_partes WHERE radicado_interno=%s",
                        (radicado,),
                    )
                    for idx, ident in enumerate(demandante_ids):
                        cur.execute(
                            """
                            SELECT id FROM contactos
                            WHERE identificacion=%s
                            LIMIT 1
                            """,
                            (ident,),
                        )
                        contacto = cur.fetchone()
                        if contacto:
                            cur.execute(
                                """
                                INSERT INTO proceso_partes
                                    (radicado_interno,contacto_id,rol,es_principal,fecha_vinculacion)
                                VALUES (%s,%s,'DEMANDANTE',%s,CURRENT_TIMESTAMP)
                                """,
                                (radicado, contacto["id"], ident == principal_demandante_id),
                            )

                    for idx, ident in enumerate(demandado_ids):
                        cur.execute(
                            """
                            SELECT id FROM contactos
                            WHERE identificacion=%s
                            LIMIT 1
                            """,
                            (ident,),
                        )
                        contacto = cur.fetchone()
                        if contacto:
                            cur.execute(
                                """
                                INSERT INTO proceso_partes
                                    (radicado_interno,contacto_id,rol,es_principal,fecha_vinculacion)
                                VALUES (%s,%s,'DEMANDADO',%s,CURRENT_TIMESTAMP)
                                """,
                                (radicado, contacto["id"], idx == 0),
                            )

                if obligaciones_actuales:
                    obligaciones_service.sincronizar_deudores_obligacion(
                        cur,
                        obligacion_id=int(obligaciones_actuales[0]["id"]),
                        contactos_deudores=[contact_records[x] for x in demandado_ids],
                    )

                # Corrección de inmueble dentro del mismo editor (sin botón aparte).
                from certificados_deuda_repository import componer_torre_apto_form

                torre_apto_form = componer_torre_apto_form(
                    bloque=str(form.get("bloque") or "").strip(),
                    apartamento=str(form.get("apartamento") or "").strip(),
                    texto_legacy=str(form.get("torre_apto") or "").strip(),
                )
                conjunto_id_form = str(form.get("conjunto_id") or "").strip()
                if proceso.get("inmueble_id") or torre_apto_form:
                    expedientes_service.corregir_inmueble_proceso(
                        cur,
                        radicado_interno=radicado,
                        proceso=proceso,
                        torre_apto=torre_apto_form or str(
                            (proceso.get("inmueble") or {}).get("torre_apto") or ""
                        ).strip(),
                        conjunto_id_raw=conjunto_id_form,
                        contactos_demandados=[contact_records[x] for x in demandado_ids],
                        obligaciones=obligaciones_actuales,
                    )

                expedientes_service._ensure_audit_table(cur)
                after_process = expedientes_service._get_process(cur, radicado)
                after = {
                    "proceso": jsonable_encoder(after_process),
                    "demandantes": [dict(x) for x in expedientes_service._get_demandantes(cur, after_process)],
                    "demandados": [dict(x) for x in expedientes_service._get_demandados(cur, radicado)],
                }
                usuario = str(getattr(request.state, "user_id", None) or "ERP")
                cur.execute(
                    "INSERT INTO expediente_ediciones (radicado_interno,usuario,accion,antes,despues) VALUES (%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (radicado, usuario, "EDICION_RADICACION", json.dumps(before, default=str), json.dumps(after, default=str)),
                )
                expedientes_service._sync_stage(cur, radicado)
        return _redirect(f"/expediente/{radicado}", mensaje="Expediente+actualizado")
    except HTTPException:
        raise
    except ValueError as exc:
        print(f"[EXPEDIENTE][EDICION] Validacion {radicado}: {exc!r}", flush=True)
        return _redirect(f"/expediente/{radicado}", error=str(exc))
    except Exception as exc:
        print(f"[EXPEDIENTE][EDICION] Error {radicado}: {exc!r}", flush=True)
        return _redirect(f"/expediente/{radicado}", error="No+fue+posible+actualizar+el+expediente")
    finally:
        conn.release()


class HistorialInactivacionNoDisponible(RuntimeError):
    """La tabla de historial no existe: la migración 20261021 no se aplicó."""


def _exigir_tabla_proceso_inactivaciones(cur) -> None:
    cur.execute("SELECT to_regclass('proceso_inactivaciones') IS NOT NULL AS existe")
    row = cur.fetchone()
    existe = first_value(row, "existe")
    if not existe:
        raise HistorialInactivacionNoDisponible(
            "tabla proceso_inactivaciones inexistente (migración 20261021_proceso_inactivaciones pendiente)"
        )


def _log_error_estado(radicado: str, accion: str, etapa: str, exc: BaseException) -> None:
    """Log diagnóstico sin datos sensibles: tipo, SQLSTATE, constraint y paso (no params ni motivo)."""
    diag = getattr(exc, "diag", None)
    print(
        "[EXPEDIENTE][ESTADO] fallo "
        f"radicado={radicado} accion={accion} etapa={etapa} "
        f"tipo={type(exc).__name__} sqlstate={getattr(exc, 'pgcode', None)} "
        f"tabla={getattr(diag, 'table_name', None)} constraint={getattr(diag, 'constraint_name', None)} "
        f"columna={getattr(diag, 'column_name', None)} detalle={str(exc).splitlines()[0][:200] if not hasattr(exc, 'pgcode') or exc.pgcode is None else ''}",
        flush=True,
    )


@app.post("/expediente/estado", include_in_schema=False)
def cambiar_estado_expediente(
    request: Request,
    radicado_interno: str = Form(...),
    accion: str = Form(...),
    motivo: str = Form(""),
):
    radicado = str(radicado_interno or "").strip()
    accion = str(accion or "").strip().upper()
    motivo = str(motivo or "").strip()

    if accion not in {"INACTIVAR", "ACTIVAR"}:
        return _redirect(f"/expediente/{radicado}", error="Accion+de+estado+no+valida")
    if accion == "INACTIVAR" and len(motivo) < 5:
        return _redirect(f"/expediente/{radicado}", error="Debe+indicar+un+motivo+de+inactivacion")

    conn = db.get_connection()
    etapa = "inicio"
    try:
        # Una sola transacción: el UPDATE de estado y el registro en el
        # historial se confirman juntos o se revierten juntos.
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                etapa = "verificar_historial"
                _exigir_tabla_proceso_inactivaciones(cur)
                etapa = "leer_expediente"
                cur.execute("SELECT estado FROM procesos WHERE radicado_interno=%s FOR UPDATE", (radicado,))
                actual = cur.fetchone()
                if not actual:
                    raise HTTPException(status_code=404, detail="Expediente no encontrado")
                estado_actual = first_value(actual, "estado") or "ACTIVO"
                nuevo_estado = "INACTIVO" if accion == "INACTIVAR" else "Activo"

                if accion == "INACTIVAR" and str(estado_actual).upper() == "INACTIVO":
                    return _redirect(f"/expediente/{radicado}", mensaje="El+expediente+ya+estaba+inactivo")
                if accion == "ACTIVAR" and str(estado_actual).upper() != "INACTIVO":
                    return _redirect(f"/expediente/{radicado}", mensaje="El+expediente+ya+estaba+activo")

                etapa = "actualizar_estado"
                cur.execute(
                    "UPDATE procesos SET estado=%s WHERE radicado_interno=%s",
                    (nuevo_estado, radicado),
                )
                usuario = str(getattr(request.state, "user_id", None) or "ERP")
                etapa = "registrar_historial"
                cur.execute(
                    """
                    INSERT INTO proceso_inactivaciones
                        (radicado_interno, accion, motivo, usuario)
                    VALUES (%s,%s,%s,%s)
                    """,
                    (radicado, accion, motivo or None, usuario),
                )
        msg = (
            "Expediente+inactivado.+Ya+no+pesa+en+estadisticas+ni+cartera+activa."
            if accion == "INACTIVAR"
            else "Expediente+activado.+Vuelve+a+contar+en+estadisticas."
        )
        return _redirect(f"/expediente/{radicado}", mensaje=msg)
    except HTTPException:
        raise
    except HistorialInactivacionNoDisponible as exc:
        _log_error_estado(radicado, accion, etapa, exc)
        return _redirect(
            f"/expediente/{radicado}",
            error="No se cambió el estado: el historial de inactivaciones no está disponible (falta aplicar una migración). Avise al administrador.",
        )
    except Exception as exc:
        _log_error_estado(radicado, accion, etapa, exc)
        if etapa == "registrar_historial":
            texto = "No se cambió el estado del expediente: no fue posible registrar el historial. Intente de nuevo o avise al administrador."
        else:
            texto = f"No se cambió el estado del expediente: error interno en el paso '{etapa}'. Avise al administrador."
        return _redirect(f"/expediente/{radicado}", error=texto)
    finally:
        conn.release()


@app.post("/expediente/excluir-crm", include_in_schema=False)
def cambiar_excluir_crm(
    request: Request,
    radicado_interno: str = Form(...),
    excluir_crm: str | None = Form(None),
):
    radicado = str(radicado_interno or "").strip()
    if getattr(request.state, "perfil_codigo", None) != permisos.PERFIL_ADMIN:
        return _redirect(
            f"/expediente/{radicado}" if radicado else "/expedientes",
            error="Solo el administrador puede excluir un proceso del CRM",
        )
    if not radicado:
        return _redirect("/expedientes", error="Radicado interno requerido")

    marcado = str(excluir_crm or "").strip().lower() in {"1", "true", "on", "si"}
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if "excluir_crm" not in expedientes_service._cols(cur, "procesos"):
                    return _redirect(
                        f"/expediente/{radicado}",
                        error="Falta aplicar la migración de exclusión del CRM",
                    )
                cur.execute(
                    "SELECT radicado_interno FROM procesos WHERE radicado_interno=%s",
                    (radicado,),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="Expediente no encontrado")
                cur.execute(
                    "UPDATE procesos SET excluir_crm=%s WHERE radicado_interno=%s",
                    (marcado, radicado),
                )
        mensaje = (
            "Proceso excluido del CRM"
            if marcado
            else "Proceso visible de nuevo en el CRM"
        )
        return _redirect(f"/expediente/{radicado}", mensaje=mensaje)
    except HTTPException:
        raise
    except Exception:
        return _redirect(
            f"/expediente/{radicado}",
            error="No fue posible actualizar la exclusión del CRM",
        )
    finally:
        conn.release()


@app.post("/actuacion/nueva")
async def nueva_actuacion(request: Request):
    form = await request.form()
    radicado = str(form.get("radicado_interno") or "").strip()
    if not radicado:
        return _redirect("/expedientes", error="Radicado+interno+requerido")
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                nueva_id = expedientes_service.registrar_actuacion(
                    cur,
                    radicado,
                    fecha=form.get("fecha") or date.today(),
                    etapa=form.get("etapa"),
                    descripcion=form.get("descripcion") or form.get("sub_etapa"),
                    usuario="ERP",
                    tipificacion=form.get("sub_etapa"),
                )
                if nueva_id is None:
                    raise ValueError("No se registran actuaciones en procesos prejurídicos")
        return _redirect(f"/expediente/{radicado}", mensaje="Actuación+registrada+y+etapa+actualizada")
    except ValueError as exc:
        print(f"[ACTUACION] Validación registrando {radicado}: {exc!r}", flush=True)
        return _redirect(f"/expediente/{radicado}", error=str(exc))
    except Exception as exc:
        print(f"[ACTUACION] Error registrando {radicado}: {exc!r}", flush=True)
        return _redirect(f"/expediente/{radicado}", error="No+fue+posible+registrar+la+actuación")
    finally:
        conn.release()


@app.post("/actuacion/eliminar")
def eliminar_actuacion(actuacion_id: int, radicado_interno: str):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                if not expedientes_service.eliminar_actuacion(cur, radicado_interno, actuacion_id):
                    raise ValueError("Actuación no encontrada")
        return _redirect(f"/expediente/{radicado_interno}", mensaje="Actuación+eliminada+y+etapa+recalculada")
    except Exception as exc:
        print(f"[ACTUACION] Error eliminando {actuacion_id}: {exc!r}", flush=True)
        return _redirect(f"/expediente/{radicado_interno}", error="No+fue+posible+eliminar+la+actuación")
    finally:
        conn.release()


@app.post("/actuacion/editar")
async def editar_actuacion(request: Request):
    form = await request.form()
    radicado = str(form.get("radicado_interno") or "").strip()
    try:
        actuacion_id = int(form.get("actuacion_id") or 0)
    except (TypeError, ValueError):
        actuacion_id = 0
    if not radicado:
        return _redirect("/expedientes", error="Radicado+interno+requerido")
    if not actuacion_id:
        return _redirect(f"/expediente/{radicado}", error="Actuación+no+válida")
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                if not expedientes_service.actualizar_actuacion(
                    cur,
                    radicado,
                    actuacion_id,
                    fecha=form.get("fecha") or date.today(),
                    etapa=form.get("etapa"),
                    descripcion=form.get("descripcion") or form.get("sub_etapa"),
                    tipificacion=form.get("sub_etapa"),
                ):
                    raise ValueError("Actuación no encontrada")
        return _redirect(f"/expediente/{radicado}", mensaje="Actuación+actualizada")
    except ValueError as exc:
        print(f"[ACTUACION] Validación editando {radicado}: {exc!r}", flush=True)
        return _redirect(f"/expediente/{radicado}", error=str(exc))
    except Exception as exc:
        print(f"[ACTUACION] Error editando {radicado}: {exc!r}", flush=True)
        return _redirect(f"/expediente/{radicado}", error="No+fue+posible+editar+la+actuación")
    finally:
        conn.release()


# ==============================================================================
# CRM (GESTIÓN EXTRAJUDICIAL Y ANULACIÓN AUDITABLE)
# ==============================================================================
def _ensure_crm_and_vencimientos_schema():
    """Compatibilidad histórica: verifica estructura CRM/agenda en solo lectura."""
    conn = db.get_connection()
    try:
        with conn.cursor() as cur:
            required = {
                "gestiones_crm": {
                    "radicado_interno", "inmueble_id", "obligacion_id",
                    "identificacion_deudor", "resumen", "fecha", "usuario",
                    "anulado", "estado",
                    "canal", "resultado_contacto", "resultado_gestion", "promesa_valor",
                },
                "vencimientos": {
                    "radicado_interno", "titulo", "fecha_vencimiento",
                    "estado", "tipo", "valor", "inmueble_id",
                    "anulado", "categoria", "abogado_id", "obligacion_id",
                },
                "acuerdos_pago": {
                    "id", "inmueble_id", "obligacion_id",
                    "identificacion_deudor", "valor_acordado",
                    "fecha_compromiso", "estado",
                },
            }
            for table, expected in required.items():
                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema=current_schema() AND table_name=%s
                    """,
                    (table,),
                )
                actual = names_set(cur.fetchall(), "column_name", lower=False)
                if not actual:
                    raise RuntimeError(f"Falta tabla requerida: {table}")
                missing = sorted(expected - actual)
                if missing:
                    raise RuntimeError(
                        f"Faltan columnas en {table}: {', '.join(missing)}"
                    )
    finally:
        conn.release()


def _resolver_contexto_crm(
    cur,
    *,
    conjunto_id: int | None = None,
    radicado_interno: str | None = None,
    inmueble_id: int | None = None,
    buscar_inmueble: int | None = None,
) -> tuple[int | None, str | None, int | None]:
    """Completa conjunto/radicado/inmueble para deep-links (p.ej. desde expediente).

    Solo rellena campos faltantes; no pisa filtros ya elegidos por el usuario.
    `buscar_inmueble` es alias legacy de `inmueble_id`.
    """
    rid = str(radicado_interno).strip() if radicado_interno else None
    if rid == "":
        rid = None

    cid = None
    if conjunto_id is not None:
        try:
            cid = int(conjunto_id)
        except (TypeError, ValueError):
            cid = None

    iid = inmueble_id if inmueble_id is not None else buscar_inmueble
    if iid is not None:
        try:
            iid = int(iid)
        except (TypeError, ValueError):
            iid = None

    if rid and (cid is None or iid is None) and expedientes_service._table_exists(cur, "procesos"):
        cur.execute(
            """
            SELECT p.inmueble_id, i.conjunto_id
            FROM procesos p
            LEFT JOIN inmuebles_ph i ON i.id = p.inmueble_id
            WHERE p.radicado_interno=%s
            LIMIT 1
            """,
            (rid,),
        )
        row = cur.fetchone()
        if row:
            if iid is None and row.get("inmueble_id") is not None:
                try:
                    iid = int(row["inmueble_id"])
                except (TypeError, ValueError):
                    pass
            if cid is None and row.get("conjunto_id") is not None:
                try:
                    cid = int(row["conjunto_id"])
                except (TypeError, ValueError):
                    pass

    if iid is not None and cid is None and expedientes_service._table_exists(cur, "inmuebles_ph"):
        cur.execute(
            "SELECT conjunto_id FROM inmuebles_ph WHERE id=%s LIMIT 1",
            (iid,),
        )
        row = cur.fetchone()
        if row and row.get("conjunto_id") is not None:
            try:
                cid = int(row["conjunto_id"])
            except (TypeError, ValueError):
                pass

    if iid is not None and rid is None and expedientes_service._table_exists(cur, "procesos"):
        cur.execute(
            """
            SELECT radicado_interno
            FROM procesos
            WHERE inmueble_id=%s
              AND UPPER(COALESCE(estado,'ACTIVO')) <> 'INACTIVO'
            ORDER BY radicado_interno DESC
            LIMIT 1
            """,
            (iid,),
        )
        row = cur.fetchone()
        if row and row.get("radicado_interno"):
            rid = str(row["radicado_interno"]).strip() or None

    return cid, rid, iid


@app.get("/crm")
def crm(
    request: Request,
    conjunto_id: str | None = None,
    buscar_acreedor: str | None = None,
    acreedor_id: str | None = None,
    radicado_interno: str | None = None,
    inmueble_id: int | None = None,
    buscar_inmueble: int | None = None,
    q: str | None = None,
    etapa: str | None = None,
    estado: str | None = None,
    vista: str | None = None,
    pagina: int = 1,
    probabilidad: str | None = None,
):
    """CRM PH: listado de cuentas y ficha de cobro.

    El buscador encuentra por cédula, nombre, unidad, conjunto o radicado
    sin exigir elegir primero el conjunto. Deep-links con `radicado_interno`
    o `inmueble_id` abren la ficha de la cuenta.
    """
    conn = db.get_connection()
    try:
        conjuntos = []
        conjunto_id_n = None
        if conjunto_id not in (None, ""):
            try:
                conjunto_id_n = int(conjunto_id)
            except (TypeError, ValueError):
                conjunto_id_n = None

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            conjuntos = crm_service.listar_conjuntos(cur)
            conjunto_id_n, radicado_interno, _ = _resolver_contexto_crm(
                cur,
                conjunto_id=conjunto_id_n,
                radicado_interno=radicado_interno,
                inmueble_id=inmueble_id,
                buscar_inmueble=buscar_inmueble,
            )
            if radicado_interno:
                cuenta = crm_service.cargar_cuenta(cur, radicado_interno)
                if cuenta:
                    perfil_ficha = str(getattr(request.state, "perfil_codigo", "") or "")
                    if perfil_ficha == permisos.PERFIL_AUXILIAR:
                        try:
                            uid = int(getattr(request.state, "user_id", "") or 0)
                        except (TypeError, ValueError):
                            uid = 0
                        if int(cuenta.get("auxiliar_id") or 0) != uid:
                            return _redirect("/crm", error="Esta cuenta no está asignada a usted")
                    return render_template(
                        "crm_cuenta.html",
                        {
                            "request": request,
                            "cuenta": cuenta,
                            "tipos_contacto": crm_service.TIPOS_CONTACTO,
                            "canales_gestion": __import__("crm_tipificacion").CANALES,
                            "resultados_contacto": __import__("crm_tipificacion").RESULTADOS_CONTACTO,
                            "resultados_gestion": __import__("crm_tipificacion").RESULTADOS_GESTION,
                            "auxiliares": crm_service.listar_auxiliares(cur),
                            "puede_asignar": crm_service.puede_asignar_cartera(
                                getattr(request.state, "perfil_codigo", None)
                            ),
                            "mes_inicio_default": crm_service.mes_inicial_acuerdo(),
                        },
                    )

            perfil = str(getattr(request.state, "perfil_codigo", "") or "")
            vista_n = str(vista or "").strip()
            if perfil == permisos.PERFIL_AUXILIAR:
                vista_n = "mias"
            elif not vista_n:
                vista_n = "todas"
            auxiliar_sesion = None
            try:
                auxiliar_sesion = int(getattr(request.state, "user_id", "") or 0) or None
            except (TypeError, ValueError):
                auxiliar_sesion = None
            listado = crm_service.listar_cuentas(
                cur,
                q=str(q or "").strip(),
                conjunto_id=conjunto_id_n,
                etapa=str(etapa or "").strip().upper(),
                estado=str(estado or "hoy").strip() or "hoy",
                vista=vista_n,
                auxiliar_id=auxiliar_sesion,
                pagina=pagina,
                probabilidad=str(probabilidad or "").strip(),
            )
            auditoria = []
            if crm_service.puede_asignar_cartera(perfil) and crm_service._table_exists(cur, "crm_asignacion_auditoria"):
                cur.execute(
                    """
                    SELECT radicado_interno, encargado_nombre, asignado_por, asignado_en
                    FROM crm_asignacion_auditoria
                    ORDER BY asignado_en DESC
                    LIMIT 30
                    """
                )
                auditoria = [dict(r) for r in cur.fetchall()]
            return render_template(
                "crm.html",
                {
                    "request": request,
                    "conjuntos": conjuntos,
                    "conjunto_id": conjunto_id_n,
                    "q": str(q or "").strip(),
                    "etapa": str(etapa or "").strip().upper(),
                    "estado": str(estado or "hoy").strip() or "hoy",
                    "vista": vista_n,
                    "estados_cuenta": crm_service.ESTADOS_CUENTA,
                    "cuentas": listado["cuentas"],
                    "otras": listado["otras"],
                    "conteos": listado["conteos"],
                    "hoy": listado["hoy"],
                    "pagina": listado["pagina"],
                    "paginas": listado["paginas"],
                    "total_vista": listado["total_vista"],
                    "auxiliares": crm_service.listar_auxiliares(cur),
                    "puede_asignar": crm_service.puede_asignar_cartera(perfil),
                    "es_admin": perfil == permisos.PERFIL_ADMIN,
                    "auditoria_asignacion": auditoria,
                    "probabilidad": listado.get("probabilidad", ""),
                    "niveles_probabilidad": listado.get("niveles_probabilidad", {}),
                },
            )
    finally:
        conn.release()


def _crm_identificacion_vinculada(
    cur,
    *,
    ident: str,
    obligacion_id: int | None,
    radicado: str | None,
    inmueble_id: int | None,
) -> bool:
    """True si la cédula/NIT es deudor, demandado del expediente o titular del inmueble.

    La UI de CRM puede ofrecer titulares desde `inmueble_propietarios` o, como
    respaldo, demandados de `proceso_partes`; no basta validar solo
    `obligacion_partes(rol=DEUDOR)`.
    """
    digits = "REGEXP_REPLACE(COALESCE(c.identificacion::text,''),'[^0-9]','','g')"
    needle = "REGEXP_REPLACE(%s,'[^0-9]','','g')"

    if obligacion_id:
        cur.execute(
            f"""
            SELECT 1
            FROM obligacion_partes op
            JOIN contactos c ON c.id=op.contacto_id
            WHERE op.obligacion_id=%s
              AND op.rol='DEUDOR'
              AND {digits} = {needle}
            LIMIT 1
            """,
            (int(obligacion_id), ident),
        )
        if cur.fetchone():
            return True

    if radicado and expedientes_service._table_exists(cur, "proceso_partes"):
        cur.execute(
            f"""
            SELECT 1
            FROM proceso_partes pp
            JOIN contactos c ON c.id=pp.contacto_id
            WHERE pp.radicado_interno=%s
              AND UPPER(pp.rol)='DEMANDADO'
              AND {digits} = {needle}
            LIMIT 1
            """,
            (radicado, ident),
        )
        if cur.fetchone():
            return True

    if inmueble_id and expedientes_service._table_exists(cur, "inmueble_propietarios"):
        cur.execute(
            f"""
            SELECT 1
            FROM inmueble_propietarios ip
            JOIN contactos c ON c.id=ip.contacto_id
            WHERE ip.inmueble_id=%s
              AND {digits} = {needle}
            LIMIT 1
            """,
            (int(inmueble_id), ident),
        )
        if cur.fetchone():
            return True

    return False


def _crm_redirect_params(
    *,
    radicado_interno: str | None = None,
    conjunto_id: int | None = None,
    mensaje: str | None = None,
    error: str | None = None,
) -> dict:
    params: dict = {}
    if mensaje:
        params["mensaje"] = mensaje
    if error:
        params["error"] = error
    if radicado_interno:
        params["radicado_interno"] = str(radicado_interno).strip()
    if conjunto_id is not None:
        try:
            params["conjunto_id"] = int(conjunto_id)
        except (TypeError, ValueError):
            pass
    return params


@app.post("/crm/guardar")
def crm_guardar(
    request: Request,
    radicado_interno: str | None = Form(None),
    conjunto_id: int | None = Form(None),
    inmueble_id: int | None = Form(None),
    obligacion_id: int | None = Form(None),
    tipo_contacto: str = Form(""),
    resumen: str = Form(...),
    promesa_pago_fecha: str | None = Form(None),
    identificacion_deudor: str | None = Form(None),
    canal: str = Form(""),
    resultado_contacto: str = Form(""),
    resultado_gestion: str = Form(""),
    promesa_valor: str | None = Form(None),
):
    import crm_tipificacion

    conn = db.get_connection()
    try:
        tipificacion = crm_tipificacion.normalizar(
            canal=canal,
            resultado_contacto=resultado_contacto,
            resultado_gestion=resultado_gestion,
            promesa_fecha=promesa_pago_fecha or None,
            promesa_valor=promesa_valor,
            hoy=crm_service.hoy_colombia(),
            tipo_contacto=tipo_contacto,
        )
        tipo_contacto = tipificacion["tipo_contacto"]
        with conn:
            # RealDictCursor obligatorio: abajo se lee por nombre de columna.
            # Con cursor por defecto fetchone() es tupla → TypeError al indexar
            # con "obligacion_id"/"inmueble_id" y el guardado siempre fallaba.
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                radicado = str(radicado_interno or "").strip() or None
                ident = str(identificacion_deudor or "").strip() or None

                if not obligacion_id and radicado:
                    cur.execute(
                        """
                        SELECT po.obligacion_id
                        FROM proceso_obligaciones po
                        WHERE po.radicado_interno=%s
                        ORDER BY po.es_principal DESC,po.id
                        LIMIT 1
                        """,
                        (radicado,),
                    )
                    row_ob = cur.fetchone()
                    if row_ob:
                        obligacion_id = int(row_ob["obligacion_id"])

                if obligacion_id:
                    cur.execute(
                        """
                        SELECT o.id,o.inmueble_id
                        FROM obligaciones o
                        WHERE o.id=%s
                        LIMIT 1
                        """,
                        (int(obligacion_id),),
                    )
                    ob = cur.fetchone()
                    if not ob:
                        raise ValueError("La obligación indicada no existe.")
                    if radicado:
                        cur.execute(
                            """
                            SELECT 1
                            FROM proceso_obligaciones
                            WHERE obligacion_id=%s AND radicado_interno=%s
                            LIMIT 1
                            """,
                            (int(obligacion_id), radicado),
                        )
                        if not cur.fetchone():
                            raise ValueError("La obligación no pertenece al expediente indicado.")
                    if inmueble_id is None and ob.get("inmueble_id") is not None:
                        inmueble_id = int(ob["inmueble_id"])

                    if ident and not _crm_identificacion_vinculada(
                        cur,
                        ident=ident,
                        obligacion_id=int(obligacion_id),
                        radicado=radicado,
                        inmueble_id=inmueble_id,
                    ):
                        raise ValueError(
                            "La identificación no corresponde a un deudor, "
                            "demandado o titular de esta cuenta."
                        )

                if radicado:
                    cur.execute(
                        """
                        SELECT calidad, COALESCE(asesora_deudor, FALSE) AS asesora_deudor
                        FROM procesos
                        WHERE radicado_interno=%s
                        LIMIT 1
                        """,
                        (radicado,),
                    )
                    proc_cobro = cur.fetchone()
                    if proc_cobro:
                        from fase2_cobro import mensaje_si_proceso_defensa

                        bloqueo = mensaje_si_proceso_defensa(
                            proc_cobro.get("calidad"),
                            bool(proc_cobro.get("asesora_deudor")),
                        )
                        if bloqueo:
                            raise ValueError(bloqueo)

                if radicado:
                    banderas = crm_service._banderas(cur, radicado)
                    if banderas.get("no_contactar"):
                        raise ValueError("Esta cuenta está marcada como no contactar.")

                usuario = crm_service.nombre_usuario_sesion(request)
                cur.execute(
                    """
                    INSERT INTO gestiones_crm
                        (
                            radicado_interno,
                            inmueble_id,
                            obligacion_id,
                            tipo_contacto,
                            resumen,
                            promesa_pago_fecha,
                            identificacion_deudor,
                            usuario,
                            canal,
                            resultado_contacto,
                            resultado_gestion,
                            promesa_valor
                        )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        radicado,
                        inmueble_id,
                        int(obligacion_id) if obligacion_id else None,
                        tipo_contacto.strip(),
                        resumen.strip(),
                        tipificacion["promesa_pago_fecha"],
                        ident,
                        usuario,
                        tipificacion["canal"],
                        tipificacion["resultado_contacto"],
                        tipificacion["resultado_gestion"],
                        tipificacion["promesa_valor"],
                    ),
                )

        return _redirect(
            "/crm",
            **_crm_redirect_params(
                radicado_interno=radicado_interno,
                conjunto_id=conjunto_id,
                mensaje="Gestión registrada",
            ),
        )
    except Exception as exc:
        print(f"[CRM] Error guardando gestion: {exc!r}", flush=True)
        error_msg = (
            str(exc).strip()
            if isinstance(exc, ValueError) and str(exc).strip()
            else "No fue posible guardar la gestión"
        )
        return _redirect(
            "/crm",
            **_crm_redirect_params(
                radicado_interno=radicado_interno,
                conjunto_id=conjunto_id,
                error=error_msg,
            ),
        )
    finally:
        conn.release()


@app.post("/crm/acuerdo")
def crm_acuerdo(
    request: Request,
    radicado_interno: str = Form(...),
    identificacion_deudor: str = Form(...),
    valor_acordado: float = Form(...),
    numero_cuotas: int = Form(...),
    dia_pago: int = Form(...),
    mes_inicio: str = Form(...),
    observaciones: str = Form(""),
    meses_pago: list[str] = Form([]),
    honorarios: str = Form(""),
    cuenta_pago: str = Form(""),
):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                crm_service.registrar_acuerdo(
                    cur,
                    request,
                    radicado=str(radicado_interno).strip(),
                    identificacion_deudor=identificacion_deudor,
                    valor_acordado=valor_acordado,
                    numero_cuotas=numero_cuotas,
                    dia_pago=dia_pago,
                    mes_inicio=mes_inicio,
                    observaciones=observaciones,
                    meses_pago=meses_pago,
                    honorarios=honorarios,
                    cuenta_pago=cuenta_pago,
                )
        return _redirect(
            "/crm",
            radicado_interno=str(radicado_interno).strip(),
            mensaje="Acuerdo registrado y cuotas generadas",
        )
    except Exception as exc:
        print(f"[CRM] Error guardando acuerdo: {exc!r}", flush=True)
        error_msg = (
            str(exc).strip()
            if isinstance(exc, ValueError) and str(exc).strip()
            else "No fue posible guardar el acuerdo"
        )
        return _redirect(
            "/crm",
            radicado_interno=str(radicado_interno).strip(),
            error=error_msg,
        )
    finally:
        conn.release()


@app.post("/crm/banderas")
def crm_banderas(
    request: Request,
    radicado_interno: str = Form(...),
    no_contactar: str | None = Form(None),
    acuerdo_por_verificar: str | None = Form(None),
    aviso: str | None = Form(None),
):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if aviso is not None:
                    marca_no = str(aviso).strip() == "no_contactar"
                    marca_posible = str(aviso).strip() == "posible_acuerdo"
                else:
                    marca_no = bool(no_contactar)
                    marca_posible = bool(acuerdo_por_verificar)
                crm_service.guardar_banderas(
                    cur,
                    radicado=str(radicado_interno).strip(),
                    no_contactar=marca_no,
                    acuerdo_por_verificar=marca_posible,
                    usuario=crm_service.nombre_usuario_sesion(request),
                )
        return _redirect(
            "/crm",
            radicado_interno=str(radicado_interno).strip(),
            mensaje="Avisos de la cuenta actualizados",
        )
    except Exception as exc:
        print(f"[CRM] Error guardando banderas: {exc!r}", flush=True)
        error_msg = (
            str(exc).strip()
            if isinstance(exc, ValueError) and str(exc).strip()
            else "No fue posible guardar los avisos"
        )
        return _redirect(
            "/crm",
            radicado_interno=str(radicado_interno).strip(),
            error=error_msg,
        )
    finally:
        conn.release()


@app.post("/crm/asignar")
async def crm_asignar(request: Request):
    if not crm_service.puede_asignar_cartera(getattr(request.state, "perfil_codigo", None)):
        return _redirect("/crm", error="Solo el administrador puede asignar cuentas")
    form = await request.form()
    auxiliar_raw = str(form.get("auxiliar_id") or "").strip()
    conjunto_raw = str(form.get("conjunto_id") or "").strip()
    alcance = str(form.get("alcance") or "seleccion").strip()
    radicados = [str(v).strip() for v in form.getlist("radicado_interno") if str(v).strip()]
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if alcance == "conjunto":
                    if not conjunto_raw:
                        raise ValueError("Seleccione un conjunto para asignar en lote.")
                    radicados = crm_service.radicados_de_conjunto(cur, int(conjunto_raw))
                auxiliar_id = int(auxiliar_raw) if auxiliar_raw else None
                n = crm_service.asignar_cuentas(
                    cur,
                    radicados=radicados,
                    auxiliar_id=auxiliar_id,
                    usuario=crm_service.nombre_usuario_sesion(request),
                )
        mensaje = (
            f"{n} cuenta(s) asignada(s)"
            if auxiliar_id
            else f"{n} cuenta(s) quedaron sin encargado"
        )
        params = {"mensaje": mensaje}
        if conjunto_raw:
            params["conjunto_id"] = conjunto_raw
        return _redirect("/crm", **params)
    except Exception as exc:
        print(f"[CRM] Error asignando cartera: {exc!r}", flush=True)
        error_msg = (
            str(exc).strip()
            if isinstance(exc, ValueError) and str(exc).strip()
            else "No fue posible asignar la cartera"
        )
        return _redirect("/crm", error=error_msg)
    finally:
        conn.release()


@app.post("/crm/contacto/guardar")
async def crm_contacto_guardar(request: Request):
    form = await request.form()
    radicado = str(form.get("radicado_interno") or "").strip()
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                contacto_id = int(form.get("contacto_id"))
                tipo = str(form.get("tipo") or "").strip().upper()
                valor = str(form.get("valor") or "").strip()
                accion = str(form.get("accion") or "guardar").strip()
                canal_raw = str(form.get("canal_id") or "").strip()
                original = str(form.get("valor_original") or "").strip()
                if tipo not in {"TELEFONO", "EMAIL"}:
                    raise ValueError("Tipo de contacto no válido")
                if accion != "borrar" and not valor:
                    raise ValueError("Escriba el dato de contacto")
                if tipo == "TELEFONO" and accion != "borrar" and not crm_service.es_celular(valor):
                    raise ValueError("Solo se pueden guardar celulares")
                if accion == "borrar":
                    if canal_raw:
                        cur.execute("DELETE FROM contacto_canales WHERE id=%s AND contacto_id=%s", (int(canal_raw), contacto_id))
                    cur.execute(
                        "DELETE FROM crm_contacto_marcas WHERE contacto_id=%s AND tipo=%s AND valor=%s",
                        (contacto_id, tipo, original or valor),
                    )
                elif accion == "agregar":
                    cur.execute(
                        """
                        INSERT INTO contacto_canales (contacto_id, tipo, valor, es_principal, fuente)
                        VALUES (%s, %s, %s, FALSE, 'CRM')
                        """,
                        (contacto_id, tipo, valor),
                    )
                else:
                    if canal_raw:
                        cur.execute(
                            "UPDATE contacto_canales SET valor=%s WHERE id=%s AND contacto_id=%s",
                            (valor, int(canal_raw), contacto_id),
                        )
                    elif original:
                        cur.execute(
                            """
                            UPDATE contacto_canales
                            SET valor=%s
                            WHERE contacto_id=%s AND tipo=%s AND valor=%s
                            """,
                            (valor, contacto_id, tipo, original),
                        )
                        if cur.rowcount == 0:
                            cur.execute(
                                """
                                INSERT INTO contacto_canales (contacto_id, tipo, valor, es_principal, fuente)
                                VALUES (%s, %s, %s, FALSE, 'CRM')
                                """,
                                (contacto_id, tipo, valor),
                            )
                    if original and original != valor:
                        cur.execute(
                            "DELETE FROM crm_contacto_marcas WHERE contacto_id=%s AND tipo=%s AND valor=%s",
                            (contacto_id, tipo, original),
                        )
                    estado = str(form.get("estado") or "").strip().upper()
                    if estado in {"FUNCIONA", "NO_FUNCIONA"}:
                        cur.execute(
                            """
                            INSERT INTO crm_contacto_marcas (contacto_id, tipo, valor, estado, marcado_por, marcado_en)
                            VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                            ON CONFLICT (contacto_id, tipo, valor) DO UPDATE
                               SET estado=EXCLUDED.estado, marcado_por=EXCLUDED.marcado_por, marcado_en=CURRENT_TIMESTAMP
                            """,
                            (contacto_id, tipo, valor, estado, crm_service.nombre_usuario_sesion(request)),
                        )
                    elif original or valor:
                        cur.execute(
                            "DELETE FROM crm_contacto_marcas WHERE contacto_id=%s AND tipo=%s AND valor=%s",
                            (contacto_id, tipo, valor),
                        )
        return _redirect("/crm", radicado_interno=radicado, mensaje="Contacto actualizado")
    except Exception as exc:
        print(f"[CRM] Error guardando contacto: {exc!r}", flush=True)
        error = str(exc).strip() if isinstance(exc, ValueError) and str(exc).strip() else "No fue posible guardar el contacto"
        return _redirect("/crm", radicado_interno=radicado, error=error)
    finally:
        conn.release()


@app.post("/crm/cuota/cumplir")
def crm_cuota_cumplir(
    request: Request,
    cuota_id: int = Form(...),
    radicado_interno: str = Form(...),
    fecha_pago: str = Form(""),
    resultado: str = Form("CUMPLIO"),
):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                fecha = str(fecha_pago or "").strip() or crm_service.hoy_colombia().isoformat()
                autor = crm_service.nombre_usuario_sesion(request)
                resultado_n = str(resultado or "CUMPLIO").strip().upper()
                if resultado_n not in {"CUMPLIO", "INCUMPLIDO"}:
                    raise ValueError("Resultado de cuota no válido")
                cur.execute(
                    """
                    UPDATE acuerdos_pago_cuotas
                    SET estado=%s,
                        cumplida_en=%s,
                        cumplida_por=%s,
                        resultado_en=%s,
                        resultado_por=%s,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE id=%s
                      AND UPPER(COALESCE(estado,'PENDIENTE')) IN ('PENDIENTE','')
                    """,
                    (resultado_n, fecha, autor, fecha, autor, int(cuota_id)),
                )
                if resultado_n == "INCUMPLIDO":
                    cur.execute(
                        """
                        UPDATE acuerdos_pago
                        SET estado='INCUMPLIDO', updated_at=CURRENT_TIMESTAMP
                        WHERE id=(SELECT acuerdo_id FROM acuerdos_pago_cuotas WHERE id=%s)
                        """,
                        (int(cuota_id),),
                    )
                cur.execute("SELECT acuerdo_id FROM acuerdos_pago_cuotas WHERE id=%s", (int(cuota_id),))
                fila = cur.fetchone()
                if fila:
                    cur.execute(
                        """
                        SELECT COUNT(*) AS total,
                               COUNT(*) FILTER (
                                   WHERE UPPER(COALESCE(estado,'')) IN ('CUMPLIDO','CUMPLIO','PAGADA')
                                     AND NOT COALESCE(anulado, FALSE)
                               ) AS cumplidas
                        FROM acuerdos_pago_cuotas
                        WHERE acuerdo_id=%s
                        """,
                        (int(fila["acuerdo_id"]),),
                    )
                    st = cur.fetchone()
                    if st and int(st["total"] or 0) > 0 and int(st["total"]) == int(st["cumplidas"] or 0):
                        cur.execute(
                            "UPDATE acuerdos_pago SET estado='CUMPLIDO', updated_at=CURRENT_TIMESTAMP WHERE id=%s",
                            (int(fila["acuerdo_id"]),),
                        )
        return _redirect("/crm", radicado_interno=str(radicado_interno).strip(), mensaje="Cuota marcada como cumplida")
    except Exception as exc:
        print(f"[CRM] Error marcando cuota: {exc!r}", flush=True)
        return _redirect("/crm", radicado_interno=str(radicado_interno).strip(), error="No fue posible marcar la cuota")
    finally:
        conn.release()


@app.post("/crm/contacto/marca")
def crm_contacto_marca(
    request: Request,
    radicado_interno: str = Form(...),
    contacto_id: int = Form(...),
    tipo: str = Form(...),
    valor: str = Form(...),
    estado: str = Form(""),
):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                estado_n = str(estado or "").strip().upper()
                if estado_n not in {"", "FUNCIONA", "NO_FUNCIONA"}:
                    raise ValueError("Marca no válida")
                if not estado_n:
                    cur.execute(
                        "DELETE FROM crm_contacto_marcas WHERE contacto_id=%s AND tipo=%s AND valor=%s",
                        (int(contacto_id), str(tipo).upper(), str(valor)),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO crm_contacto_marcas
                            (contacto_id, tipo, valor, estado, marcado_por, marcado_en)
                        VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                        ON CONFLICT (contacto_id, tipo, valor) DO UPDATE
                           SET estado=EXCLUDED.estado,
                               marcado_por=EXCLUDED.marcado_por,
                               marcado_en=CURRENT_TIMESTAMP
                        """,
                        (
                            int(contacto_id),
                            str(tipo).upper(),
                            str(valor),
                            estado_n,
                            crm_service.nombre_usuario_sesion(request),
                        ),
                    )
        return _redirect("/crm", radicado_interno=str(radicado_interno).strip(), mensaje="Marca de contacto guardada")
    except Exception as exc:
        print(f"[CRM] Error marcando contacto: {exc!r}", flush=True)
        return _redirect("/crm", radicado_interno=str(radicado_interno).strip(), error="No fue posible guardar la marca")
    finally:
        conn.release()


@app.post("/crm/nombre")
def crm_nombre_visible(
    request: Request,
    radicado_interno: str = Form(...),
    contacto_id: int = Form(...),
    nombre_visible: str = Form(""),
):
    if str(getattr(request.state, "perfil_codigo", "") or "").upper() != "ADMIN":
        return _redirect("/crm", error="Solo el administrador puede corregir el nombre visible")
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                texto = " ".join(str(nombre_visible or "").split())
                if not texto:
                    cur.execute("DELETE FROM crm_nombre_visible WHERE contacto_id=%s", (int(contacto_id),))
                else:
                    cur.execute(
                        """
                        INSERT INTO crm_nombre_visible (contacto_id, nombre_visible, actualizado_por, updated_at)
                        VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
                        ON CONFLICT (contacto_id) DO UPDATE
                           SET nombre_visible=EXCLUDED.nombre_visible,
                               actualizado_por=EXCLUDED.actualizado_por,
                               updated_at=CURRENT_TIMESTAMP
                        """,
                        (int(contacto_id), texto, crm_service.nombre_usuario_sesion(request)),
                    )
        return _redirect("/crm", radicado_interno=str(radicado_interno).strip(), mensaje="Nombre visible actualizado")
    finally:
        conn.release()


@app.get("/crm/acuerdo/{acuerdo_id}/docx")
def crm_acuerdo_docx(request: Request, acuerdo_id: int, radicado_interno: str | None = None):
    return _crm_exportar_acuerdo(acuerdo_id, radicado_interno, "docx")


@app.get("/crm/pruebas/acuerdo-pdf")
def crm_prueba_acuerdo_pdf():
    """Genera un PDF de muestra con la misma conversión del posible acuerdo.

    Solo existe en modo pruebas, para comprobar LibreOffice en Render.
    """
    import modo_pruebas

    if not modo_pruebas.activo():
        raise HTTPException(status_code=404, detail="No encontrado")
    contexto = acuerdo_export.contexto_acuerdo(
        {
            "deudor_nombre": "Prueba Acuerdo",
            "deudor_identificacion": "1000000000",
            "conjunto_nombre": "Conjunto de prueba",
            "torre_apto": "1-01",
            "radicado_interno": "EXP-PRUEBA",
            "radicado_rama": "",
            "acuerdo": {
                "id": 0,
                "valor_acordado": 100000,
                "numero_cuotas": 1,
                "created_at": crm_service.hoy_colombia(),
            },
            "cuotas": [
                {
                    "numero_cuota": 1,
                    "fecha_vencimiento": crm_service.hoy_colombia(),
                    "valor_cuota": 100000,
                    "anulado": False,
                }
            ],
        }
    )
    buf = acuerdo_export.render_pdf(contexto)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="acuerdo_de_pago_prueba.pdf"'},
    )


@app.get("/crm/acuerdo/{acuerdo_id}/pdf")
def crm_acuerdo_pdf(request: Request, acuerdo_id: int, radicado_interno: str | None = None):
    return _crm_exportar_acuerdo(acuerdo_id, radicado_interno, "pdf")


def _crm_exportar_acuerdo(acuerdo_id: int, radicado_interno: str | None, formato: str):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            rid = str(radicado_interno or "").strip()
            if not rid:
                cur.execute(
                    """
                    SELECT po.radicado_interno
                    FROM acuerdos_pago a
                    JOIN proceso_obligaciones po ON po.obligacion_id=a.obligacion_id
                    WHERE a.id=%s
                    ORDER BY po.es_principal DESC, po.id
                    LIMIT 1
                    """,
                    (int(acuerdo_id),),
                )
                row = cur.fetchone()
                rid = str((row or {}).get("radicado_interno") or "").strip()
            cuenta = crm_service.cargar_cuenta(cur, rid) if rid else None
            if not cuenta or not cuenta.get("acuerdo") or int(cuenta["acuerdo"]["id"]) != int(acuerdo_id):
                raise ValueError("No se encontró el acuerdo de esta cuenta.")
            if cuenta.get("conjunto_id"):
                cur.execute(
                    """
                    SELECT ct.identificacion AS nit
                    FROM conjuntos_residenciales c
                    LEFT JOIN contactos ct ON ct.id=c.contacto_id
                    WHERE c.id=%s
                    """,
                    (int(cuenta["conjunto_id"]),),
                )
                nit_row = cur.fetchone()
                cuenta["conjunto_nit"] = (nit_row or {}).get("nit") or ""
            contexto = acuerdo_export.contexto_acuerdo(cuenta)
        if formato == "pdf":
            buf = acuerdo_export.render_pdf(contexto)
            media = "application/pdf"
        else:
            buf = acuerdo_export.render_docx(contexto)
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        filename = acuerdo_export.nombre_archivo(contexto, formato)
        return StreamingResponse(
            buf,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception as exc:
        print(f"[CRM] Error exportando acuerdo: {exc!r}", flush=True)
        error_msg = (
            str(exc).strip()
            if isinstance(exc, ValueError) and str(exc).strip()
            else "No fue posible descargar el acuerdo"
        )
        params = {"error": error_msg}
        if radicado_interno:
            params["radicado_interno"] = radicado_interno
        return _redirect("/crm", **params)
    finally:
        conn.release()


@app.post("/crm/anular")
def crm_anular(
    gestion_id: int = Form(...),
    inmueble_id: str | None = Form(None),
    radicado_interno: str | None = Form(None),
    tabla_origen: str = Form("gestiones_crm"),
):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                anulado = False

                if tabla_origen == "gestiones_crm":
                    cur.execute("SELECT id FROM gestiones_crm WHERE id=%s LIMIT 1", (gestion_id,))
                    if cur.fetchone():
                        cols = expedientes_service._cols(cur, "gestiones_crm")
                        if "estado" in cols:
                            cur.execute(
                                "UPDATE gestiones_crm SET anulado=TRUE, estado='ANULADO' WHERE id=%s",
                                (gestion_id,),
                            )
                        else:
                            cur.execute(
                                "UPDATE gestiones_crm SET anulado=TRUE WHERE id=%s",
                                (gestion_id,),
                            )
                        anulado = True

                if not anulado and expedientes_service._table_exists(cur, "gestiones_cartera"):
                    cols_c = expedientes_service._cols(cur, "gestiones_cartera")
                    id_col = "id" if "id" in cols_c else ("id_gestion" if "id_gestion" in cols_c else "gestion_id")
                    if id_col in cols_c:
                        cur.execute(
                            f"SELECT {id_col} FROM gestiones_cartera WHERE {id_col}=%s LIMIT 1",
                            (gestion_id,),
                        )
                        if cur.fetchone():
                            if "anulado" in cols_c:
                                cur.execute(
                                    f"UPDATE gestiones_cartera SET anulado=TRUE WHERE {id_col}=%s",
                                    (gestion_id,),
                                )
                            elif "estado" in cols_c:
                                cur.execute(
                                    f"UPDATE gestiones_cartera SET estado='ANULADO' WHERE {id_col}=%s",
                                    (gestion_id,),
                                )
                            else:
                                cur.execute(
                                    f"DELETE FROM gestiones_cartera WHERE {id_col}=%s",
                                    (gestion_id,),
                                )
                            anulado = True

                params = {}
                if radicado_interno:
                    params["radicado_interno"] = radicado_interno
                if not anulado:
                    return _redirect("/crm", error="Gestión no encontrada", **params)

        return _redirect("/crm", mensaje="Gestión anulada exitosamente", **params)
    except Exception as exc:
        print(f"[CRM] Error anulando gestion: {exc!r}", flush=True)
        params = {}
        if radicado_interno:
            params["radicado_interno"] = radicado_interno
        return _redirect("/crm", error="No fue posible anular la gestión", **params)
    finally:
        conn.release()


# ==============================================================================
# VENCIMIENTOS Y ACUERDOS
# GET/POST de agenda viven solo en agenda_service.py (cuotas, contactos, auditoría).
# Se conserva incumplir aquí: no tiene equivalente en agenda.
# ==============================================================================
@app.post("/acuerdos/incumplir")
def incumplir_acuerdo(request: Request, acuerdo_id: int = Form(...)):
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE acuerdos_pago SET estado='INCUMPLIDO', updated_at=CURRENT_TIMESTAMP WHERE id=%s", (acuerdo_id,))
        return _redirect("/vencimientos", mensaje="Acuerdo+marcado+como+incumplido")
    finally:
        conn.release()


@app.get("/pdfs/{filename}", include_in_schema=False)
def servir_pdf_autenticado(filename: str):
    """Descarga de PDF con sesión ERP (no público vía /static/)."""
    import pdf_storage

    try:
        path = pdf_storage.resolve_pdf(filename)
    except ValueError:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return FileResponse(
        path=str(path),
        media_type="application/pdf",
        filename=filename,
        headers={"Cache-Control": "private, max-age=300"},
    )


@app.get("/expediente-docs/{radicado}/{rest:path}", include_in_schema=False)
def servir_expediente_doc(radicado: str, rest: str):
    """PDF de actuación guardado en disco ERP (auth de sesión; fuera de /static/)."""
    import expediente_docs_storage as eds

    rad = eds.safe_radicado_segment(radicado)
    parts = [p for p in (rest or "").split("/") if p and p not in {".", ".."}]
    if not parts or any("/" in p or "\\" in p for p in parts):
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    # Solo nombres de archivo sanitizados (sin path traversal).
    from pathlib import Path as _Path

    for part in parts:
        if _Path(part).name != part:
            raise HTTPException(status_code=404, detail="Documento no encontrado")

    root = eds.local_docs_root().resolve()
    path = root.joinpath(rad, *parts).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return FileResponse(
        path=str(path),
        media_type="application/pdf",
        filename=parts[-1],
        headers={"Cache-Control": "private, max-age=300"},
    )


# ==============================================================================
# INFORMES Y DESCARGA EXCEL
# ==============================================================================
@app.get("/informes")
def informes(request: Request):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS n
                FROM procesos
                WHERE UPPER(COALESCE(estado, 'ACTIVO')) <> 'INACTIVO'
                """
            )
            total = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*) AS n FROM contactos")
            total_contactos = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*) AS n FROM inmuebles_ph")
            total_inmuebles = int(cur.fetchone()["n"])
        return render_template("informes.html", {"request": request, "total_procesos": total, "total_contactos": total_contactos, "total_inmuebles": total_inmuebles})
    finally:
        conn.release()


@app.get("/herramientas/estado-cuenta")
def vista_estado_cuenta_pdf(request: Request):
    """Herramienta interna (sesión requerida): PDF COLON → Excel estructurado."""
    return render_template(
        "estado_cuenta_pdf.html",
        {
            "request": request,
            "max_mb": int(MAX_PDF_BYTES / (1024 * 1024)),
            "max_archivos": MAX_ARCHIVOS_LOTE,
            "ui_batch_size": getattr(estado_cuenta_pdf_service, "UI_BATCH_SIZE", 15),
            "parse_workers": getattr(estado_cuenta_pdf_service, "PARSE_WORKERS", 4),
            "modo_phasecob": False,
        },
    )


def _legal_api_configurada() -> bool:
    return bool((os.environ.get("LEGAL_API_BASE_URL") or "").strip())


def _legal_api_env_debug_payload() -> dict[str, Any]:
    """Metadatos seguros de LEGAL_API_BASE_URL (nunca la URL ni el host)."""
    from external_legal_client import (
        BUSCAR_QUERY_KEYS,
        RELATIVE_ENDPOINT_TEMPLATES,
        _base_path_from_url,
        _joined_path_examples,
    )

    stripped = (os.environ.get("LEGAL_API_BASE_URL") or "").strip()
    base_path = _base_path_from_url(stripped) if stripped else ""
    has_port = bool(urlparse(stripped).port) if stripped else False
    return {
        "legal_api_base_url_present": bool(stripped),
        "legal_api_base_url_len": len(stripped),
        "startswith_https": stripped.lower().startswith("https://"),
        "base_path": base_path,
        "base_has_explicit_port": has_port,
        "relative_endpoints": list(RELATIVE_ENDPOINT_TEMPLATES),
        "buscar_query_keys": list(BUSCAR_QUERY_KEYS),
        "joined_path_examples": _joined_path_examples(stripped) if stripped else [],
    }


# ISO date or datetime → solo YYYY-MM-DD para UI consulta-proceso.
_ISO_FECHA_DISPLAY_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})"
    r"(?:[T\s]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
_ACTUACION_FECHA_KEYS = (
    "fecha_actuacion",
    "inicio_termino",
    "fin_termino",
    "fecha_registro",
)


def _fecha_display_consulta(value: Any) -> Any:
    """Quita la hora de ISO datetimes para mostrar solo la fecha (YYYY-MM-DD)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return value
    match = _ISO_FECHA_DISPLAY_RE.match(text)
    if match:
        return match.group(1)
    return value


def _detalle_filas_consulta(detalle) -> list[tuple[str, Any]]:
    """Pares etiqueta/valor para la tabla de detalle en la UI."""
    return [
        ("Juzgado / despacho", detalle.juzgado),
        ("Estado", detalle.estado),
        ("Ponente", detalle.ponente),
        ("Llave proceso", detalle.llave_proceso),
        ("Departamento", detalle.departamento),
        ("Tipo de proceso", detalle.tipo_proceso),
        ("Clase", detalle.clase_proceso),
        ("Subclase", detalle.subclase_proceso),
        ("Recurso", detalle.recurso),
        ("Ubicación", detalle.ubicacion),
        ("Fecha creación", _fecha_display_consulta(detalle.fecha_creacion)),
        (
            "Última actuación",
            _fecha_display_consulta(detalle.fecha_ultima_actuacion),
        ),
        ("Contenido radicación", detalle.contenido_radicacion),
    ]


def _actuacion_display_dict(actuacion: Any) -> dict[str, Any]:
    """model_dump de actuación con fechas solo-día para la plantilla."""
    data = actuacion.model_dump() if hasattr(actuacion, "model_dump") else dict(actuacion)
    for key in _ACTUACION_FECHA_KEYS:
        if key in data:
            data[key] = _fecha_display_consulta(data.get(key))
    return data


@app.get("/herramientas/consulta-proceso/debug-env")
def debug_legal_api_env(request: Request):
    """Admin only: present/len/https flag de LEGAL_API_BASE_URL sin filtrar secretos."""
    if getattr(request.state, "perfil_codigo", None) != permisos.PERFIL_ADMIN:
        return JSONResponse({"error": "No autorizado"}, status_code=403)
    return JSONResponse(_legal_api_env_debug_payload())


def _require_admin_html(request: Request):
    """None si admin; si no, RedirectResponse o template 403 simple."""
    if getattr(request.state, "perfil_codigo", None) != permisos.PERFIL_ADMIN:
        return _redirect("/informes", error="Solo+administrador")
    return None


@app.get("/herramientas/google-drive", include_in_schema=False)
def vista_google_drive_oauth(request: Request):
    """Admin: estado OAuth Drive + botón conectar (sin Python local)."""
    denied = _require_admin_html(request)
    if denied is not None:
        return denied
    import google_drive_oauth as gdo

    return render_template(
        "google_drive_conectar.html",
        {
            "request": request,
            "status": gdo.status_snapshot(),
            "error": None,
            "refresh_token": None,
            "token_warning": None,
        },
    )


@app.get("/herramientas/google-drive/conectar", include_in_schema=False)
def google_drive_conectar(request: Request):
    """Admin: redirige a Google OAuth (drive.file, access_type=offline)."""
    denied = _require_admin_html(request)
    if denied is not None:
        return denied
    import google_drive_oauth as gdo

    if not gdo.oauth_client_ready():
        return render_template(
            "google_drive_conectar.html",
            {
                "request": request,
                "status": gdo.status_snapshot(),
                "error": (
                    "Faltan GOOGLE_OAUTH_CLIENT_ID y/o GOOGLE_OAUTH_CLIENT_SECRET en Render. "
                    "Configúralos y redeploy antes de conectar."
                ),
                "refresh_token": None,
                "token_warning": None,
            },
        )
    try:
        user_id = str(getattr(request.state, "user_id", "") or "")
        state = gdo.mint_oauth_state(user_id=user_id)
        url = gdo.build_authorize_url(state=state)
    except ValueError as exc:
        return render_template(
            "google_drive_conectar.html",
            {
                "request": request,
                "status": gdo.status_snapshot(),
                "error": str(exc),
                "refresh_token": None,
                "token_warning": None,
            },
        )
    response = RedirectResponse(url=url, status_code=302)
    response.set_cookie(
        key=gdo.STATE_COOKIE,
        value=state,
        max_age=gdo.STATE_TTL_S,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )
    return response


@app.get("/herramientas/google-drive/oauth/callback", include_in_schema=False)
def google_drive_oauth_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
):
    """Admin: intercambia code → guarda refresh_token cifrado en DB.

    El token solo se muestra en pantalla si el guardado en DB falló.
    """
    denied = _require_admin_html(request)
    if denied is not None:
        return denied
    import google_drive_oauth as gdo

    ctx: dict[str, Any] = {
        "request": request,
        "status": gdo.status_snapshot(),
        "error": None,
        "refresh_token": None,
        "token_warning": None,
        "saved_to_db": False,
    }

    def _finish(template_ctx: dict) -> Any:
        template_ctx["status"] = gdo.status_snapshot()
        resp = render_template("google_drive_conectar.html", template_ctx)
        if template_ctx.get("refresh_token"):
            resp.headers["Cache-Control"] = "no-store"
        try:
            resp.delete_cookie(
                gdo.STATE_COOKIE,
                path="/",
                secure=True,
                httponly=True,
                samesite="lax",
            )
        except Exception:
            pass
        return resp

    if error:
        ctx["error"] = f"Google denegó el acceso: {error}"
        return _finish(ctx)

    cookie_state = request.cookies.get(gdo.STATE_COOKIE) or ""
    user_id = str(getattr(request.state, "user_id", "") or "")
    state_ok = (
        bool(state)
        and bool(cookie_state)
        and hmac.compare_digest(state, cookie_state)
        and gdo.verify_oauth_state(state, user_id=user_id)
    )
    if not state_ok:
        ctx["error"] = (
            "State OAuth inválido o expirado. Vuelve a pulsar «Conectar con Google»."
        )
        return _finish(ctx)

    if not (code or "").strip():
        ctx["error"] = "Google no envió código de autorización."
        return _finish(ctx)

    try:
        tokens = gdo.exchange_code_for_tokens(code.strip())
    except Exception as exc:
        ctx["error"] = f"No se pudo intercambiar el código: {exc}"
        return _finish(ctx)

    refresh = (tokens.get("refresh_token") or "").strip()
    if not refresh:
        ctx["error"] = (
            "Google no devolvió refresh_token. Usa cliente tipo «Aplicación web» "
            "con redirect URI exacto, revoca el acceso previo de la app en "
            "myaccount.google.com/permissions y vuelve a conectar."
        )
        return _finish(ctx)

    from app_settings import save_google_oauth_refresh_token

    saved = save_google_oauth_refresh_token(refresh)
    ctx["saved_to_db"] = saved
    if saved:
        ctx["token_warning"] = (
            "Token guardado cifrado en la base. Drive ya puede usarlo tras el próximo sync. "
            "No hace falta copiarlo a Render."
        )
        _json_log("INFO", "google_drive_oauth_connected", saved_to_db=True)
    else:
        ctx["refresh_token"] = refresh
        ctx["token_warning"] = (
            "No se pudo guardar en DB (¿migración app_settings aplicada?). "
            "Copia el token a Render → GOOGLE_OAUTH_REFRESH_TOKEN y redeploy. "
            "No lo pegues en chats."
        )
        _json_log("WARN", "google_drive_oauth_connected", saved_to_db=False)
    return _finish(ctx)


@app.get("/herramientas/consulta-proceso")
async def vista_consulta_proceso(request: Request, radicado: str = ""):
    """Herramienta: consulta detalle/actuaciones/sujetos vía LegalAPIClient."""
    from external_legal_client import LegalAPIClient

    radicado_limpio = (radicado or "").strip()
    api_ok = _legal_api_configurada()
    ctx: dict[str, Any] = {
        "request": request,
        "radicado": radicado_limpio,
        "api_configurada": api_ok,
        "error": None,
        "resultado": None,
    }

    if not radicado_limpio:
        return render_template("consulta_proceso.html", ctx)

    if not api_ok:
        ctx["error"] = "Falta configurar LEGAL_API_BASE_URL"
        return render_template("consulta_proceso.html", ctx)

    try:
        async with LegalAPIClient() as client:
            id_interno = await client.consultar_id_por_radicado(radicado_limpio)
            detalle = await client.obtener_detalle(id_interno)
            actuaciones = await client.obtener_actuaciones(id_interno)
            sujetos = await client.obtener_sujetos(id_interno)
        ctx["resultado"] = {
            "id_interno": id_interno,
            "detalle_filas": _detalle_filas_consulta(detalle),
            "actuaciones": [_actuacion_display_dict(a) for a in actuaciones],
            "sujetos": [s.model_dump() for s in sujetos],
        }
    except HTTPException as exc:
        detail = exc.detail
        # Solo el detail exacto de _base_url_from_env. Mensajes que mencionan
        # LEGAL_API_BASE_URL (p. ej. HTML/WAF) NO deben mapearse a "Falta configurar…".
        if isinstance(detail, str) and detail.strip() == "LEGAL_API_BASE_URL no configurada":
            ctx["error"] = "Falta configurar LEGAL_API_BASE_URL"
        else:
            ctx["error"] = detail if isinstance(detail, str) else "Error al consultar el proceso"
    except Exception as exc:
        _json_log("ERROR", "consulta_proceso_fallo", error=type(exc).__name__)
        ctx["error"] = "No fue posible completar la consulta. Intente de nuevo."

    return render_template("consulta_proceso.html", ctx)


@app.get("/landing")
def vista_landing_gestionlegal(request: Request):
    """Página institucional pública de Gestión Legal."""
    return render_template("landing_gestionlegal.html", {"request": request})


@app.get("/politica-de-datos", include_in_schema=False)
def vista_politica_datos(request: Request):
    """Política de tratamiento de datos de la página pública."""
    return render_template("politica_datos.html", {"request": request})


_ROBOTS_TXT = """User-agent: *
Allow: /

Disallow: /login
Disallow: /logout
Disallow: /health
Disallow: /dashboard
Disallow: /admin/
Disallow: /api/
Disallow: /docs
Disallow: /redoc
Disallow: /openapi.json
Disallow: /expedientes
Disallow: /expediente
Disallow: /expediente-docs
Disallow: /actuacion
Disallow: /crear_expediente_completo
Disallow: /crear_proceso_cascada
Disallow: /alertas-seguimiento
Disallow: /pdfs
Disallow: /static/pdfs/
Disallow: /informes
Disallow: /herramientas
Disallow: /phasecob
Disallow: /liquidador
Disallow: /descargar-excel
Disallow: /contactos
Disallow: /consultas-web
Disallow: /conjuntos
Disallow: /procesos
Disallow: /tareas
Disallow: /crm
Disallow: /acuerdos
Disallow: /vencimientos
Disallow: /cartas-cobro
Disallow: /supervision-agente
Disallow: /sms
Disallow: /portal-ph
Disallow: /__interno
Disallow: /diagnostico-cartera

Sitemap: https://gestionlegal.co/sitemap.xml
"""

_SITEMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://gestionlegal.co/</loc>
  </url>
</urlset>
"""


@app.get("/robots.txt", include_in_schema=False)
def robots_txt():
    """Indica a los buscadores la portada pública y cierra el ERP."""
    return Response(content=_ROBOTS_TXT, media_type="text/plain; charset=utf-8")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml():
    """Mapa público: solo la portada de gestionlegal.co."""
    return Response(content=_SITEMAP_XML, media_type="application/xml")


@app.post("/diagnostico-cartera", include_in_schema=False)
async def recibir_diagnostico_cartera(request: Request):
    """Formulario público de la landing. No exige sesión ni abre un encargo."""
    return await consultas_web.responder(request)


@app.get("/consultas-web", include_in_schema=False)
def vista_consultas_web(request: Request):
    """Bandeja interna de las solicitudes que llegan desde gestionlegal.co."""
    try:
        filas = consultas_web.listar()
        error = None
    except Exception as exc:
        _json_log("ERROR", "consultas_web_listar_fallo", error=type(exc).__name__)
        filas = []
        error = "No se pudo leer las solicitudes. Inténtelo de nuevo en un momento."
        if type(exc).__name__ == "UndefinedTable":
            error = (
                "Falta la tabla de solicitudes. Hay que aplicar la migración "
                "20261218_consultas_web antes de usar esta pantalla."
            )
    return render_template(
        "consultas_web.html",
        {"request": request, "filas": filas, "error": error},
    )


@app.get("/phasecob")
def vista_phasecob(request: Request):
    """
    Módulo secreto (URL directa, sin menú): mismo flujo de estados de cuenta
    + certificados, con edición post-análisis de nombres, cédulas, FMI y
    remapeo de conceptos → ordinaria antes de generar Word.
    """
    return render_template(
        "estado_cuenta_pdf.html",
        {
            "request": request,
            "max_mb": int(MAX_PDF_BYTES / (1024 * 1024)),
            "max_archivos": MAX_ARCHIVOS_LOTE,
            "ui_batch_size": getattr(estado_cuenta_pdf_service, "UI_BATCH_SIZE", 15),
            "parse_workers": getattr(estado_cuenta_pdf_service, "PARSE_WORKERS", 4),
            "modo_phasecob": True,
        },
    )


async def _leer_pdfs_upload(archivos: list[UploadFile]) -> list[tuple[str, bytes]]:
    if not archivos:
        raise HTTPException(status_code=400, detail="Debe adjuntar al menos un archivo PDF.")
    # Filtra vacíos que a veces manda el browser con multiple
    archivos = [a for a in archivos if a and a.filename]
    if not archivos:
        raise HTTPException(status_code=400, detail="Debe adjuntar al menos un archivo PDF.")
    if len(archivos) > MAX_ARCHIVOS_LOTE:
        raise HTTPException(
            status_code=400,
            detail=f"Máximo {MAX_ARCHIVOS_LOTE} PDF por lote.",
        )

    leidos: list[tuple[str, bytes]] = []
    for archivo in archivos:
        # Solo tope de lectura aquí; la validación dura queda aislada por archivo en el lote
        # para que un PDF malo no tumbe las cuentas OK del mismo request.
        contenido = await archivo.read(MAX_PDF_BYTES + 1)
        leidos.append((archivo.filename, contenido))
    return leidos


@app.post("/herramientas/estado-cuenta/analizar")
async def analizar_estado_cuenta_pdf_endpoint(archivos: list[UploadFile] = File(...)):
    """Analiza uno o varios PDF en aislamiento (sin cruces entre cuentas)."""
    lote = await _leer_pdfs_upload(archivos)
    try:
        # Hilo aparte: no bloquea health-checks ni el event loop de Render.
        resultado = await asyncio.to_thread(
            estado_cuenta_pdf_service.procesar_lote_estados_cuenta, lote, incluir_excel=False
        )
    except EstadoCuentaPdfError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _json_log("ERROR", "estado_cuenta_pdf_analisis_fallo", error=type(exc).__name__)
        raise HTTPException(
            status_code=422,
            detail=f"No fue posible leer el/los PDF ({type(exc).__name__}). "
            f"Si el lote es grande, intente en grupos de {getattr(estado_cuenta_pdf_service, 'UI_BATCH_SIZE', 15)}.",
        ) from None

    return {
        "archivos_recibidos": resultado["archivos_recibidos"],
        "archivos_ok": resultado["archivos_ok"],
        "archivos_fallidos": resultado["archivos_fallidos"],
        "movimientos_totales": resultado["movimientos_totales"],
        "cache_id": resultado.get("cache_id") or "",
        "cuentas": resultado["cuentas"],
        "parse_workers": getattr(estado_cuenta_pdf_service, "PARSE_WORKERS", 4),
    }


@app.post("/herramientas/estado-cuenta/excel")
async def exportar_estado_cuenta_pdf_excel(
    cache_id: str = Form(""),
    archivos: list[UploadFile] | None = File(None),
):
    """Excel del lote. Si hay cache_id, no vuelve a leer los PDF."""
    excel = None
    n = 0
    ok = 0
    fallidos = 0
    movs = 0
    if cache_id:
        excel = await asyncio.to_thread(estado_cuenta_pdf_service.excel_desde_cache, cache_id)
        if excel is None:
            raise HTTPException(status_code=404, detail="El análisis expiró. Se reintentará con los PDF.")
    if excel is None:
        lote = await _leer_pdfs_upload(archivos or [])
        try:
            resultado = await asyncio.to_thread(
                estado_cuenta_pdf_service.procesar_lote_estados_cuenta, lote, incluir_excel=True
            )
        except EstadoCuentaPdfError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            _json_log("ERROR", "estado_cuenta_pdf_excel_fallo", error=type(exc).__name__)
            raise HTTPException(
                status_code=422,
                detail=f"No fue posible convertir el/los PDF ({type(exc).__name__}). "
                f"Si el lote es grande, intente en grupos de {getattr(estado_cuenta_pdf_service, 'UI_BATCH_SIZE', 15)}.",
            ) from None
        if resultado["movimientos_totales"] == 0:
            raise HTTPException(
                status_code=422,
                detail="No se detectaron movimientos en ningún PDF del lote.",
            )
        excel = resultado["excel"]
        n = resultado["archivos_recibidos"]
        ok = resultado["archivos_ok"]
        fallidos = resultado["archivos_fallidos"]
        movs = resultado["movimientos_totales"]
    return StreamingResponse(
        excel,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="Estados_Cuenta_lote_{n or "cache"}.xlsx"',
            "X-Archivos-Recibidos": str(n),
            "X-Archivos-Ok": str(ok),
            "X-Archivos-Fallidos": str(fallidos),
            "X-Movimientos-Extraidos": str(movs),
        },
    )


async def _cuentas_lote_para_bolsa(
    cache_id: str,
    archivos: list[UploadFile] | None,
) -> list[dict]:
    """Resuelve cuentas con rows desde caché o re-parseando PDFs (sin Excel)."""
    if cache_id:
        cuentas = await asyncio.to_thread(estado_cuenta_pdf_service.cuentas_desde_cache, cache_id)
        if cuentas is not None:
            return cuentas
        if not archivos:
            raise HTTPException(
                status_code=404,
                detail="El análisis expiró o ya se liberó tras armar el Excel. Reenvíe los PDF.",
            )
    lote = await _leer_pdfs_upload(archivos or [])
    try:
        _cache_id, cuentas = await asyncio.to_thread(
            estado_cuenta_pdf_service.procesar_lote_obtener_cuentas, lote
        )
    except EstadoCuentaPdfError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _json_log("ERROR", "estado_cuenta_bolsa_parseo_fallo", error=type(exc).__name__)
        raise HTTPException(
            status_code=422,
            detail=f"No fue posible leer el/los PDF ({type(exc).__name__}).",
        ) from None
    return cuentas


def _form_flag_true(raw: str | None) -> bool:
    return str(raw or "").strip().lower() in {"1", "true", "yes", "on", "si", "sí"}


async def _payload_bolsa_global(
    cache_id: str,
    archivos: list[UploadFile] | None,
    *,
    extender_certificado_saldo_anterior: bool = False,
) -> dict:
    """Resuelve cuentas y calcula Bolsa Global (shared por JSON/Excel/export)."""
    cuentas = await _cuentas_lote_para_bolsa(cache_id, archivos)
    return await asyncio.to_thread(
        bolsa_global_estado_cuenta_service.calcular_bolsa_lote,
        cuentas,
        extender_certificado_saldo_anterior=extender_certificado_saldo_anterior,
    )


@app.post("/herramientas/estado-cuenta/bolsa-global")
async def calcular_bolsa_global_estado_cuenta(
    cache_id: str = Form(""),
    archivos: list[UploadFile] | None = File(None),
    extender_certificado_saldo_anterior: str = Form("false"),
):
    """
    Método Bolsa Global por deudor/archivo (Art. 1653-1655).
    Endpoint aparte del Excel de transcripción (PR #20).
    Requiere sesión + accion.editar (middleware genérico de POST).
    `extender_certificado_saldo_anterior`: desglose cuotas hacia atrás
    solo si el abogado extiende el certificado a esa fecha.
    """
    return await _payload_bolsa_global(
        cache_id,
        archivos,
        extender_certificado_saldo_anterior=_form_flag_true(
            extender_certificado_saldo_anterior
        ),
    )


@app.post("/herramientas/estado-cuenta/bolsa-global/excel")
async def exportar_bolsa_global_excel(
    cache_id: str = Form(""),
    archivos: list[UploadFile] | None = File(None),
    extender_certificado_saldo_anterior: str = Form("false"),
):
    """Descarga Excel dedicado de mora/capital limpio (no toca generar_excel_lote)."""
    payload = await _payload_bolsa_global(
        cache_id,
        archivos,
        extender_certificado_saldo_anterior=_form_flag_true(
            extender_certificado_saldo_anterior
        ),
    )
    excel = await asyncio.to_thread(
        bolsa_global_estado_cuenta_service.generar_excel_bolsa_global, payload
    )
    return StreamingResponse(
        excel,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="bolsa_global_capital_limpio.xlsx"',
            "X-Cuentas-Evaluadas": str(payload.get("cuentas_evaluadas") or 0),
        },
    )


@app.post("/herramientas/estado-cuenta/bolsa-global/json")
async def exportar_bolsa_global_json(
    cache_id: str = Form(""),
    archivos: list[UploadFile] | None = File(None),
    extender_certificado_saldo_anterior: str = Form("false"),
):
    """Descarga JSON del mismo resultado de Bolsa Global."""
    payload = await _payload_bolsa_global(
        cache_id,
        archivos,
        extender_certificado_saldo_anterior=_form_flag_true(
            extender_certificado_saldo_anterior
        ),
    )
    raw = await asyncio.to_thread(
        bolsa_global_estado_cuenta_service.resultado_a_json_bytes, payload
    )
    return StreamingResponse(
        raw,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="bolsa_global_capital_limpio.json"',
        },
    )


@app.get("/informes/desviaciones.xlsx")
def descargar_excel_desviaciones():
    conn = db.get_connection()
    try:
        output = exportaciones.generar_informe_desviaciones_excel(conn)
        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=informe_desviaciones_procesales.xlsx"},
        )
    finally:
        conn.release()


@app.get("/descargar-excel")
def descargar_excel():
    conn = db.get_connection()
    try:
        output = exportaciones.generar_informe_ejecutivo_excel(conn)
        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=reporte_ejecutivo_expedientes.xlsx"},
        )
    finally:
        conn.release()


# ==============================================================================
# LIQUIDADOR DE EXPENSAS PH
# ==============================================================================
def _resolver_obligacion_ph(cur, inmueble_id: int, obligacion_id: int | None = None) -> int:
    if obligacion_id is not None:
        cur.execute(
            """
            SELECT o.id
            FROM obligaciones o
            WHERE o.id=%s
              AND o.inmueble_id=%s
              AND UPPER(COALESCE(o.fuente_saldo,''))='EXPENSAS_PH'
              AND UPPER(COALESCE(o.estado,'ACTIVA')) NOT IN ('CANCELADA','ANULADA')
            LIMIT 1
            """,
            (int(obligacion_id), int(inmueble_id)),
        )
        row = cur.fetchone()
        if not row:
            raise ValueError("La obligación PH no pertenece al inmueble seleccionado o no está activa.")
        return int(row["id"] if isinstance(row, dict) else row[0])

    cur.execute(
        """
        SELECT o.id
        FROM obligaciones o
        WHERE o.inmueble_id=%s
          AND UPPER(COALESCE(o.fuente_saldo,''))='EXPENSAS_PH'
          AND UPPER(COALESCE(o.estado,'ACTIVA')) NOT IN ('CANCELADA','ANULADA')
        ORDER BY o.id DESC
        LIMIT 2
        """,
        (int(inmueble_id),),
    )
    rows = cur.fetchall()
    if not rows:
        cur.execute(
            """
            SELECT
                p.radicado_interno,
                p.tipo_proceso_id,
                p.naturaleza,
                p.estado,
                COUNT(DISTINCT CASE WHEN UPPER(pp.rol)='DEMANDADO' THEN pp.contacto_id END) AS demandados
            FROM procesos p
            JOIN proceso_partes pp ON pp.radicado_interno=p.radicado_interno
            WHERE p.inmueble_id=%s
            GROUP BY p.radicado_interno,p.tipo_proceso_id,p.naturaleza,p.estado
            ORDER BY p.radicado_interno DESC
            LIMIT 5
            """,
            (int(inmueble_id),),
        )
        procesos_ph = cur.fetchall()
        candidatos = [
            row for row in procesos_ph
            if str(row["naturaleza"] or "").upper() == "EJECUTIVO"
            and str(row["estado"] or "ACTIVO").upper() != "INACTIVO"
            and int(row["demandados"] or 0) >= 1
        ]
        if not candidatos:
            raise ValueError(
                "El inmueble no tiene una obligación PH activa y no existe un proceso ejecutivo "
                "válido para crearla automáticamente."
            )
        if len(candidatos) > 1:
            raise ValueError(
                "El inmueble tiene varios procesos ejecutivos candidatos; debe seleccionarse "
                "el expediente antes de crear la obligación PH."
            )

        proc = candidatos[0]
        radicado = str(proc["radicado_interno"])

        cur.execute(
            """
            SELECT id, identificacion, nombre
            FROM contactos
            WHERE id IN (
                SELECT pp.contacto_id
                FROM proceso_partes pp
                WHERE pp.radicado_interno=%s
                  AND UPPER(pp.rol)='DEMANDADO'
            )
            ORDER BY id
            """,
            (radicado,),
        )
        deudores = [dict(row) for row in cur.fetchall()]
        if not deudores:
            raise ValueError("El proceso ejecutivo no tiene demandados canónicos.")

        cur.execute(
            """
            SELECT c.id, c.identificacion, c.nombre
            FROM proceso_partes pp
            JOIN contactos c ON c.id=pp.contacto_id
            WHERE pp.radicado_interno=%s
              AND UPPER(pp.rol)='DEMANDANTE'
              AND pp.es_principal=TRUE
            LIMIT 1
            """,
            (radicado,),
        )
        acreedor = cur.fetchone()
        if not acreedor:
            raise ValueError("El proceso ejecutivo no tiene demandante acreedor principal.")

        cur.execute(
            """
            SELECT id, codigo, nombre, activo, requiere_documento,
                   requiere_conjunto, requiere_inmueble, fuente_saldo
            FROM tipos_obligacion
            WHERE codigo='CUOTAS_ADMINISTRACION' AND activo=TRUE
            LIMIT 1
            """
        )
        tipo_obligacion = cur.fetchone()
        if not tipo_obligacion:
            raise ValueError("No está configurado el tipo de obligación CUOTAS_ADMINISTRACION.")

        tipo_obligacion = dict(tipo_obligacion)
        obligacion_id_nueva = obligaciones_service.crear_obligacion(
            cur,
            radicado_interno=radicado,
            tipo_proceso_id=int(proc["tipo_proceso_id"]),
            tipo_obligacion=tipo_obligacion,
            deudor=deudores[0],
            acreedor=dict(acreedor),
            inmueble_id=int(inmueble_id),
            numero_documento=None,
            capital_inicial=0,
            fecha_exigibilidad=None,
        )
        obligaciones_service.vincular_partes_obligacion(
            cur,
            obligacion_id=obligacion_id_nueva,
            contactos_deudores=deudores,
        )
        obligaciones_service.vincular_obligacion_a_proceso(
            cur,
            radicado_interno=radicado,
            obligacion_id=obligacion_id_nueva,
            es_principal=True,
        )
        print(
            f"[LIQUIDADOR] Reparación histórica: {radicado} -> obligación PH {obligacion_id_nueva}",
            flush=True,
        )
        return int(obligacion_id_nueva)
    if len(rows) > 1:
        raise ValueError("El inmueble tiene más de una obligación PH activa; debe seleccionarse una obligación concreta.")
    row = rows[0]
    return int(row["id"] if isinstance(row, dict) else row[0])


@app.get("/liquidador")
def vista_liquidador(
    request: Request,
    inmueble_id: str | None = None,
    obligacion_id: str | None = None,
    tipo_tasa: str = "Máxima Legal",
    tasa_fija: float = 2.5,
    honorarios_pct: float = 23.8,
    gastos: float = 0.0,
):
    fecha_corte_obj = date.today()
    resultados = []
    resumen = {}
    lista_inmuebles = cargar_inmuebles_ph()
    inm_id_clean = None
    if inmueble_id:
        m = re.search(r"\d+", str(inmueble_id))
        if m:
            inm_id_clean = int(m.group(0))
    ob_id_clean = None
    if obligacion_id:
        m_ob = re.search(r"\d+", str(obligacion_id))
        if m_ob:
            ob_id_clean = int(m_ob.group(0))
    if inm_id_clean:
        try:
            conn = db.get_connection()
            try:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    ob_id_clean = _resolver_obligacion_ph(cur, inm_id_clean, ob_id_clean)
            finally:
                conn.release()
            resultados, resumen, _ = liquidador.motor_calculo_judicial(
                inm_id_clean, tipo_tasa, tasa_fija, honorarios_pct, gastos, fecha_corte_obj,
                autocausar=False, obligacion_id=ob_id_clean,
            )
        except Exception as e:
            print(f"[LIQUIDADOR] Error en auto-cálculo: {e}", flush=True)
    return render_template("liquidador.html", {"request": request, "inmuebles": lista_inmuebles, "resultados": resultados, "resumen": resumen, "parametros": {"inmueble_id": inmueble_id, "obligacion_id": ob_id_clean, "tipo_tasa": tipo_tasa, "tasa_fija": tasa_fija, "honorarios_pct": honorarios_pct, "gastos": gastos, "fecha_corte": fecha_corte_obj.strftime("%Y-%m-%d")}})


@app.post("/liquidador")
def calcular_liquidador(
    request: Request,
    inmueble_id: int = Form(...),
    obligacion_id: int | None = Form(None),
    tipo_tasa: str = Form(...),
    tasa_fija: float = Form(2.5),
    honorarios_pct: float = Form(23.8),
    gastos: float = Form(0.0),
    fecha_corte: date = Form(...),
):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            obligacion_id = _resolver_obligacion_ph(cur, inmueble_id, obligacion_id)
    finally:
        conn.release()

    resultados, resumen, _ = liquidador.motor_calculo_judicial(
        inmueble_id, tipo_tasa, tasa_fija, honorarios_pct, gastos, fecha_corte,
        autocausar=False, obligacion_id=obligacion_id,
    )
    if not resultados:
        return render_template("liquidador.html", {"request": request, "inmuebles": cargar_inmuebles_ph(), "error": "No hay deudas.", "resultados": None})
    return render_template("liquidador.html", {"request": request, "inmuebles": cargar_inmuebles_ph(), "resultados": resultados, "resumen": resumen, "parametros": {"inmueble_id": inmueble_id, "obligacion_id": obligacion_id, "tipo_tasa": tipo_tasa, "tasa_fija": tasa_fija, "honorarios_pct": honorarios_pct, "gastos": gastos, "fecha_corte": fecha_corte.strftime("%Y-%m-%d")}})


def _parsear_fecha_corte_liquidacion(valor) -> date:
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor or "").strip())
    except (TypeError, ValueError):
        return date.today()


def _float_form_value(valor, default: float = 0.0) -> float:
    if valor is None or str(valor).strip() == "":
        return float(default)
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    return float(texto)


def _guardar_cambios_liquidacion(cur, inmueble_id: int, obligacion_id: int, form_data):
    """Persiste las celdas editables usando la clave única actual de expensas_ph.

    La tabla tiene unicidad por inmueble + concepto + período (no por obligación).
    Por eso primero se actualiza esa clave natural y se fuerza obligation_id al vínculo
    actualmente seleccionado. Así evitamos fallos por una fila histórica con obligación
    distinta y evitamos depender de un UPDATE que pueda terminar en INSERT duplicado.
    """
    cambios = 0
    inserciones = 0
    for key, value in form_data.items():
        if not key.startswith(("ord_", "ext_", "gas_", "abo_")):
            continue
        partes = key.split("_")
        if len(partes) != 3:
            raise ValueError(f"Campo de liquidación inválido: {key}")
        prefijo, y, m = partes
        concepto = {
            "ord": "Expensa Ordinaria",
            "ext": "Cuota Extraordinaria",
            "gas": "Gastos",
            "abo": "Abono",
        }[prefijo]
        anio = int(y)
        mes = int(m)
        valor = _float_form_value(value)

        cur.execute(
            """
            UPDATE expensas_ph
               SET valor_capital = %s,
                   obligation_id = %s
             WHERE inmueble_id = %s
               AND concepto = %s
               AND periodo_anio = %s
               AND periodo_mes = %s
            """,
            (valor, obligacion_id, inmueble_id, concepto, anio, mes),
        )
        if cur.rowcount:
            cambios += cur.rowcount
            continue

        if valor == 0:
            continue

        f_vencimiento = liquidador.fecha_vencimiento_fin_mes(anio, mes).isoformat()
        cur.execute(
            """
            INSERT INTO expensas_ph
                (inmueble_id, obligation_id, concepto, periodo_mes, periodo_anio,
                 valor_capital, fecha_vencimiento, estado)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'En Mora')
            """,
            (inmueble_id, obligacion_id, concepto, mes, anio, valor, f_vencimiento),
        )
        inserciones += 1

    return cambios, inserciones


@app.post("/liquidador/actualizar")
async def actualizar_cuotas(request: Request):
    form_data = await request.form()
    try:
        inmueble_id = int(form_data.get("inmueble_id"))
    except (TypeError, ValueError):
        return render_template(
            "liquidador.html",
            {"request": request, "inmuebles": cargar_inmuebles_ph(),
             "resultados": None, "resumen": {},
             "error": "No se pudo identificar el inmueble de la liquidación."},
            status_code=400,
        )

    obligacion_id_raw = str(form_data.get("obligacion_id") or "").strip()
    obligacion_id = int(obligacion_id_raw) if obligacion_id_raw.isdigit() else None
    tipo_tasa = str(form_data.get("tipo_tasa") or "Superfinanciera")
    tasa_fija = _float_form_value(form_data.get("tasa_fija"), 2.5)
    honorarios_pct = _float_form_value(form_data.get("honorarios_pct"), 23.8)
    gastos = _float_form_value(form_data.get("gastos"), 0.0)
    fecha_corte = _parsear_fecha_corte_liquidacion(form_data.get("fecha_corte"))

    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                obligacion_id = _resolver_obligacion_ph(cur, inmueble_id, obligacion_id)
                cambios, inserciones = _guardar_cambios_liquidacion(
                    cur, inmueble_id, obligacion_id, form_data
                )

        resultados, resumen, _ = liquidador.motor_calculo_judicial(
            inmueble_id,
            tipo_tasa,
            tasa_fija,
            honorarios_pct,
            gastos,
            fecha_corte,
            autocausar=False,
            obligacion_id=obligacion_id,
        )
        lista_inmuebles = cargar_inmuebles_ph()
        return render_template(
            "liquidador.html",
            {
                "request": request,
                "inmuebles": lista_inmuebles,
                "resultados": resultados,
                "resumen": resumen,
                "mensaje": (
                    f"Liquidación actualizada correctamente. "
                    f"{cambios} registro(s) actualizado(s)"
                    + (f" y {inserciones} creado(s)." if inserciones else ".")
                ),
                "parametros": {
                    "inmueble_id": inmueble_id,
                    "obligacion_id": obligacion_id,
                    "tipo_tasa": tipo_tasa,
                    "tasa_fija": tasa_fija,
                    "honorarios_pct": honorarios_pct,
                    "gastos": gastos,
                    "fecha_corte": fecha_corte.strftime("%Y-%m-%d"),
                },
            },
        )
    except Exception as e:
        print(
            f"[LIQUIDADOR][GUARDAR] Error inmueble={inmueble_id} "
            f"obligacion={obligacion_id}: {e!r}",
            flush=True,
        )
        lista_inmuebles = cargar_inmuebles_ph()
        return render_template(
            "liquidador.html",
            {
                "request": request,
                "inmuebles": lista_inmuebles,
                "resultados": None,
                "resumen": {},
                "error": f"No fue posible guardar la liquidación: {e}",
                "parametros": {
                    "inmueble_id": inmueble_id,
                    "obligacion_id": obligacion_id,
                    "tipo_tasa": tipo_tasa,
                    "tasa_fija": tasa_fija,
                    "honorarios_pct": honorarios_pct,
                    "gastos": gastos,
                    "fecha_corte": fecha_corte.strftime("%Y-%m-%d"),
                },
            },
            status_code=400,
        )
    finally:
        conn.release()


@app.post("/liquidador/exportar/pdf")
async def exportar_pdf(
    request: Request,
    inmueble_id: int = Form(...),
    obligacion_id: int | None = Form(None),
    tipo_tasa: str = Form(...),
    tasa_fija: float = Form(2.5),
    honorarios_pct: float = Form(23.8),
    gastos: float = Form(0.0),
    fecha_corte=None,
):
    if isinstance(fecha_corte, str):
        try:
            fecha_corte = datetime.strptime(fecha_corte, "%Y-%m-%d").date()
        except ValueError:
            fecha_corte = date.today()
    if fecha_corte is None:
        fecha_corte = date.today()

    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            obligacion_id = _resolver_obligacion_ph(cur, inmueble_id, obligacion_id)
    finally:
        conn.release()

    resultados, resumen, inm_info = liquidador.motor_calculo_judicial(
        inmueble_id, tipo_tasa, tasa_fija, honorarios_pct, gastos, fecha_corte,
        autocausar=False, obligacion_id=obligacion_id,
    )
    path = exportaciones.generar_pdf_liquidacion(inmueble_id, fecha_corte, resultados, resumen, inm_info)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"Liquidacion_{inmueble_id}_{fecha_corte.isoformat()}.pdf",
    )


@app.post("/liquidador/exportar/excel")
async def exportar_excel(
    request: Request,
    inmueble_id: int = Form(...),
    obligacion_id: int | None = Form(None),
    tipo_tasa: str = Form(...),
    tasa_fija: float = Form(2.5),
    honorarios_pct: float = Form(23.8),
    gastos: float = Form(0.0),
    fecha_corte: date = Form(...),
):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            obligacion_id = _resolver_obligacion_ph(cur, inmueble_id, obligacion_id)
    finally:
        conn.release()

    resultados, resumen, inm_info = liquidador.motor_calculo_judicial(
        inmueble_id, tipo_tasa, tasa_fija, honorarios_pct, gastos, fecha_corte,
        autocausar=False, obligacion_id=obligacion_id,
    )
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Liquidación"
    ws['A1'] = "LIQUIDACIÓN DE CRÉDITO - PROPIEDAD HORIZONTAL"
    ws['A1'].font = Font(bold=True, size=14)
    ws['A2'] = f"FECHA DE GENERACIÓN: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    ws['A3'] = f"DEMANDANTE / CONJUNTO: {inm_info[0]} - {inm_info[1]}"
    ws['A4'] = f"DEUDOR: {inm_info[2]} (CC/NIT: {inm_info[3]})"
    ws['A5'] = f"FECHA DE CORTE: {fecha_corte.strftime('%Y-%m-%d')}"
    headers = ['Período', 'Ordinaria', 'Extraord.', 'Gastos', 'Abonos', 'Cap. Liquidable', 'Días', 'Tasa E.A.', 'Tasa Mensual', 'Interés Mes', 'Int. Acumulado', 'Saldo Final']
    ws.append([])
    ws.append(headers)
    for cell in ws[7]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        cell.alignment = Alignment(horizontal="center")
    row_idx = 8
    for r in resultados:
        ws.cell(row=row_idx, column=1, value=r['desde'][:7])
        ws.cell(row=row_idx, column=2, value=r['ordinarias'])
        ws.cell(row=row_idx, column=3, value=r['extraordinarias'])
        ws.cell(row=row_idx, column=4, value=r['gastos'])
        ws.cell(row=row_idx, column=5, value=r['abonos'])
        ws.cell(row=row_idx, column=7, value=r['dias'])
        ws.cell(row=row_idx, column=8, value=float(r['tasa_ea'].replace('%', '')) / 100.0)
        ws.cell(row=row_idx, column=9, value=f"=(1+H{row_idx})^(1/12)-1")
        if row_idx == 8:
            ws.cell(row=row_idx, column=10, value=f"=ROUND((B{row_idx}+C{row_idx}+D{row_idx})*I{row_idx}*(G{row_idx}/30), 2)")
            ws.cell(row=row_idx, column=11, value=f"=MAX(0, J{row_idx}-E{row_idx})")
            ws.cell(row=row_idx, column=6, value=f"=(B{row_idx}+C{row_idx}+D{row_idx})-MAX(0, E{row_idx}-J{row_idx})")
            ws.cell(row=row_idx, column=12, value=f"=F{row_idx}+K{row_idx}")
        else:
            ws.cell(row=row_idx, column=10, value=f"=ROUND((F{row_idx-1}+B{row_idx}+C{row_idx}+D{row_idx})*I{row_idx}*(G{row_idx}/30), 2)")
            ws.cell(row=row_idx, column=11, value=f"=MAX(0, K{row_idx-1}+J{row_idx}-E{row_idx})")
            ws.cell(row=row_idx, column=6, value=f"=(F{row_idx-1}+B{row_idx}+C{row_idx}+D{row_idx})-MAX(0, E{row_idx}-(K{row_idx-1}+J{row_idx}))")
            ws.cell(row=row_idx, column=12, value=f"=F{row_idx}+K{row_idx}")
        for col in [2,3,4,5,6,10,11,12]:
            ws.cell(row=row_idx, column=col).number_format = '"$"#,##0'
        for col in [8,9]:
            ws.cell(row=row_idx, column=col).number_format = '0.0000%'
        row_idx += 1
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except Exception:
                pass
        ws.column_dimensions[column].width = max_length + 2
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    safe_name = str(inm_info[2] or "Deudor").replace(" ", "_")
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=Liquidacion_{safe_name}.xlsx"},
    )


@app.get("/liquidador/plantilla")
def descargar_plantilla_liquidador():
    datos_ejemplo = {
        "Desde": ["01/01/2025", "01/02/2025"],
        "Hasta": ["31/01/2025", "28/02/2025"],
        "ORDINARIAS": [250000, 250000],
        "EXTRAORDINARIAS": [0, 50000],
    }
    df = pd.DataFrame(datos_ejemplo)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Cuotas")
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=formato_cuotas_ph.xlsx"},
    )


@app.post("/liquidador/carga_masiva")
async def carga_masiva_excel(
    request: Request,
    inmueble_id: int = Form(...),
    obligacion_id: int | None = Form(None),
    tipo_tasa: str = Form(...),
    tasa_fija: float = Form(2.5),
    honorarios_pct: float = Form(23.8),
    gastos: float = Form(0.0),
    fecha_corte: date = Form(...),
    archivo: UploadFile = File(None),
):
    if archivo and archivo.filename:
        try:
            contents = await archivo.read()
            df = pd.read_excel(io.BytesIO(contents))
            df.columns = df.columns.str.strip().str.lower().str.replace('ñ', 'n')
            if 'desde' in df.columns:
                meses_es = {
                    'ene': '01', 'feb': '02', 'mar': '03', 'abr': '04',
                    'may': '05', 'jun': '06', 'jul': '07', 'ago': '08',
                    'sep': '09', 'oct': '10', 'nov': '11', 'dic': '12',
                }

                def parse_spanish_date(d):
                    if pd.isna(d):
                        return None
                    if isinstance(d, (datetime, date)):
                        return d
                    d_str = str(d).lower().strip()
                    for es, num in meses_es.items():
                        d_str = d_str.replace(es, f"-{num}-")
                    try:
                        return pd.to_datetime(d_str, dayfirst=True, errors='coerce')
                    except Exception:
                        return None

                df['desde'] = df['desde'].apply(parse_spanish_date)
                cuotas_procesadas = 0
                conn = db.get_connection()
                try:
                    with conn:
                        with conn.cursor() as cur:
                            obligacion_id = _resolver_obligacion_ph(cur, inmueble_id, obligacion_id)
                            for index, row in df.iterrows():
                                fecha = row['desde']
                                if pd.isna(fecha):
                                    continue
                                y, m = fecha.year, fecha.month
                                ord_val = row.get('ordinarias', row.get('ordinaria', 0))
                                ext_val = row.get('extraordinarias', row.get('extraordinaria', 0))
                                conceptos = {'Expensa Ordinaria': ord_val, 'Cuota Extraordinaria': ext_val}
                                for concepto, valor in conceptos.items():
                                    try:
                                        if pd.isna(valor) or str(valor).strip() == '':
                                            valor_limpio = 0.0
                                        elif isinstance(valor, (int, float)):
                                            valor_limpio = float(valor)
                                        else:
                                            v_str = str(valor).replace('$', '').strip()
                                            if '.' in v_str and ',' in v_str:
                                                v_str = v_str.replace('.', '').replace(',', '.')
                                            elif ',' in v_str:
                                                v_str = v_str.replace(',', '.')
                                            valor_limpio = float(v_str)
                                    except Exception:
                                        valor_limpio = 0.0
                                    if valor_limpio > 0:
                                        cur.execute("""
                                            UPDATE expensas_ph
                                            SET valor_capital = %s
                                            WHERE inmueble_id = %s
                                              AND obligation_id = %s
                                              AND concepto = %s
                                              AND periodo_anio = %s AND periodo_mes = %s
                                        """, (valor_limpio, inmueble_id, obligacion_id, concepto, y, m))
                                        if cur.rowcount == 0:
                                            f_vencimiento = liquidador.fecha_vencimiento_fin_mes(y, m).isoformat()
                                            cur.execute("""
                                                INSERT INTO expensas_ph
                                                    (inmueble_id, obligation_id, concepto, periodo_mes, periodo_anio,
                                                     valor_capital, fecha_vencimiento, estado)
                                                VALUES (%s, %s, %s, %s, %s, %s, %s, 'En Mora')
                                            """, (inmueble_id, obligacion_id, concepto, m, y, valor_limpio, f_vencimiento))
                                            cuotas_procesadas += 1
                finally:
                    conn.release()
        except Exception as e:
            print(f"[LIQUIDADOR] Error procesando carga masiva: {e}", flush=True)

    resultados, resumen, _ = liquidador.motor_calculo_judicial(
        inmueble_id, tipo_tasa, tasa_fija, honorarios_pct, gastos, fecha_corte,
        autocausar=False, obligacion_id=obligacion_id,
    )
    lista_inmuebles = cargar_inmuebles_ph()
    return render_template("liquidador.html", {"request": request, "inmuebles": lista_inmuebles, "resultados": resultados, "resumen": resumen, "parametros": {"inmueble_id": inmueble_id, "obligacion_id": obligacion_id, "tipo_tasa": tipo_tasa, "tasa_fija": tasa_fija, "honorarios_pct": honorarios_pct, "gastos": gastos, "fecha_corte": fecha_corte.strftime("%Y-%m-%d")}})
