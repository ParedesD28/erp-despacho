"""La ficha del CRM debe leer el saldo guardado del mes, no recalcularlo en cada apertura.

Falla detectada el 30-12-2026: saldos_guardados consultaba crm_liquidacion_mes y
luego llamaba huellas_liquidacion sobre el mismo cursor antes de leer el resultado.
La lectura devolvía las filas de la última consulta de huellas (recaudos_contabilidad,
vacía) y todas las cuentas parecían no tener saldo guardado.
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import crm_service  # noqa: E402


class CursorFalso:
    """Cursor mínimo: cada execute reemplaza el resultado pendiente, como psycopg2."""

    def __init__(self, cache):
        self.cache = cache
        self.pendiente = []
        self.consultas = []

    def execute(self, sql, params=None):
        self.consultas.append(sql)
        if "FROM crm_liquidacion_mes" in sql and "SELECT obligacion_id, saldo, huella" in sql:
            ids = set(params[2])
            self.pendiente = [dict(f) for f in self.cache if f["obligacion_id"] in ids]
        else:
            self.pendiente = []

    def fetchall(self):
        filas, self.pendiente = self.pendiente, []
        return filas

    def fetchone(self):
        return None


class CacheFichaTests(unittest.TestCase):
    def setUp(self):
        self.originales = {
            n: getattr(crm_service, n)
            for n in ("_table_exists", "huellas_liquidacion", "_calcular_saldo_mes", "_persistir_liquidaciones")
        }
        self.calculos = []
        self.persistidos = []
        crm_service._table_exists = lambda cur, t: True
        crm_service._persistir_liquidaciones = lambda filas: self.persistidos.extend(filas)

        def calcular(oid):
            self.calculos.append(oid)
            return 999.0

        crm_service._calcular_saldo_mes = calcular

    def tearDown(self):
        for n, f in self.originales.items():
            setattr(crm_service, n, f)

    def _huellas(self, mapa):
        def huellas(cur, ids):
            # Igual que la real: ejecuta consultas en el mismo cursor.
            cur.execute("SELECT ... FROM recaudos_contabilidad WHERE obligacion_id = ANY(%s)", (ids,))
            cur.fetchall()
            return {int(i): mapa.get(int(i), "") for i in ids}

        crm_service.huellas_liquidacion = huellas

    def test_ficha_usa_saldo_guardado_si_la_huella_coincide(self):
        cache = [{"obligacion_id": 7, "saldo": 1234.5, "huella": "e:3:100:0|m:0:0|r:0:0:0"}]
        self._huellas({7: "e:3:100:0|m:0:0|r:0:0:0"})
        saldo = crm_service.saldos_guardados(CursorFalso(cache), [7])
        self.assertEqual(saldo, {7: 1234.5})
        self.assertEqual(self.calculos, [], "no debe recalcular una cuenta con saldo guardado vigente")
        self.assertEqual(self.persistidos, [])

    def test_recalcula_solo_si_cambiaron_los_movimientos(self):
        cache = [{"obligacion_id": 7, "saldo": 1234.5, "huella": "e:3:100:0|m:0:0|r:0:0:0"}]
        self._huellas({7: "e:4:150:0|m:0:0|r:0:0:0"})
        saldo = crm_service.saldos_guardados(CursorFalso(cache), [7])
        self.assertEqual(self.calculos, [7])
        self.assertEqual(saldo, {7: 999.0})

    def test_recalcula_si_no_hay_fila_guardada(self):
        self._huellas({8: "e:1:10:0|m:0:0|r:0:0:0"})
        crm_service.saldos_guardados(CursorFalso([]), [8])
        self.assertEqual(self.calculos, [8])


@unittest.skipUnless(
    os.environ.get("TEST_DATABASE_URL"),
    "requiere TEST_DATABASE_URL con una copia local (nunca producción)",
)
class CacheFichaBaseLocalTests(unittest.TestCase):
    """Contra una copia local: abrir fichas no recalcula ni cambia saldos guardados."""

    def test_abrir_fichas_no_recalcula_ni_cambia_saldos(self):
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        import db
        from psycopg2.extras import RealDictCursor

        # db lee DATABASE_URL al importarse. En CI solo existe TEST_DATABASE_URL,
        # y otros tests ya importaron db sin esa variable.
        db._DSN = os.environ["DATABASE_URL"]

        conn = db.get_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT obligacion_id, saldo, huella, calculado_en FROM crm_liquidacion_mes ORDER BY obligacion_id")
                antes = [dict(r) for r in cur.fetchall()]
                cur.execute(crm_service._sql_cuentas_base(cur) + " ORDER BY p.radicado_interno DESC")
                rads = [str(r["radicado_interno"]) for r in cur.fetchall()][:15]
            conn.rollback()
            calculos = []
            original = crm_service._calcular_saldo_mes
            crm_service._calcular_saldo_mes = lambda oid: calculos.append(oid) or original(oid)
            try:
                for rad in rads:
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        crm_service.cargar_cuenta(cur, rad)
                    conn.rollback()
            finally:
                crm_service._calcular_saldo_mes = original
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT obligacion_id, saldo, huella, calculado_en FROM crm_liquidacion_mes ORDER BY obligacion_id")
                despues = [dict(r) for r in cur.fetchall()]
            conn.rollback()
        finally:
            conn.release()
        self.assertEqual(calculos, [])
        self.assertEqual(
            [(r["obligacion_id"], r["saldo"]) for r in antes],
            [(r["obligacion_id"], r["saldo"]) for r in despues],
        )


if __name__ == "__main__":
    unittest.main()
