"""Títulos: tope de usura, imputación del 1653 y sin interés sobre interés.

También fija el resultado del liquidador de cuotas para que no cambie.
"""
from __future__ import annotations

import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ERP_SESSION_SECRET", "ci-dummy-secret-not-used-in-production-000000")

from fase2_titulo import liquidar_titulo, tasa_topada
import liquidador


class TituloTests(unittest.TestCase):
    def test_la_usura_baja_la_tasa_pactada(self):
        self.assertEqual(tasa_topada(0.50, [0.30, 0.36]), 0.30)
        resultado = liquidar_titulo(
            1_000_000,
            date(2026, 1, 1),
            0.50,
            date(2026, 1, 31),
            usura_por_mes={(2026, 1): [0.30, 0.36]},
        )
        self.assertEqual(resultado["filas"][0]["tasa_ea"], 0.30)
        self.assertGreater(resultado["intereses"], 0)

    def test_el_abono_paga_interes_y_luego_capital(self):
        resultado = liquidar_titulo(
            1_000_000,
            date(2026, 1, 1),
            0.12,
            date(2026, 1, 31),
            abonos=[{"fecha": date(2026, 1, 31), "valor": 50_000}],
        )
        abono = resultado["filas"][0]["abonos"][0]
        self.assertGreater(abono["a_intereses"], 0)
        self.assertEqual(round(abono["a_intereses"] + abono["a_capital"], 2), 50_000)
        self.assertLess(resultado["capital"], 1_000_000)

    def test_el_interes_no_entra_al_capital(self):
        uno = liquidar_titulo(1_000_000, date(2026, 1, 1), 0.12, date(2026, 1, 31))
        dos = liquidar_titulo(1_000_000, date(2026, 1, 1), 0.12, date(2026, 2, 28))
        self.assertEqual(dos["filas"][1]["capital"], 1_000_000)
        interes_si_capitalizara = uno["intereses"]
        self.assertNotEqual(dos["filas"][1]["interes_causado"], round(
            (1_000_000 + interes_si_capitalizara) * ((1.12) ** (1 / 12) - 1) * (28 / 30), 2
        ))


class LiquidadorPhNoCambiaTests(unittest.TestCase):
    def test_un_mes_con_tasa_fija_queda_igual(self):
        class Conn:
            def cursor(self):
                return self

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, *args, **kwargs):
                return None

            def fetchone(self):
                return ("Conjunto Ejemplo", "1-101", "Ana Torres", "1094")

            def release(self):
                return None

        frame = pd.DataFrame([
            {"concepto": "Expensa Ordinaria", "periodo_mes": 1, "periodo_anio": 2026, "valor_capital": 100000.0},
        ])
        with patch.object(liquidador.db, "get_connection", return_value=Conn()), patch.object(
            liquidador.pd, "read_sql_query", return_value=frame
        ):
            filas, resumen, info = liquidador.motor_calculo_judicial(
                1, "Tasa Fija", 12, 10, 0, date(2026, 1, 31), autocausar=False
            )
        self.assertEqual(info[0], "Conjunto Ejemplo")
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["periodo"], "2026-01")
        self.assertEqual(filas[0]["ordinarias"], 100000.0)
        self.assertEqual(filas[0]["dias"], 31)
        self.assertAlmostEqual(resumen["capital"], 100000.0, places=2)
        self.assertAlmostEqual(resumen["intereses"], 980.51, places=2)
        self.assertAlmostEqual(resumen["honorarios"], 10098.05, places=2)
        self.assertAlmostEqual(resumen["gran_total"], 111078.56, places=2)
