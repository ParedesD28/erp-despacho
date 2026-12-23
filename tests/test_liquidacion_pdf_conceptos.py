"""El PDF de liquidación debe nombrar cada concepto en la columna de dinero."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ERP_SESSION_SECRET", "ci-dummy-secret-not-used-in-production-000000")

import exportaciones
import liquidador


INM = ("Conjunto Demo", "1-403", "DEUDOR DEMO", "10012978")


def _texto_pdf(path: str) -> str:
    reader = PdfReader(path)
    return "\n".join((page.extract_text() or "") for page in reader.pages)


class _Conn:
    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, *args, **kwargs):
        return None

    def fetchone(self):
        return INM

    def release(self):
        return None


class LiquidadorConceptosTests(unittest.TestCase):
    def test_motor_entrega_nombre_y_monto_de_cada_concepto(self):
        frame = pd.DataFrame([
            {"concepto": "Expensa Ordinaria", "periodo_mes": 5, "periodo_anio": 2026, "valor_capital": 193700.0},
            {"concepto": "Cuota Extraordinaria", "periodo_mes": 5, "periodo_anio": 2026, "valor_capital": 268850.0},
            {"concepto": "Sanción asamblea", "periodo_mes": 5, "periodo_anio": 2026, "valor_capital": 50000.0},
            {"concepto": "Abono", "periodo_mes": 5, "periodo_anio": 2026, "valor_capital": 10000.0},
        ])
        with patch.object(liquidador.db, "get_connection", return_value=_Conn()), patch.object(
            liquidador.pd, "read_sql_query", return_value=frame
        ):
            filas, resumen, info = liquidador.motor_calculo_judicial(
                128, "Tasa Fija", 12, 23.8, 0, date(2026, 5, 31), autocausar=False
            )
        self.assertEqual(info[0], "Conjunto Demo")
        self.assertEqual(len(filas), 1)
        nombres = [c["nombre"] for c in filas[0]["conceptos"]]
        self.assertEqual(
            nombres,
            ["Expensa Ordinaria", "Cuota Extraordinaria", "Abono", "Sanción asamblea"],
        )
        por_nombre = {c["nombre"]: c["valor"] for c in filas[0]["conceptos"]}
        self.assertEqual(por_nombre["Expensa Ordinaria"], 193700.0)
        self.assertEqual(por_nombre["Cuota Extraordinaria"], 268850.0)
        self.assertEqual(por_nombre["Abono"], 10000.0)
        self.assertEqual(por_nombre["Sanción asamblea"], 50000.0)
        self.assertEqual(filas[0]["ordinarias"], 193700.0)
        self.assertEqual(filas[0]["extraordinarias"], 268850.0)
        self.assertGreater(resumen["gran_total"], 0)


class PdfLiquidacionConceptosTests(unittest.TestCase):
    def setUp(self):
        import pdf_storage

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = patch.object(pdf_storage, "PDF_STORAGE_DIR", Path(self._tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _generar(self, resultados, resumen=None):
        resumen = resumen or {
            "capital": 452550,
            "intereses": 1000,
            "honorarios_pct": 23.8,
            "honorarios": 2000,
            "gastos": 0,
            "gran_total": 455550,
        }
        return exportaciones.generar_pdf_liquidacion(
            128, date(2026, 5, 31), resultados, resumen, INM
        )

    def test_pdf_incluye_nombres_y_montos_de_conceptos_y_conserva_totales(self):
        resultados = [{
            "periodo": "2026-05",
            "desde": "2026-05-01",
            "ordinarias": 193700,
            "extraordinarias": 268850,
            "gastos": 0,
            "abonos": 0,
            "conceptos": [
                {"nombre": "Expensa Ordinaria", "valor": 193700},
                {"nombre": "Cuota Extraordinaria", "valor": 268850},
            ],
            "capital_liquidable": 462550,
            "dias": 31,
            "tasa_ea": "28.17%",
            "tasa_mes": "2.0898%",
            "intereses": 14171,
            "int_acumulado": 18037,
            "cap_int": 480587,
        }]
        path = self._generar(resultados)
        texto = _texto_pdf(path)
        self.assertNotIn("CONCEPTOS", texto)
        self.assertIn("EXPENSA ORDINARIA", texto)
        self.assertIn("CUOTA EXTRAORDINARIA", texto)
        self.assertIn("GASTOS", texto)
        self.assertIn("ABONOS", texto)
        self.assertIn("$193,700", texto)
        self.assertIn("$268,850", texto)
        self.assertIn("LIQUIDACIÓN DETALLADA", texto)
        self.assertIn("PERÍODO", texto)
        self.assertNotIn("ORD.", texto)
        self.assertNotIn("EXTRA.", texto)
        self.assertIn("TOTAL DE LA DEUDA", texto)
        self.assertIn("CAP. LIQUIDABLE", texto)
        self._assert_titulos_visibles_en_barras(path)

    def _assert_titulos_visibles_en_barras(self, path):
        """Los títulos van en Paragraph: si el color es oscuro, la barra negra los tapa."""
        import pypdfium2 as pdfium

        imagen = pdfium.PdfDocument(path)[0].render(scale=2).to_pil().convert("RGB")
        pixeles = imagen.load()
        ancho, alto = imagen.size
        bandas = []
        y = 0
        while y < alto:
            oscuros = 0
            for x in range(40, ancho - 40, 4):
                r, g, b = pixeles[x, y]
                if r < 40 and g < 50 and b < 70:
                    oscuros += 1
            if oscuros > 80:
                inicio = y
                while y < alto:
                    oscuros = 0
                    for x in range(40, ancho - 40, 4):
                        r, g, b = pixeles[x, y]
                        if r < 40 and g < 50 and b < 70:
                            oscuros += 1
                    if oscuros <= 80:
                        break
                    y += 1
                if y - inicio >= 12:
                    bandas.append((inicio, y - 1))
            y += 1
        self.assertGreaterEqual(len(bandas), 1, "debe verse la barra de títulos de la liquidación")
        for inicio, fin in bandas[:1]:
            claros_por_fila = []
            for fila in range(inicio + 3, fin - 2):
                claros = 0
                for x in range(50, ancho - 50):
                    r, g, b = pixeles[x, fila]
                    if r > 200 and g > 200 and b > 200:
                        claros += 1
                claros_por_fila.append(claros)
            self.assertTrue(claros_por_fila, "la barra de títulos quedó vacía")
            self.assertGreater(
                max(claros_por_fila),
                min(claros_por_fila) + 20,
                "los títulos de columna no se ven sobre la barra negra",
            )

    def test_pdf_reconstruye_conceptos_si_el_motor_solo_manda_totales(self):
        resultados = [{
            "periodo": "2026-10",
            "desde": "2026-10-01",
            "ordinarias": 193700,
            "extraordinarias": 350000,
            "gastos": 0,
            "abonos": 1825000,
            "capital_liquidable": 310969,
            "dias": 31,
            "tasa_ea": "28.59%",
            "tasa_mes": "2.1176%",
            "intereses": 43211,
            "int_acumulado": 0,
            "cap_int": 310969,
        }]
        path = self._generar(resultados)
        texto = _texto_pdf(path)
        self.assertIn("EXPENSA ORDINARIA", texto)
        self.assertIn("CUOTA EXTRAORDINARIA", texto)
        self.assertIn("ABONOS", texto)
        self.assertIn("$193,700", texto)
        self.assertIn("$350,000", texto)
        self.assertIn("$1,825,000", texto)
        self.assertNotIn("EXTRA.", texto)

    def test_plantilla_html_nombra_conceptos_en_columnas(self):
        html = (ROOT / "templates" / "liquidacion_pdf.html").read_text(encoding="utf-8")
        self.assertIn("Expensa Ordinaria", html)
        self.assertIn("Cuota Extraordinaria", html)
        self.assertIn("Gastos", html)
        self.assertIn("Abonos", html)
        self.assertNotIn(">Ord.<", html)
        self.assertNotIn(">Extra.<", html)
        self.assertIn("TABLA DETALLADA", html)
