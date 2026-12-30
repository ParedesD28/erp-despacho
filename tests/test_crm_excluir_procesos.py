"""Procesos marcados con excluir_crm no aparecen en el CRM."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

import crm_service
import schema_preflight

TEST_DSN = os.getenv("TEST_DATABASE_URL")
MIGRACION = ROOT / "migrations" / "20261230_procesos_excluir_crm.sql"


class _CursorColumnas:
    def __init__(self, existe: bool):
        self.existe = existe
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append((" ".join(str(sql).split()), params))

    def fetchone(self):
        return (1,) if self.existe else None


class CrmExcluirProcesosFuenteTests(unittest.TestCase):
    def test_migracion_agrega_columna_y_marca_los_dos_radicados(self):
        sql = MIGRACION.read_text(encoding="utf-8")
        self.assertIn("ADD COLUMN IF NOT EXISTS excluir_crm BOOLEAN NOT NULL DEFAULT FALSE", sql)
        self.assertIn("EXP-0006", sql)
        self.assertIn("EXP-0089", sql)
        self.assertNotRegex(sql, r"(?im)^\s*(BEGIN|COMMIT|ROLLBACK)\s*;")

    def test_preflight_exige_excluir_crm(self):
        self.assertIn("excluir_crm", schema_preflight.REQUIRED_COLUMNS["procesos"])

    def test_sql_base_filtra_cuando_existe_la_columna(self):
        crm_service._COLUMNAS_PRESENTES.clear()
        cur = _CursorColumnas(True)
        with patch.object(crm_service, "_table_exists", return_value=False):
            sql = crm_service._sql_cuentas_base(cur)
        self.assertIn("COALESCE(p.excluir_crm, FALSE) = FALSE", sql)
        self.assertIn("UPPER(COALESCE(p.estado,'ACTIVO')) <> 'INACTIVO'", sql)

    def test_sql_base_tolera_columna_ausente(self):
        crm_service._COLUMNAS_PRESENTES.clear()
        cur = _CursorColumnas(False)
        with patch.object(crm_service, "_table_exists", return_value=False):
            sql = crm_service._sql_cuentas_base(cur)
        self.assertNotIn("excluir_crm", sql)

    def test_sql_base_sin_cursor_no_exige_la_columna(self):
        sql = crm_service._sql_cuentas_base(None)
        self.assertNotIn("excluir_crm", sql)

    def test_backfill_y_ficha_usan_el_filtro(self):
        fuente = (ROOT / "crm_service.py").read_text(encoding="utf-8")
        self.assertIn("def backfill_liquidaciones_pendientes", fuente)
        self.assertIn("COALESCE(p.excluir_crm, FALSE) = TRUE", fuente)
        self.assertIn("cur.execute(_sql_cuentas_base(cur) + \" AND p.radicado_interno=%s LIMIT 1\"", fuente)
        main_py = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("cuenta = crm_service.cargar_cuenta(cur, radicado_interno)", main_py)
        self.assertIn("if cuenta:", main_py)

    def test_casilla_admin_en_ficha_del_expediente(self):
        html = (ROOT / "templates" / "detalle_expediente_v4.html").read_text(encoding="utf-8")
        self.assertIn("Excluir del CRM", html)
        self.assertIn("/expediente/excluir-crm", html)
        self.assertIn("perfil_exp == 'ADMIN'", html)
        main_py = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn('@app.post("/expediente/excluir-crm"', main_py)
        self.assertIn("PERFIL_ADMIN", main_py)
        self.assertIn("Solo el administrador puede excluir un proceso del CRM", main_py)


@unittest.skipUnless(TEST_DSN, "TEST_DATABASE_URL no configurada")
class CrmExcluirProcesosDbTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2

        cls.conn = psycopg2.connect(TEST_DSN)
        cls.conn.autocommit = True

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def setUp(self):
        crm_service._COLUMNAS_PRESENTES.clear()
        crm_service._TABLAS_PRESENTES.clear()

    def test_columna_existe_tras_migraciones_y_el_sql_filtra(self):
        from psycopg2.extras import RealDictCursor

        cur = self.conn.cursor(cursor_factory=RealDictCursor)
        self.assertTrue(crm_service._column_exists(cur, "procesos", "excluir_crm"))
        sql = crm_service._sql_cuentas_base(cur)
        self.assertIn("COALESCE(p.excluir_crm, FALSE) = FALSE", sql)

    def test_migracion_es_idempotente_sobre_los_radicados_semilla(self):
        cur = self.conn.cursor()
        cur.execute("SELECT id FROM tipos_proceso WHERE codigo='VERBAL' LIMIT 1")
        verbal = cur.fetchone()
        cur.execute("SELECT id FROM tipos_proceso WHERE codigo='EJECUTIVO' LIMIT 1")
        ejecutivo = cur.fetchone()
        if not verbal or not ejecutivo:
            self.skipTest("catálogo de tipos_proceso incompleto")
        cur.execute("DELETE FROM procesos WHERE radicado_interno IN ('EXP-0006','EXP-0089','EXP-CRM-OK')")
        cur.execute(
            """
            INSERT INTO procesos (radicado_interno, naturaleza, tipo_cartera, tipo_proceso_id, estado)
            VALUES
              ('EXP-0006', 'VERBAL', 'JURIDICO', %s, 'ACTIVO'),
              ('EXP-0089', 'EJECUTIVO', 'JURIDICO', %s, 'ACTIVO'),
              ('EXP-CRM-OK', 'EJECUTIVO', 'JURIDICO', %s, 'ACTIVO')
            """,
            (verbal[0], ejecutivo[0], ejecutivo[0]),
        )
        sql = MIGRACION.read_text(encoding="utf-8")
        cur.execute(sql)
        cur.execute(sql)
        cur.execute(
            """
            SELECT radicado_interno, excluir_crm
            FROM procesos
            WHERE radicado_interno IN ('EXP-0006','EXP-0089','EXP-CRM-OK')
            ORDER BY radicado_interno
            """
        )
        filas = {r[0]: r[1] for r in cur.fetchall()}
        self.assertTrue(filas["EXP-0006"])
        self.assertTrue(filas["EXP-0089"])
        self.assertFalse(filas["EXP-CRM-OK"])
        cur.execute("DELETE FROM procesos WHERE radicado_interno IN ('EXP-0006','EXP-0089','EXP-CRM-OK')")

    def test_lista_y_ficha_omiten_procesos_excluidos(self):
        from psycopg2.extras import RealDictCursor

        cur = self.conn.cursor()
        cur.execute("SELECT id FROM tipos_proceso WHERE codigo='VERBAL' LIMIT 1")
        verbal = cur.fetchone()
        cur.execute("SELECT id FROM tipos_proceso WHERE codigo='EJECUTIVO' LIMIT 1")
        ejecutivo = cur.fetchone()
        if not verbal or not ejecutivo:
            self.skipTest("catálogo de tipos_proceso incompleto")
        cur.execute("DELETE FROM procesos WHERE radicado_interno IN ('EXP-0006','EXP-0089','EXP-CRM-OK')")
        cur.execute(
            """
            INSERT INTO procesos (radicado_interno, naturaleza, tipo_cartera, tipo_proceso_id, estado, excluir_crm)
            VALUES
              ('EXP-0006', 'VERBAL', 'JURIDICO', %s, 'ACTIVO', TRUE),
              ('EXP-0089', 'EJECUTIVO', 'JURIDICO', %s, 'ACTIVO', TRUE),
              ('EXP-CRM-OK', 'EJECUTIVO', 'JURIDICO', %s, 'ACTIVO', FALSE)
            """,
            (verbal[0], ejecutivo[0], ejecutivo[0]),
        )
        dict_cur = self.conn.cursor(cursor_factory=RealDictCursor)
        listado = crm_service.listar_cuentas(dict_cur, estado="todas", vista="todas")
        radicados = {c["radicado_interno"] for c in listado["cuentas"]}
        radicados.update(c["radicado_interno"] for c in listado.get("otras") or [])
        self.assertIn("EXP-CRM-OK", radicados)
        self.assertNotIn("EXP-0006", radicados)
        self.assertNotIn("EXP-0089", radicados)
        self.assertIsNone(crm_service.cargar_cuenta(dict_cur, "EXP-0006"))
        self.assertIsNone(crm_service.cargar_cuenta(dict_cur, "EXP-0089"))
        self.assertIsNotNone(crm_service.cargar_cuenta(dict_cur, "EXP-CRM-OK"))
        self.assertGreaterEqual(listado["conteos"]["todas"], 1)
        cur.execute("DELETE FROM procesos WHERE radicado_interno IN ('EXP-0006','EXP-0089','EXP-CRM-OK')")


if __name__ == "__main__":
    unittest.main()
