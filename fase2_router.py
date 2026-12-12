"""Pantallas de la fase 2: liquidar un título, estado de la unidad y canales."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Form, Request
from psycopg2.extras import RealDictCursor

import catalogos_service
import db
import expedientes_service
import fase2_canales
import fase2_catalogo
import fase2_migracion
import fase2_titulo
import fase2_unidades
import main

router = APIRouter()


def _plantilla(nombre: str, context: dict, status_code: int = 200):
    return main.render_template(nombre, context, status_code)


@router.get("/expedientes/revision-tramite")
def revision_tramite(request: Request):
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT p.radicado_interno, p.naturaleza,
                       p.tipo_tramite_codigo, p.calidad,
                       tob.codigo AS tipo_obligacion,
                       o.fuente_saldo
                FROM procesos p
                LEFT JOIN proceso_obligaciones po
                  ON po.radicado_interno = p.radicado_interno AND po.es_principal
                LEFT JOIN obligaciones o ON o.id = po.obligacion_id
                LEFT JOIN tipos_obligacion tob ON tob.id = o.tipo_obligacion_id
                ORDER BY p.radicado_interno
                """
            )
            filas = []
            for row in cur.fetchall():
                propuesta = fase2_migracion.clasificar_existente(
                    naturaleza=row.get("naturaleza") or "",
                    tipo_obligacion=row.get("tipo_obligacion") or "",
                    fuente_saldo=row.get("fuente_saldo") or "",
                )
                propuesta["radicado"] = row["radicado_interno"]
                propuesta["ya_tipo"] = row.get("tipo_tramite_codigo") or ""
                propuesta["ya_calidad"] = row.get("calidad") or ""
                propuesta["tipo_nombre"] = fase2_catalogo.nombre_tipo(propuesta.get("tipo"))
                propuesta["ya_tipo_nombre"] = fase2_catalogo.nombre_tipo(propuesta["ya_tipo"])
                propuesta["calidad_nombre"] = fase2_catalogo.ETIQUETA_CALIDAD.get(
                    propuesta.get("calidad") or "", propuesta.get("calidad") or ""
                )
                filas.append(propuesta)
        contexto = fase2_catalogo.contexto_tramite()
        return _plantilla(
            "revision_tramite.html",
            {"request": request, "filas": filas, **contexto},
        )
    finally:
        conn.release()


