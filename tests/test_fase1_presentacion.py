"""Fase 1: fechas en pantalla, términos del panel y reloj sin dato."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

import db
import fechas_display
import reloj_listado
import terminos_dashboard
from terminos_dashboard import clasificar_terminos


class FechasDisplayTests(unittest.TestCase):
    def test_fecha_sola(self):
        self.assertEqual(fechas_display.formatear_fecha(date(2026, 12, 5)), "05-12-2026")
        self.assertEqual(fechas_display.formatear_fecha("2026-04-15"), "15-04-2026")

    def test_marca_utc_a_bogota(self):
        marca = datetime(2026, 12, 2, 13, 25, 21, 979671, tzinfo=timezone.utc)
        self.assertEqual(
            fechas_display.formatear_fecha(marca),
            "02-12-2026 08:25 a. m.",
        )
        self.assertEqual(
            fechas_display.formatear_fecha("2026-12-02 13:25:21.979671+00:00"),
            "02-12-2026 08:25 a. m.",
        )

    def test_naive_se_toma_como_utc(self):
        self.assertEqual(
            fechas_display.formatear_fecha(datetime(2026, 12, 2, 13, 25, 21)),
            "02-12-2026 08:25 a. m.",
        )

    def test_medianoche_y_mediodia(self):
        self.assertEqual(
            fechas_display.formatear_fecha(datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc)),
            "02-12-2026 12:00 a. m.",
        )
        self.assertEqual(
            fechas_display.formatear_fecha(datetime(2026, 12, 2, 17, 0, tzinfo=timezone.utc)),
            "02-12-2026 12:00 p. m.",
        )

    def test_vacio_y_texto_desconocido(self):
        self.assertEqual(fechas_display.formatear_fecha(None), "")
        self.assertEqual(fechas_display.formatear_fecha("   "), "")
        self.assertEqual(fechas_display.formatear_fecha("sin fecha"), "sin fecha")

    def test_filtro_en_la_plantilla_principal(self):
        import main

        self.assertIs(main.templates.env.filters["fecha"], fechas_display.formatear_fecha)


class TerminosDashboardTests(unittest.TestCase):
    def test_no_repite_expediente_y_separa_vencidos(self):
        hoy = date(2026, 12, 5)
        filas = [
            {"id": 1, "radicado_interno": "EXP-0003", "titulo": "Notificación personal", "fecha_vencimiento": "2026-04-15"},
            {"id": 2, "radicado_interno": "EXP-0003", "titulo": "Notificación personal", "fecha_vencimiento": "2026-04-17"},
            {"id": 3, "radicado_interno": "EXP-0003", "titulo": "Notificación personal", "fecha_vencimiento": "2026-04-23"},
            {"id": 4, "radicado_interno": "EXP-0015", "titulo": "Traslado de excepciones", "fecha_vencimiento": "2026-09-08"},
            {"id": 5, "radicado_interno": "EXP-0011", "titulo": "Audiencia", "fecha_vencimiento": "2026-12-15"},
            {"id": 6, "radicado_interno": "EXP-0011", "titulo": "Pago de arancel", "fecha_vencimiento": "2026-12-05"},
        ]
        out = clasificar_terminos(filas, hoy)
        self.assertEqual(
            [(f["radicado_interno"], f["titulo"], f["fecha_vencimiento"]) for f in out["vencidos"]],
            [
                ("EXP-0003", "Notificación personal", date(2026, 4, 23)),
                ("EXP-0015", "Traslado de excepciones", date(2026, 9, 8)),
            ],
        )
        self.assertEqual(
            [(f["radicado_interno"], f["fecha_vencimiento"]) for f in out["proximos"]],
            [
                ("EXP-0011", date(2026, 12, 5)),
                ("EXP-0011", date(2026, 12, 15)),
            ],
        )

    def test_si_hay_fecha_vigente_no_sale_tambien_en_vencidos(self):
        hoy = date(2026, 12, 5)
        filas = [
            {"id": 1, "radicado_interno": "EXP-0009", "titulo": "Notificar", "fecha_vencimiento": "2026-04-01"},
            {"id": 2, "radicado_interno": "EXP-0009", "titulo": "Notificar", "fecha_vencimiento": "2026-12-20"},
            {"id": 3, "radicado_interno": "EXP-0009", "titulo": "Notificar", "fecha_vencimiento": "2026-12-28"},
        ]
        out = clasificar_terminos(filas, hoy)
        self.assertEqual(out["vencidos"], [])
        self.assertEqual(out["proximos"][0]["fecha_vencimiento"], date(2026, 12, 20))

    def test_omite_fecha_ilegible(self):
        out = clasificar_terminos(
            [{"id": 1, "radicado_interno": "EXP-1", "titulo": "X", "fecha_vencimiento": "pronto"}],
            date(2026, 12, 5),
        )
        self.assertEqual(out["proximos"], [])
        self.assertEqual(out["vencidos"], [])

    def test_recortar_avisa_los_que_quedan_fuera(self):
        filas = [{"id": i, "fecha_vencimiento": date(2026, 12, 5)} for i in range(4)]
        visibles, ocultos = terminos_dashboard.recortar(filas, 2)
        self.assertEqual(len(visibles), 2)
        self.assertEqual(ocultos, 2)


class RelojListadoTests(unittest.TestCase):
    def _dias(self, inicio, fin):
        return (fin - inicio).days

    def _semaforo(self, responsable, dias):
        return "verde"

    def test_sin_actuacion_juridica_queda_en_abogado(self):
        campos = reloj_listado.resolver_reloj_listado(
            tipo_cartera="JURIDICO",
            actuacion=None,
            hoy=date(2026, 12, 5),
            dias_habiles=self._dias,
            semaforo=self._semaforo,
        )
        self.assertEqual(campos["reloj_duenio"], "Abogado")
        self.assertEqual(campos["reloj_responsable"], "Parte")
        self.assertTrue(campos["reloj_incierto"])
        self.assertIn("Abogado", campos["reloj_alerta"])

    def test_responsable_vacio_o_desconocido_tambien(self):
        for responsable in ("", None, "Nadie"):
            campos = reloj_listado.resolver_reloj_listado(
                tipo_cartera="JURIDICO",
                actuacion={"responsable": responsable, "fecha_actuacion": date(2026, 11, 1)},
                hoy=date(2026, 12, 5),
                dias_habiles=self._dias,
                semaforo=self._semaforo,
            )
            self.assertTrue(campos["reloj_incierto"], responsable)
            self.assertEqual(campos["reloj_duenio"], "Abogado")

    def test_juzgado_conocido_no_cambia_el_conteo(self):
        campos = reloj_listado.resolver_reloj_listado(
            tipo_cartera="JURIDICO",
            actuacion={"responsable": "Juzgado", "fecha_actuacion": date(2026, 12, 1)},
            hoy=date(2026, 12, 5),
            dias_habiles=self._dias,
            semaforo=self._semaforo,
        )
        self.assertFalse(campos["reloj_incierto"])
        self.assertEqual(campos["reloj_duenio"], "Despacho")
        self.assertEqual(campos["reloj_dias"], 4)
        self.assertEqual(campos["reloj_alerta"], "")

    def test_prejuridico_no_lleva_reloj(self):
        campos = reloj_listado.resolver_reloj_listado(
            tipo_cartera="PREJURIDICO",
            actuacion=None,
            hoy=date(2026, 12, 5),
            dias_habiles=self._dias,
            semaforo=self._semaforo,
        )
        self.assertEqual(campos["reloj_duenio"], "")
        self.assertFalse(campos["reloj_incierto"])


class RelojFichaTests(unittest.TestCase):
    def test_sin_tramo_abierto_avisa_al_abogado(self):
        import desviaciones_procesales_service as dps

        reloj = dps.reloj_abierto({"abierto": None, "totales": {"despacho": 0, "firma": 0}})
        self.assertEqual(reloj["duenio"], "Abogado")
        self.assertTrue(reloj["incierto"])
        self.assertTrue(reloj["nos_toca"])


class ConexionNoDobleEsperaTests(unittest.TestCase):
    def test_fallo_rapido_si_reintenta(self):
        self.assertTrue(db.reintentar_tras_fallo_lento(0.2, 20))

    def test_fallo_que_ya_espero_el_timeout_no_se_repite(self):
        self.assertFalse(db.reintentar_tras_fallo_lento(8, 8))
        self.assertFalse(db.reintentar_tras_fallo_lento(16, 20))


class LimpiezaYCalendarioTests(unittest.TestCase):
    def test_la_pantalla_de_acuerdos_ya_no_purga(self):
        html = (ROOT / "templates" / "acuerdos.html").read_text(encoding="utf-8")
        codigo = (ROOT / "agenda_service.py").read_text(encoding="utf-8")
        self.assertNotIn("Zona de limpieza", html)
        self.assertNotIn("purgar-todos", html)
        self.assertNotIn("purgar-todos", codigo)
        self.assertIn("confirm(", html)

    def test_anular_vencimiento_pide_confirmacion(self):
        html = (ROOT / "templates" / "vencimientos.html").read_text(encoding="utf-8")
        self.assertIn("Agenda y Calendario", html)
        self.assertIn('action="/vencimientos/anular"', html)
        self.assertIn("confirm(", html.split('action="/vencimientos/anular"', 1)[1][:180])

    def test_boton_del_panel_dice_lo_mismo_que_la_agenda(self):
        panel = (ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("Agenda y Calendario", panel)
        self.assertNotIn("Calendario de Pagos", panel)
        self.assertIn(">Vencidos<", panel)

    def test_supervision_no_arranca_en_cero(self):
        html = (ROOT / "templates" / "supervision_agente.html").read_text(encoding="utf-8")
        self.assertIn("Cargando…", html)
        self.assertNotIn('id="stat-total" class="font-bold">0<', html)


class KeepWarmTests(unittest.TestCase):
    def test_keep_warm_exige_el_secreto_del_cron(self):
        from fastapi.testclient import TestClient

        import main

        os.environ["CRON_SECRET_KEY"] = "cron-fase1-test-secret"
        cliente = TestClient(main.app)
        self.assertEqual(cliente.post("/api/v1/cron/keep-warm").status_code, 401)
        malo = cliente.post(
            "/api/v1/cron/keep-warm",
            headers={"X-Cron-Secret": "no"},
        )
        self.assertEqual(malo.status_code, 403)
        with patch("sync_rama_router.db.ping", return_value=True) as ping:
            bueno = cliente.post(
                "/api/v1/cron/keep-warm",
                headers={"X-Cron-Secret": "cron-fase1-test-secret"},
            )
        self.assertEqual(bueno.status_code, 200)
        self.assertEqual(bueno.json()["db"], "up")
        ping.assert_called_once()


if __name__ == "__main__":
    unittest.main()
