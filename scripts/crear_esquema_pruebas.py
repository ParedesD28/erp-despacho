#!/usr/bin/env python3
"""Crea o recrea el esquema de pruebas copiando public, sin modificar public.

Uso:
    DATABASE_URL=... DB_SCHEMA=pruebas_crm python scripts/crear_esquema_pruebas.py

Lee public. Escribe solo en DB_SCHEMA. Al final aplica, únicamente en ese
esquema, las migraciones pendientes de este repositorio.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg2
from psycopg2 import sql

import migrate
import modo_pruebas

_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def _schema() -> str:
    nombre = (os.getenv("DB_SCHEMA") or "pruebas_crm").strip()
    if not _SCHEMA_RE.fullmatch(nombre) or nombre == "public":
        raise SystemExit(f"DB_SCHEMA inválido para pruebas: {nombre!r}")
    return nombre


def _rewrite(texto: str, schema: str) -> str:
    return (texto or "").replace("public.", f"{schema}.")


def _fetchall(cur, query, params=None):
    cur.execute(query, params or ())
    return cur.fetchall()


def _huella_public(cur) -> list[tuple]:
    cur.execute(
        """
        SELECT c.relname, c.reltuples::bigint
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
        ORDER BY c.relname
        """
    )
    tablas = cur.fetchall()
    huella = []
    for nombre, _approx in tablas:
        cur.execute(sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(nombre)))
        huella.append((nombre, int(cur.fetchone()[0])))
    return huella


def crear(dsn: str | None = None) -> str:
    dsn = dsn or os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL no está configurada")
    schema = _schema()
    conn = psycopg2.connect(dsn)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            antes = _huella_public(cur)
            cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

            secuencias = _fetchall(
                cur,
                """
                SELECT c.relname
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'S'
                ORDER BY c.relname
                """,
            )
            for (seq,) in secuencias:
                cur.execute(
                    """
                    SELECT seqstart, seqmin, seqmax, seqincrement, seqcycle, seqcache
                    FROM pg_sequence
                    WHERE seqrelid = %s::regclass
                    """,
                    (f"public.{seq}",),
                )
                start, minv, maxv, inc, cycle, cache = cur.fetchone()
                cur.execute(
                    sql.SQL(
                        "CREATE SEQUENCE {}.{} INCREMENT BY %s MINVALUE %s MAXVALUE %s START WITH %s CACHE %s {cycle}"
                    ).format(sql.Identifier(schema), sql.Identifier(seq), cycle=sql.SQL("CYCLE" if cycle else "NO CYCLE")),
                    (inc, minv, maxv, start, cache),
                )

            tablas = _fetchall(
                cur,
                """
                SELECT c.relname
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'r'
                ORDER BY c.relname
                """,
            )
            for (tabla,) in tablas:
                cur.execute(
                    sql.SQL(
                        "CREATE TABLE {}.{} (LIKE public.{} INCLUDING DEFAULTS INCLUDING CONSTRAINTS INCLUDING INDEXES INCLUDING COMMENTS INCLUDING GENERATED INCLUDING IDENTITY)"
                    ).format(sql.Identifier(schema), sql.Identifier(tabla), sql.Identifier(tabla))
                )

            indices = _fetchall(
                cur,
                """
                SELECT indexname, indexdef
                FROM pg_indexes
                WHERE schemaname = 'public'
                ORDER BY indexname
                """,
            )
            for nombre, definicion in indices:
                cur.execute(
                    "SELECT 1 FROM pg_indexes WHERE schemaname=%s AND indexname=%s",
                    (schema, nombre),
                )
                if cur.fetchone():
                    continue
                cur.execute(_rewrite(definicion, schema).replace(" ON public.", f" ON {schema}."))

            defaults = _fetchall(
                cur,
                """
                SELECT c.relname, a.attname, pg_get_expr(ad.adbin, ad.adrelid)
                FROM pg_attrdef ad
                JOIN pg_class c ON c.oid = ad.adrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ad.adnum
                WHERE n.nspname = %s AND pg_get_expr(ad.adbin, ad.adrelid) LIKE '%%nextval%%'
                """,
                (schema,),
            )
            for tabla, columna, expr in defaults:
                # pg_get_expr omite public. cuando public está en el search_path.
                # El default copiado seguiría avanzando la secuencia real si no se reescribe.
                coincidencia = re.search(r"nextval\('([^']+)'::regclass\)", expr or "")
                if not coincidencia:
                    raise RuntimeError(f"Default de secuencia no reconocido en {tabla}.{columna}: {expr}")
                nombre_seq = coincidencia.group(1).split(".")[-1]
                nuevo = f"nextval('{schema}.{nombre_seq}'::regclass)"
                cur.execute(
                    sql.SQL("ALTER TABLE {}.{} ALTER COLUMN {} SET DEFAULT " + nuevo).format(
                        sql.Identifier(schema),
                        sql.Identifier(tabla),
                        sql.Identifier(columna),
                    )
                )

            for (tabla,) in tablas:
                columnas = _fetchall(
                    cur,
                    """
                    SELECT a.attname
                    FROM pg_attribute a
                    JOIN pg_class c ON c.oid = a.attrelid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relname = %s
                      AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
                    ORDER BY a.attnum
                    """,
                    (tabla,),
                )
                cols = sql.SQL(", ").join(sql.Identifier(nombre) for (nombre,) in columnas)
                cur.execute(
                    sql.SQL("INSERT INTO {}.{} ({}) SELECT {} FROM public.{}").format(
                        sql.Identifier(schema),
                        sql.Identifier(tabla),
                        cols,
                        cols,
                        sql.Identifier(tabla),
                    )
                )

            fks = _fetchall(
                cur,
                """
                SELECT c.relname, con.conname, pg_get_constraintdef(con.oid)
                FROM pg_constraint con
                JOIN pg_class c ON c.oid = con.conrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND con.contype = 'f'
                ORDER BY c.relname, con.conname
                """,
            )
            for tabla, nombre, definicion in fks:
                # pg_get_constraintdef omite el esquema; sin calificar, la FK quedaría apuntando a public.
                calificada = re.sub(
                    r"REFERENCES\s+(?:public\.)?([a-z_][a-z0-9_]*)",
                    rf"REFERENCES {schema}.\1",
                    definicion,
                    flags=re.I,
                )
                cur.execute(
                    sql.SQL("ALTER TABLE {}.{} ADD CONSTRAINT {} " + calificada).format(
                        sql.Identifier(schema),
                        sql.Identifier(tabla),
                        sql.Identifier(nombre),
                    )
                )

            owned = _fetchall(
                cur,
                """
                SELECT seq.relname, tbl.relname, att.attname
                FROM pg_class seq
                JOIN pg_namespace ns ON ns.oid = seq.relnamespace
                JOIN pg_depend d ON d.objid = seq.oid AND d.deptype IN ('a', 'i')
                JOIN pg_class tbl ON tbl.oid = d.refobjid
                JOIN pg_attribute att ON att.attrelid = tbl.oid AND att.attnum = d.refobjsubid
                WHERE ns.nspname = 'public' AND seq.relkind = 'S'
                """,
            )
            for seq, tabla, columna in owned:
                cur.execute(
                    sql.SQL("ALTER SEQUENCE {}.{} OWNED BY {}.{}.{}").format(
                        sql.Identifier(schema),
                        sql.Identifier(seq),
                        sql.Identifier(schema),
                        sql.Identifier(tabla),
                        sql.Identifier(columna),
                    )
                )
                cur.execute(sql.SQL("SELECT COALESCE(MAX({}), 1) FROM {}.{}").format(
                    sql.Identifier(columna),
                    sql.Identifier(schema),
                    sql.Identifier(tabla),
                ))
                maximo = int(cur.fetchone()[0] or 1)
                cur.execute("SELECT setval(%s, %s, true)", (f"{schema}.{seq}", maximo))

            funciones = _fetchall(
                cur,
                """
                SELECT pg_get_functiondef(p.oid)
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'public' AND p.prokind IN ('f', 'p')
                """,
            )
            for (definicion,) in funciones:
                cur.execute(_rewrite(definicion, schema))

            triggers = _fetchall(
                cur,
                """
                SELECT pg_get_triggerdef(t.oid)
                FROM pg_trigger t
                JOIN pg_class c ON c.oid = t.tgrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND NOT t.tgisinternal
                """,
            )
            for (definicion,) in triggers:
                cur.execute(_rewrite(definicion, schema))

            vistas = _fetchall(
                cur,
                """
                SELECT c.relname, pg_get_viewdef(c.oid, true), c.relkind
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind IN ('v', 'm')
                ORDER BY c.relname
                """,
            )
            for nombre, definicion, kind in vistas:
                tipo = "MATERIALIZED VIEW" if kind == "m" else "VIEW"
                cur.execute(
                    sql.SQL("CREATE {} {}.{} AS ").format(
                        sql.SQL(tipo),
                        sql.Identifier(schema),
                        sql.Identifier(nombre),
                    )
                    + sql.SQL(_rewrite(definicion, schema))
                )

            despues = _huella_public(cur)
            if antes != despues:
                raise RuntimeError("public cambió durante la copia; se revierte el esquema de pruebas")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    os.environ["MODO_PRUEBAS"] = "1"
    os.environ["DB_SCHEMA"] = schema
    aplicadas = migrate.apply_pending(log=print)
    print(f"[PRUEBAS] esquema {schema} listo; migraciones aplicadas solo ahí: {aplicadas or 'ninguna'}")
    return schema


if __name__ == "__main__":
    crear()
