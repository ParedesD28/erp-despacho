"""Catálogo de plazos por tipo y cruce con la calidad."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ERP_SESSION_SECRET", "ci-dummy-secret-not-used-in-production-000000")

import fase2_catalogo as cat


class CatalogoTests(unittest.TestCase):
    def test_cada_tipo_tiene_nombre(self):
        codigos = {t["codigo"] for t in cat.TIPOS}
        self.assertEqual(
            codigos,
            {
                "EJECUTIVO_PH",
                "EJECUTIVO_SINGULAR",
                "EJECUTIVO_ALIMENTOS",
                "MONITORIO",
                "RESTITUCION",
                "INSOLVENCIA_PNNC",
                "TUTELA",
                "VERBAL",
            },
        )

    def test_excepciones_cambian_de_dueno_segun_calidad(self):
        plazo = cat.plazo("EJECUTIVO_PH", "EXCEPCIONES")
        self.assertEqual(plazo["dias"], 10)
        self.assertEqual(plazo["unidad"], cat.UNIDAD_HABILES)
        nuestro = cat.duenio_plazo(plazo["lado"], cat.CALIDAD_DEMANDADO)
        ajeno = cat.duenio_plazo(plazo["lado"], cat.CALIDAD_DEMANDANTE)
        self.assertEqual(nuestro["duenio"], "Abogado")
        self.assertTrue(nuestro["nos_toca"])
        self.assertEqual(ajeno["duenio"], "Contraparte")
        self.assertFalse(ajeno["nos_toca"])

    def test_contestacion_verbal_y_monitorio(self):
        self.assertEqual(cat.plazo("VERBAL", "CONTESTACION")["dias"], 20)
        self.assertEqual(cat.plazo("VERBAL", "CONTESTACION_SUMARIO")["dias"], 10)
        self.assertEqual(cat.plazo("MONITORIO", "REQUERIMIENTO")["dias"], 10)
        self.assertEqual(cat.SMMLV_MONITORIO, 40)

    def test_tutela_confirmada_y_conservadora(self):
        self.assertEqual(cat.plazo("TUTELA", "FALLO")["unidad"], cat.UNIDAD_HABILES)
        self.assertEqual(cat.plazo("TUTELA", "IMPUGNACION")["dias"], 3)
        envio = cat.plazo("TUTELA", "ENVIO")
        self.assertEqual(envio["unidad"], cat.UNIDAD_CALENDARIO)
        self.assertEqual(cat.plazo("TUTELA", "CUMPLIMIENTO")["unidad"], cat.UNIDAD_HORAS)

    def test_insolvencia_no_dispara_dias(self):
        tipo = next(t for t in cat.TIPOS if t["codigo"] == "INSOLVENCIA_PNNC")
        self.assertFalse(tipo["plazos_automaticos"])
        self.assertIsNone(cat.plazo("INSOLVENCIA_PNNC", "CESACION")["dias"])

    def test_sin_calidad_el_abogado_queda_con_aviso(self):
        info = cat.duenio_plazo(cat.LADO_DEMANDADO, None)
        self.assertEqual(info["duenio"], "Abogado")
        self.assertTrue(info["incierto"])

    def test_art_121_a_favor_del_demandado_es_solo_aviso(self):
        aviso = cat.marco_alerta("ART_121", cat.CALIDAD_DEMANDADO)
        self.assertFalse(aviso["es_tarea"])
        self.assertEqual(aviso["tono"], "aviso")
        tarea = cat.marco_alerta("ART_121", cat.CALIDAD_DEMANDANTE)
        self.assertTrue(tarea["es_tarea"])

    def test_vinculado_y_tercero_son_defensa(self):
        self.assertTrue(cat.es_defensa(cat.CALIDAD_VINCULADO))
        self.assertTrue(cat.es_defensa(cat.CALIDAD_TERCERO))
        self.assertTrue(cat.es_defensa(cat.CALIDAD_DEMANDANTE, asesora_deudor=True))
        self.assertFalse(cat.es_defensa(cat.CALIDAD_ACREEDOR))