@router.post("/expedientes/revision-tramite/aplicar")
def aplicar_tramite_claro(request: Request):
    conn = db.get_connection()
    aplicados = 0
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT p.radicado_interno, p.naturaleza, p.tipo_tramite_codigo,
                           tob.codigo AS tipo_obligacion, o.fuente_saldo
                    FROM procesos p
                    LEFT JOIN proceso_obligaciones po
                      ON po.radicado_interno = p.radicado_interno AND po.es_principal
                    LEFT JOIN obligaciones o ON o.id = po.obligacion_id
                    LEFT JOIN tipos_obligacion tob ON tob.id = o.tipo_obligacion_id
                    WHERE p.tipo_tramite_codigo IS NULL
                    """
                )
                for row in cur.fetchall():
                    propuesta = fase2_migracion.clasificar_existente(
                        naturaleza=row.get("naturaleza") or "",
                        tipo_obligacion=row.get("tipo_obligacion") or "",
                        fuente_saldo=row.get("fuente_saldo") or "",
                    )
                    if not propuesta["auto"]:
                        continue
                    cur.execute(
                        """
                        UPDATE procesos
                        SET tipo_tramite_codigo=%s,
                            tipo_tramite_motivo=%s,
                            calidad=%s,
                            calidad_motivo=%s
                        WHERE radicado_interno=%s
                          AND tipo_tramite_codigo IS NULL
                        """,
                        (
                            propuesta["tipo"],
                            propuesta["motivo"],
                            propuesta["calidad"],
                            propuesta["calidad_motivo"],
                            row["radicado_interno"],
                        ),
                    )
                    aplicados += cur.rowcount or 0
    finally:
        conn.release()
    return main._redirect("/expedientes/revision-tramite", mensaje=f"Aplicados {aplicados}")


def _validar_naturaleza_guardada(*, naturaleza: str, tipo_cartera: str, tiene_obligacion: bool) -> None:
    cartera = str(tipo_cartera or "").strip().upper()
    if naturaleza == "VERBAL" and cartera == "PREJURIDICO":
        raise ValueError("Un proceso VERBAL no puede quedar PREJURÍDICO")
    if naturaleza == "EJECUTIVO" and not tiene_obligacion:
        raise ValueError(
            "Un proceso ejecutivo debe tener al menos una obligación financiera vinculada"
        )
    if naturaleza == "VERBAL" and tiene_obligacion:
        raise ValueError(
            "No se puede convertir a VERBAL un proceso que ya tiene obligaciones financieras vinculadas"
        )


@router.post("/expedientes/revision-tramite/guardar")
def guardar_tramite_caso(
    request: Request,
    radicado: str = Form(...),
    tipo_tramite_codigo: str = Form(""),
    calidad: str = Form(""),
):
    """Ajusta un expediente antes de aplicar los casos claros."""
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cols = expedientes_service._cols(cur, "procesos")
                if "tipo_tramite_codigo" not in cols or "calidad" not in cols:
                    raise ValueError("Falta aplicar la migración del tipo de trámite.")
                cur.execute(
                    """
                    SELECT p.radicado_interno, p.naturaleza, p.tipo_cartera,
                           tob.codigo AS tipo_obligacion,
                           EXISTS (
                               SELECT 1 FROM proceso_obligaciones po
                               WHERE po.radicado_interno = p.radicado_interno
                           ) AS tiene_obligacion
                    FROM procesos p
                    LEFT JOIN proceso_obligaciones po
                      ON po.radicado_interno = p.radicado_interno AND po.es_principal
                    LEFT JOIN obligaciones o ON o.id = po.obligacion_id
                    LEFT JOIN tipos_obligacion tob ON tob.id = o.tipo_obligacion_id
                    WHERE p.radicado_interno = %s
                    LIMIT 1
                    """,
                    (str(radicado or "").strip(),),
                )
                row = cur.fetchone()
                if not row:
                    raise ValueError("No se encontró el expediente.")
                clasif = fase2_catalogo.preparar_clasificacion(
                    tipo_tramite_codigo=tipo_tramite_codigo,
                    calidad=calidad,
                    naturaleza=row.get("naturaleza") or "",
                    tipo_obligacion_codigo=row.get("tipo_obligacion") or "",
                    exigir_tramite=True,
                )
                _validar_naturaleza_guardada(
                    naturaleza=clasif["naturaleza"],
                    tipo_cartera=row.get("tipo_cartera") or "",
                    tiene_obligacion=bool(row.get("tiene_obligacion")),
                )
                tipo_proceso = catalogos_service.obtener_tipo_proceso(cur, clasif["naturaleza"])
                if not tipo_proceso:
                    raise ValueError("El procedimiento derivado no está configurado.")
                campos = {
                    "tipo_tramite_codigo": clasif["tipo_tramite_codigo"],
                    "tipo_tramite_motivo": clasif["tipo_tramite_motivo"],
                    "calidad": clasif["calidad"],
                    "calidad_motivo": clasif["calidad_motivo"],
                    "naturaleza": clasif["naturaleza"],
                    "tipo_proceso_id": tipo_proceso["id"],
                }
                usar = [c for c in campos if c in cols]
                cur.execute(
                    f"UPDATE procesos SET {', '.join(f'{c}=%s' for c in usar)} WHERE radicado_interno=%s",
                    [campos[c] for c in usar] + [row["radicado_interno"]],
                )
    except ValueError as exc:
        return main._redirect("/expedientes/revision-tramite", error=str(exc))
    finally:
        conn.release()
    return main._redirect(
        "/expedientes/revision-tramite",
        mensaje="Caso actualizado. El procedimiento quedó alineado con el tipo.",
    )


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
