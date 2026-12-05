"""Suspensiones y las dos reglas del artículo 317."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ERP_SESSION_SECRET", "ci-dummy-secret-not-used-in-production-000000")

import fase2_reloj as reloj


class SuspensionTests(unittest.TestCase):
    def test_cierre_nacional_no_es_habil(self):
        # 2026-03-02 es lunes y no es festivo ni receso.
        dia = date(2026, 3, 2)
        self.assertTrue(reloj.es_habil(dia))
        cierre = [{"desde": dia, "hasta": dia, "alcance": "NACIONAL"}]
        self.assertFalse(reloj.es_habil(dia, cierre))

    def test_cierre_de_juzgado_no_afecta_a_otro(self):
        dia = date(2026, 3, 2)
        cierre = [{"desde": dia, "hasta": dia, "alcance": "JUZGADO", "juzgado": "Juzgado 1 Civil"}]
        self.assertFalse(reloj.es_habil(dia, cierre, "juzgado 1 civil"))
        self.assertTrue(reloj.es_habil(dia, cierre, "Juzgado 2 Civil"))


class DesistimientoTests(unittest.TestCase):
    def test_numeral_1_son_30_habiles(self):
        # Notificado un viernes 2026-03-06. El conteo empieza el lunes 9.
        fin = reloj.fin_requerimiento_317(date(2026, 3, 6))
        self.assertIsNotNone(fin)
        habiles = 0
        actual = date(2026, 3, 6)
        while actual < fin:
            actual = actual.fromordinal(actual.toordinal() + 1)
            if reloj.es_habil(actual):
                habiles += 1
        self.assertEqual(habiles, 30)
        self.assertTrue(reloj.es_habil(fin))

    def test_numeral_2_un_ano_o_dos_y_salta_inhabil(self):
        ultima = date(2026, 3, 6)
        un_ano = reloj.fin_inactividad_317(ultima, con_sentencia=False)
        dos = reloj.fin_inactividad_317(ultima, con_sentencia=True)
        self.assertEqual(un_ano, date(2027, 3, 8))  # 7 mar 2027 es domingo
        self.assertEqual(dos, date(2028, 3, 7))
        self.assertTrue(reloj.es_habil(un_ano))

    def test_no_impulsa_no_reinicia_y_el_aviso_cambia_de_lado(self):
        self.assertFalse(reloj.actuacion_reinicia_inactividad(True))
        self.assertTrue(reloj.actuacion_reinicia_inactividad(False))
        riesgo = reloj.alerta_317(1, "DEMANDANTE_EJECUTANTE")
        oportunidad = reloj.alerta_317(1, "DEMANDADO_EJECUTADO")
        self.assertEqual(riesgo["tono"], "riesgo")
        self.assertEqual(oportunidad["tono"], "oportunidad")
