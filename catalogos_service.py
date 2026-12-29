"""Catálogos maestros del ERP: procedimientos, obligaciones y conjuntos residenciales."""

from __future__ import annotations

from typing import Any


def listar_tipos_proceso(cur, activos: bool = True) -> list[dict]:
    sql = """
        SELECT id, codigo, nombre, tipo_cartera_default,
               requiere_conjunto, requiere_inmueble,
               requiere_juzgado, requiere_documento, fuente_saldo
        FROM tipos_proceso
        WHERE codigo IN ('EJECUTIVO','VERBAL')
    """
    if activos:
        sql += " AND activo=TRUE"
    sql += " ORDER BY CASE codigo WHEN 'EJECUTIVO' THEN 1 WHEN 'VERBAL' THEN 2 ELSE 99 END"
    cur.execute(sql)
    return [dict(r) for r in cur.fetchall()]


def obtener_tipo_proceso(cur, codigo: str) -> dict | None:
    codigo = str(codigo or "").strip().upper()
    if codigo not in {"EJECUTIVO", "VERBAL"}:
        return None
    cur.execute(
        """
        SELECT id, codigo, nombre, tipo_cartera_default,
               requiere_conjunto, requiere_inmueble,
               requiere_juzgado, requiere_documento, fuente_saldo
        FROM tipos_proceso
        WHERE codigo=%s AND activo=TRUE
        LIMIT 1
        """,
        (codigo,),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def listar_tipos_obligacion(cur, activos: bool = True) -> list[dict]:
    sql = """
        SELECT id, codigo, nombre, activo,
               requiere_documento, requiere_conjunto,
               requiere_inmueble, fuente_saldo
        FROM tipos_obligacion
    """
    if activos:
        sql += " WHERE activo=TRUE"
    sql += " ORDER BY id"
    cur.execute(sql)
    return [dict(r) for r in cur.fetchall()]


def obtener_tipo_obligacion(cur, codigo: str) -> dict | None:
    codigo = str(codigo or "").strip().upper()
    if not codigo:
        return None
    cur.execute(
        """
        SELECT id, codigo, nombre, activo,
               requiere_documento, requiere_conjunto,
               requiere_inmueble, fuente_saldo
        FROM tipos_obligacion
        WHERE codigo=%s AND activo=TRUE
        LIMIT 1
        """,
        (codigo,),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def listar_conjuntos(cur, activos: bool = True) -> list[dict]:
    sql = """
        SELECT c.id, c.nombre, c.contacto_id,
               ct.identificacion AS nit, ct.nombre AS persona_juridica,
               ct.telefono, ct.email, ct.direccion, ct.ciudad,
               (
                   SELECT COUNT(*)::int
                   FROM inmuebles_ph i
                   WHERE i.conjunto_id = c.id
               ) AS unidades_count
        FROM conjuntos_residenciales c
        LEFT JOIN contactos ct ON ct.id=c.contacto_id
    """
    if activos:
        sql += " WHERE c.activo=TRUE"
    sql += " ORDER BY c.nombre"
    cur.execute(sql)
    return [dict(r) for r in cur.fetchall()]


def obtener_conjunto(cur, conjunto_id: int) -> dict | None:
    cur.execute(
        """
        SELECT c.id, c.nombre, c.contacto_id,
               ct.identificacion AS nit, ct.nombre AS persona_juridica,
               ct.telefono, ct.email, ct.direccion, ct.ciudad
        FROM conjuntos_residenciales c
        LEFT JOIN contactos ct ON ct.id=c.contacto_id
        WHERE c.id=%s
        LIMIT 1
        """,
        (conjunto_id,),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def listar_unidades_conjunto(cur, conjunto_id: int) -> list[dict[str, Any]]:
    """Unidades `inmuebles_ph` del conjunto, con torre/apto y demandados.

    Reutiliza el enriquecimiento del portal PH (propietarios / partes DEMANDADO).
    """
    import portal_ph_service as ph

    cid = int(conjunto_id)
    if not ph._table_exists(cur, "inmuebles_ph"):
        return []

    cur.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='inmuebles_ph' AND column_name='estado'
        """
    )
    estado_sql = ", COALESCE(i.estado, 'ACTIVO') AS estado" if cur.fetchone() else ", 'ACTIVO' AS estado"
    cur.execute(
        f"""
        SELECT i.id, i.torre_apto, i.conjunto_id,
               c.nombre AS conjunto_nombre
               {estado_sql}
        FROM inmuebles_ph i
        JOIN conjuntos_residenciales c ON c.id = i.conjunto_id
        WHERE i.conjunto_id=%s
        """,
        (cid,),
    )
    filas = [dict(r) for r in cur.fetchall() or []]
    ids = [int(f["id"]) for f in filas]
    dem_map = ph._demandados_por_inmueble(cur, ids)
    cartera_map = ph._cartera_por_inmueble(cur, ids)
    unidades: list[dict[str, Any]] = []
    for f in filas:
        torre = str(f.get("torre_apto") or "").strip()
        dems = dem_map.get(int(f["id"]), [])
        enriched = ph._enriquecer_unidad(
            torre,
            dems,
            cartera_map.get(int(f["id"]), ""),
        )
        enriched.update(
            {
                "inmueble_id": int(f["id"]),
                "conjunto_id": int(f["conjunto_id"]),
                "conjunto_nombre": f.get("conjunto_nombre") or "",
                "estado": f.get("estado") or "ACTIVO",
            }
        )
        unidades.append(enriched)
    unidades.sort(key=lambda u: ph.sort_key_unidad(u.get("torre_apto") or ""))
    return unidades
