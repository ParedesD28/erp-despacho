"""Migración revisable: solo cuotas y pagaré o letra se aplican solas."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ERP_SESSION_SECRET", "ci-dummy-secret-not-used-in-production-000000")

from fase2_migracion import clasificar_existente


class MigracionTests(unittest.TestCase):
    def test_cuotas_a_ejecutivo_ph_con_calidad_demandante(self):
        fila = clasificar_existente(naturaleza="EJECUTIVO", tipo_obligacion="CUOTAS_ADMINISTRACION")
        self.assertEqual(fila["tipo"], "EJECUTIVO_PH")
        self.assertTrue(fila["auto"])
        self.assertEqual(fila["calidad"], "DEMANDANTE_EJECUTANTE")

    def test_pagare_y_letra_a_singular(self):
        for codigo in ("PAGARE", "LETRA_CAMBIO"):
            fila = clasificar_existente(naturaleza="ejecutivo", tipo_obligacion=codigo)
            self.assertEqual(fila["tipo"], "EJECUTIVO_SINGULAR", codigo)
            self.assertTrue(fila["auto"])

    def test_mezcla_factura_y_verbal_no_se_aplican(self):
        mezcla = clasificar_existente(
            naturaleza="EJECUTIVO",
            tipo_obligacion="CUOTAS_ADMINISTRACION",
            tiene_pagare_o_letra=True,
        )
        factura = clasificar_existente(naturaleza="EJECUTIVO", tipo_obligacion="FACTURA")
        verbal = clasificar_existente(naturaleza="VERBAL", tipo_obligacion="CUOTAS_ADMINISTRACION")
        self.assertFalse(mezcla["auto"])
        self.assertIsNone(mezcla["tipo"])
        self.assertFalse(factura["auto"])
        self.assertFalse(verbal["auto"])
        self.assertEqual(verbal["calidad"], "DEMANDANTE_EJECUTANTE")
