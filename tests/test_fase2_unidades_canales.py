"""Inactivar un apartamento no toca el proceso. El teléfono viejo queda principal."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ERP_SESSION_SECRET", "ci-dummy-secret-not-used-in-production-000000")

import fase2_canales as canales
import fase2_unidades as unidades


class UnidadesTests(unittest.TestCase):
    def test_pide_motivo_y_no_apaga_el_proceso(self):
        self.assertIsNotNone(unidades.validar_motivo("no"))
        self.assertIsNone(unidades.validar_motivo("Ya no se cobra esta unidad"))
        efecto = unidades.resultado_inactivacion(tiene_proceso_activo=True)
        self.assertFalse(efecto["cambia_proceso"])
        self.assertIn("no se apaga", efecto["aviso"])


class CanalesTests(unittest.TestCase):
    def test_el_dato_viejo_queda_principal(self):
        lista = canales.canales_iniciales("3001112233", "ana@ejemplo.co")
        self.assertEqual(len(lista), 2)
        self.assertTrue(all(c["es_principal"] for c in lista))
        self.assertEqual(lista[0]["fuente"], "MIGRACION_ERP")

    def test_solo_hay_un_principal_por_tipo(self):
        lista = [
            {"tipo": "TELEFONO", "valor": "300", "es_principal": True},
            {"tipo": "TELEFONO", "valor": "301", "es_principal": False},
        ]
        canales.marcar_principal(lista, "TELEFONO", "301")
        principales = [c["valor"] for c in lista if c["es_principal"]]
        self.assertEqual(principales, ["301"])
