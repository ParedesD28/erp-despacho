"""CRM paso 2: buscador de cuentas y orden por nomenclatura."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

import main


def _cuenta(**kwargs):
    base = {
        "radicado_interno": "EXP-0001",
        "radicado_rama": "",
        "demandado": "ANA PEREZ",
        "identificaciones_demandado": "111",
        "torre_apto": "1-2",
        "conjunto_residencial": "MIRADOR",
        "inmueble_id": 1,
    }
    base.update(kwargs)
    return base


class CrmBuscadorCuentaTests(unittest.TestCase):
    def test_plantilla_paso_2_es_buscador_y_conserva_get(self):
        html = (ROOT / "templates" / "crm.html").read_text(encoding="utf-8")
        self.assertIn("2. Seleccionar cuenta", html)
        self.assertIn('id="crm-buscar-cuenta"', html)
        self.assertIn('type="search"', html)
        self.assertIn("crm-cuenta-item", html)
        self.assertIn("data-busqueda=", html)
        self.assertIn("radicado_interno={{ c.radicado_interno|urlencode }}", html)
        self.assertIn("conjunto_id={{ conjunto_id }}", html)
        self.assertIn("No hay cuentas que coincidan con esa búsqueda.", html)
        self.assertNotIn('name="radicado_interno" onchange="this.form.submit()"', html)
        self.assertNotIn("Seleccione una cuenta...", html)
        # El guardado del paso siguiente no cambia.
        self.assertIn('action="/crm/guardar"', html)
        self.assertIn('name="radicado_interno"', html)

    def test_handler_ordena_cuentas_por_nomenclatura(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("cuentas = ordenar_cuentas_crm(", source)
        self.assertIn("def ordenar_cuentas_crm(", source)

    def test_orden_natural_de_nomenclatura(self):
        cuentas = [
            _cuenta(radicado_interno="EXP-10", torre_apto="1-10", demandado="DIEZ"),
            _cuenta(radicado_interno="EXP-403", torre_apto="12-403", demandado="DOCE"),
            _cuenta(radicado_interno="EXP-2", torre_apto="1-2", demandado="DOS"),
            _cuenta(radicado_interno="EXP-SIN", torre_apto="", demandado="SIN UNIDAD"),
        ]
        ordenadas = main.ordenar_cuentas_crm(cuentas)
        self.assertEqual(
            [c["torre_apto"] for c in ordenadas],
            ["1-2", "1-10", "12-403", ""],
        )

    def test_busqueda_por_nombre_documento_nomenclatura_y_vacio(self):
        cuentas = main.ordenar_cuentas_crm(
            [
                _cuenta(
                    radicado_interno="EXP-2",
                    torre_apto="1-2",
                    demandado="ANA PÉREZ",
                    identificaciones_demandado="111222",
                ),
                _cuenta(
                    radicado_interno="EXP-403",
                    torre_apto="12-403",
                    demandado="LUIS GOMEZ",
                    identificaciones_demandado="999888",
                ),
            ]
        )
        por_nombre = [c for c in cuentas if main.cuenta_crm_coincide(c, "perez")]
        por_doc = [c for c in cuentas if main.cuenta_crm_coincide(c, "999888")]
        por_nomen = [c for c in cuentas if main.cuenta_crm_coincide(c, "12-403")]
        por_nada = [c for c in cuentas if main.cuenta_crm_coincide(c, "ZZZ-NO-EXISTE")]
        self.assertEqual([c["radicado_interno"] for c in por_nombre], ["EXP-2"])
        self.assertEqual([c["radicado_interno"] for c in por_doc], ["EXP-403"])
        self.assertEqual([c["radicado_interno"] for c in por_nomen], ["EXP-403"])
        self.assertEqual(por_nada, [])
        self.assertTrue(all(main.cuenta_crm_coincide(c, "") for c in cuentas))

    def test_javascript_filtra_igual_que_el_servidor(self):
        html = (ROOT / "templates" / "crm.html").read_text(encoding="utf-8")
        start = html.index("function crmNormalizarBusqueda")
        end = html.index("var input = document.getElementById")
        funciones = html[start:end]
        script = (
            funciones
            + """
const casos = [
  ["1-2 ANA PEREZ 111 EXP-2", "perez", true],
  ["12-403 LUIS GOMEZ 999888 EXP-403", "12-403", true],
  ["12-403 LUIS GOMEZ 999888 EXP-403", "999888", true],
  ["12-403 LUIS GOMEZ 999888 EXP-403", "zzz", false],
  ["1-2 ANA PÉREZ 111", "perez", true],
];
const out = casos.map(([hay, q, _esp]) => crmCuentaCoincide(hay, q));
process.stdout.write(JSON.stringify(out));
"""
        )
        proc = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        obtenido = json.loads(proc.stdout)
        self.assertEqual(obtenido, [True, True, True, False, True])
        self.assertTrue(main.cuenta_crm_coincide("1-2 ANA PÉREZ 111", "perez"))
        self.assertFalse(main.cuenta_crm_coincide("12-403 LUIS GOMEZ", "zzz"))


if __name__ == "__main__":
    unittest.main()
