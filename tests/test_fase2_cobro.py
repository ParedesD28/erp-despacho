"""El candado de cobro niega defensa y cliente propio en todos los procesos."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ERP_SESSION_SECRET", "ci-dummy-secret-not-used-in-production-000000")

import fase2_cobro as cobro


class CobroGuardTests(unittest.TestCase):
    def test_defensa_no_se_cobra(self):
        for calidad in ("DEMANDADO_EJECUTADO", "ACCIONADO", "VINCULADO", "DEUDOR", "TERCERO"):
            decision = cobro.decidir_envio(proceso_defensa=True)
            self.assertFalse(decision["permitido"], calidad)
        aviso = cobro.mensaje_si_proceso_defensa("VINCULADO")
        self.assertIn("defensa", aviso)

    def test_prejuridico_que_asesora_al_deudor_queda_fuera(self):
        self.assertIsNotNone(cobro.mensaje_si_proceso_defensa("DEMANDANTE_EJECUTANTE", True))

    def test_cliente_de_defensa_que_tambien_es_deudor_bloquea_todo(self):
        decision = cobro.decidir_envio(
            contacto_es_cliente_de_defensa=True,
            contacto_es_deudor_en_cobro=True,
        )
        self.assertFalse(decision["permitido"])
        self.assertTrue(decision["conflicto"])
        self.assertIn("conflicto", decision["mensaje"].lower())

    def test_cobro_normal_sigue_permitido(self):
        decision = cobro.decidir_envio()
        self.assertTrue(decision["permitido"])
        self.assertIsNone(cobro.mensaje_si_proceso_defensa("ACREEDOR"))

    def test_las_consultas_de_cobro_traen_el_candado(self):
        sms = (ROOT / "sms_router.py").read_text(encoding="utf-8")
        cartas = (ROOT / "cartas_cobro_service.py").read_text(encoding="utf-8")
        saldo = (ROOT / "obligacion_saldo_service.py").read_text(encoding="utf-8")
        crm = (ROOT / "main.py").read_text(encoding="utf-8")
        for origen in (sms, cartas):
            self.assertIn("fase2_cobro", origen)
        self.assertIn("DEMANDADO_EJECUTADO", saldo)
        self.assertIn("mensaje_si_proceso_defensa", crm)
