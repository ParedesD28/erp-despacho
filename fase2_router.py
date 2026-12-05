"""Pantallas de la fase 2: liquidar un título, estado de la unidad y canales."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Form, Request
from psycopg2.extras import RealDictCursor

import db
import fase2_canales
import fase2_titulo
import fase2_unidades
import main

router = APIRouter()


def _plantilla(nombre: str, context: dict, status_code: int = 200):
    return main.render_template(nombre, context, status_code)


@router.get("/liquidador/titulo")
def ver_liquidador_titulo(request: Request):
    return _plantilla("liquidador_titulo.html", {"request": request, "resultado": None, "error": None})


@router.post("/liquidador/titulo")
def calcular_liquidador_titulo(
    request: Request,
    capital: float = Form(...),
    fecha_exigibilidad: date = Form(...),
    tasa_ea: float = Form(...),
    fecha_corte: date = Form(...),
    usura_ea: float = Form(0),
    abono_fecha: str = Form(""),
    abono_valor: float = Form(0),
):
    abonos = []
    if abono_fecha and abono_valor:
        abonos.append({"fecha": abono_fecha, "valor": abono_valor})
    usura = {(fecha_exigibilidad.year, fecha_exigibilidad.month): usura_ea} if usura_ea else {}
    try:
        # La pantalla pide la tasa en porcentaje (30 = 30 % EA).
        resultado = fase2_titulo.liquidar_titulo(
            capital,
            fecha_exigibilidad,
            float(tasa_ea) / 100.0,
            fecha_corte,
            abonos,
            {k: v / 100.0 for k, v in usura.items()} if usura else {},
        )
        error = None
    except ValueError as exc:
        resultado = None
        error = str(exc)
    return _plantilla(
        "liquidador_titulo.html",
        {"request": request, "resultado": resultado, "error": error},
    )


@router.post("/conjuntos/unidad/estado")
def cambiar_estado_unidad(
    request: Request,
    inmueble_id: int = Form(...),
    conjunto_id: int = Form(...),
    accion: str = Form(...),
    motivo: str = Form(""),
):
    activar = str(accion or "").upper() == "ACTIVAR"
    error = fase2_unidades.validar_motivo(motivo, activar=activar)
    if error:
        return main._redirect(f"/conjuntos?id={conjunto_id}", error=error)
    usuario = str(getattr(request.state, "user_nombre", "") or getattr(request.state, "user_id", "") or "")
    conn = db.get_connection()
    aviso = ""
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT 1
                    FROM procesos
                    WHERE inmueble_id=%s
                      AND UPPER(COALESCE(estado, 'ACTIVO')) <> 'INACTIVO'
                    LIMIT 1
                    """,
                    (inmueble_id,),
                )
                efecto = fase2_unidades.resultado_inactivacion(tiene_proceso_activo=cur.fetchone() is not None)
                aviso = efecto["aviso"]
                cur.execute(
                    "UPDATE inmuebles_ph SET estado=%s WHERE id=%s",
                    ("ACTIVO" if activar else "INACTIVO", inmueble_id),
                )
                cur.execute(
                    """
                    INSERT INTO inmueble_estados (inmueble_id, accion, motivo, usuario)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (inmueble_id, "ACTIVAR" if activar else "INACTIVAR", motivo.strip(), usuario),
                )
    finally:
        conn.release()
    return main._redirect(
        f"/conjuntos?id={conjunto_id}",
        mensaje=(aviso or "Unidad actualizada"),
    )


@router.post("/contactos/canal")
def agregar_canal(
    request: Request,
    contacto_id: int = Form(...),
    tipo: str = Form(...),
    valor: str = Form(...),
    fuente: str = Form(""),
    buscar: str = Form(""),
):
    tipo_n = "EMAIL" if str(tipo).upper() == "EMAIL" else "TELEFONO"
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO contacto_canales
                        (contacto_id, tipo, valor, es_principal, fuente, fecha_reporte, veces_reportado)
                    VALUES (%s, %s, %s, FALSE, %s, CURRENT_DATE, 1)
                    """,
                    (contacto_id, tipo_n, valor.strip(), (fuente or "Manual").strip()),
                )
    finally:
        conn.release()
    return main._redirect(f"/contactos?buscar_cedula={buscar or contacto_id}", mensaje="Canal agregado")
