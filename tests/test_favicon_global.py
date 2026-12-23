"""Verifica que el favicon de la balanza esté en todas las páginas del ERP."""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

TEMPLATES_DIR = ROOT / "templates"
MARCA_SVG = ROOT / "static" / "img" / "marca-despacho.svg"
FAVICON_LINK = '<link rel="icon" href="/static/img/marca-despacho.svg" type="image/svg+xml">'
BASES_CON_FAVICON = {"base.html", "base_portal_ph.html"}
PLANTILLAS_INDEPENDIENTES = (
    "base.html",
    "base_portal_ph.html",
    "login.html",
    "sms_campanas.html",
    "liquidacion_pdf.html",
    "politica_datos.html",
    "landing_gestionlegal.html",
)
# Plantillas añadidas después del 4 dic 2026: deben heredar el favicon de base.html.
PLANTILLAS_POSTERIORES = (
    "revision_tramite.html",
    "liquidador_titulo.html",
    "consultas_web.html",
)


def _extraer_head(html: str) -> str:
    match = re.search(r"<head\b[^>]*>(.*?)</head>", html, flags=re.IGNORECASE | re.DOTALL)
    return match.group(1) if match else ""


def _fake_request(path: str = "/dashboard", permisos_set: frozenset[str] = frozenset()):
    return SimpleNamespace(
        url=SimpleNamespace(path=path),
        query_params=SimpleNamespace(mensaje=None, error=None),
        state=SimpleNamespace(
            permisos=permisos_set,
            user_nombre="Usuario Prueba",
            perfil_codigo="ADMIN",
        ),
    )


class TestFaviconEnTodasLasPlantillas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.env = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
            autoescape=True,
        )

    def test_plantillas_independientes_y_landing_estatica_tienen_favicon(self) -> None:
        for nombre in PLANTILLAS_INDEPENDIENTES:
            with self.subTest(plantilla=nombre):
                html = (TEMPLATES_DIR / nombre).read_text(encoding="utf-8")
                self.assertIn(FAVICON_LINK, _extraer_head(html), nombre)

        landing_estatica = (ROOT / "static" / "landing.html").read_text(encoding="utf-8")
        self.assertIn(FAVICON_LINK, _extraer_head(landing_estatica))

        landing = (TEMPLATES_DIR / "landing_gestionlegal.html").read_text(encoding="utf-8")
        self.assertNotIn("data:image/svg+xml", _extraer_head(landing))

    def test_toda_plantilla_html_hereda_o_declara_favicon(self) -> None:
        archivos = sorted(TEMPLATES_DIR.glob("*.html"))
        self.assertGreater(len(archivos), 20)
        for archivo in archivos:
            with self.subTest(plantilla=archivo.name):
                html = archivo.read_text(encoding="utf-8")
                extends = re.search(r'\{%\s*extends\s+["\']([^"\']+)["\']\s*%\}', html)
                if extends:
                    self.assertIn(
                        extends.group(1),
                        BASES_CON_FAVICON,
                        f"{archivo.name} extiende una base sin favicon verificado: {extends.group(1)}",
                    )
                else:
                    self.assertIn(
                        FAVICON_LINK,
                        _extraer_head(html),
                        f"{archivo.name} es independiente y no incluye favicon",
                    )

    def test_plantillas_posteriores_al_4_dic_heredan_favicon(self) -> None:
        for nombre in PLANTILLAS_POSTERIORES:
            with self.subTest(plantilla=nombre):
                html = (TEMPLATES_DIR / nombre).read_text(encoding="utf-8")
                self.assertRegex(html, r'\{%\s*extends\s+["\']base\.html["\']\s*%\}')
                rendered_head_source = (TEMPLATES_DIR / "base.html").read_text(encoding="utf-8")
                self.assertIn(FAVICON_LINK, _extraer_head(rendered_head_source), nombre)

    def test_paginas_autenticadas_clave_renderizan_con_favicon(self) -> None:
        casos = [
            (
                "informes.html",
                {
                    "request": _fake_request("/informes"),
                    "total_procesos": 10,
                    "total_contactos": 20,
                    "total_inmuebles": 30,
                },
            ),
            (
                "estado_cuenta_pdf.html",
                {
                    "request": _fake_request("/herramientas/estado-cuenta"),
                    "max_mb": 10,
                    "max_archivos": 20,
                    "ui_batch_size": 15,
                    "parse_workers": 4,
                    "modo_phasecob": False,
                },
            ),
            (
                "portal_ph.html",
                {
                    "request": _fake_request("/portal-ph"),
                    "conjuntos": [],
                    "conjunto_id": None,
                    "q": "",
                    "unidades": [],
                },
            ),
            (
                "consultas_web.html",
                {
                    "request": _fake_request("/consultas-web"),
                    "filas": [],
                    "error": None,
                },
            ),
            (
                "revision_tramite.html",
                {
                    "request": _fake_request("/expedientes/revision-tramite"),
                    "filas": [],
                    "tipos_tramite": [],
                    "etiquetas_calidad": {},
                    "calidades_por_tipo": {},
                },
            ),
            (
                "liquidacion_pdf.html",
                {
                    "deudor": "Deudor Prueba",
                    "conjunto": "Conjunto Prueba",
                    "identificacion": "123456",
                    "fecha_generacion": "2026-12-04",
                    "parametros": SimpleNamespace(fecha_corte="2026-12-04"),
                    "resumen": SimpleNamespace(
                        capital=100,
                        intereses=10,
                        honorarios=5,
                        gastos=0,
                        gran_total=115,
                    ),
                    "resultados": [],
                },
            ),
            (
                "sms_campanas.html",
                {
                    "request": _fake_request("/sms"),
                    "metricas": SimpleNamespace(
                        pendientes=0,
                        enviados=0,
                        fallidos=0,
                        total_saldo_pendiente=0,
                    ),
                    "cola": [],
                    "plantillas": [],
                    "total_mora": 0,
                    "candidatos": [],
                    "tipo_cartera": "",
                    "conjunto": "",
                    "conjuntos": [],
                    "saldo_minimo": 0,
                    "saldo_maximo": "",
                    "es_habil": True,
                    "motivo_horario": "Horario hábil",
                    "bloqueo_reenvio_horas": 24,
                    "mensaje": None,
                    "error": None,
                },
            ),
        ]
        for nombre, ctx in casos:
            with self.subTest(plantilla=nombre):
                rendered = self.env.get_template(nombre).render(**ctx)
                self.assertIn(FAVICON_LINK, _extraer_head(rendered), nombre)


class TestFaviconHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from fastapi.testclient import TestClient

        import main

        cls.main = main
        cls.client = TestClient(main.app, follow_redirects=False)

    def test_favicon_ico_es_ruta_publica_explicita(self) -> None:
        import permisos

        self.assertTrue(permisos.es_ruta_publica("/favicon.ico"))
        self.assertFalse(permisos.es_ruta_publica("/favicon.ico/x"))

    def test_favicon_ico_get_y_head_sirven_la_marca_sin_sesion(self) -> None:
        esperado = MARCA_SVG.read_text(encoding="utf-8")

        resp_get = self.client.get("/favicon.ico")
        self.assertEqual(resp_get.status_code, 200)
        self.assertTrue(
            resp_get.headers.get("content-type", "").startswith("image/svg+xml")
        )
        self.assertEqual(resp_get.text, esperado)

        resp_head = self.client.head("/favicon.ico")
        self.assertEqual(resp_head.status_code, 200)
        self.assertTrue(
            resp_head.headers.get("content-type", "").startswith("image/svg+xml")
        )

    def test_favicon_ico_con_sesion_no_consulta_permisos(self) -> None:
        with mock.patch("main.verify_session", return_value="1"), mock.patch(
            "main._aplicar_contexto_permisos"
        ) as aplicar:
            resp = self.client.get("/favicon.ico", cookies={"token_erp": "v1.prueba"})
        self.assertEqual(resp.status_code, 200)
        aplicar.assert_not_called()

    def test_paginas_publicas_incluyen_favicon(self) -> None:
        for ruta in ("/", "/landing", "/politica-de-datos", "/login"):
            with self.subTest(ruta=ruta):
                resp = self.client.get(ruta)
                self.assertEqual(resp.status_code, 200, ruta)
                self.assertIn(FAVICON_LINK, _extraer_head(resp.text), ruta)

    def test_confirmacion_diagnostico_incluye_favicon(self) -> None:
        import consultas_web

        html = consultas_web._pagina(True, "Recibimos el diagnóstico")
        self.assertIn(FAVICON_LINK, _extraer_head(html))

    def test_paginas_autenticadas_incluyen_favicon(self) -> None:
        import permisos

        def _ctx_admin(request, uid):
            request.state.user_id = "1"
            request.state.user_nombre = "Admin Prueba"
            request.state.perfil_codigo = permisos.PERFIL_ADMIN
            request.state.permisos = permisos.permisos_de_perfil(permisos.PERFIL_ADMIN)
            return None

        def _ctx_cliente_ph(request, uid):
            request.state.user_id = "9"
            request.state.user_nombre = "Cliente PH"
            request.state.perfil_codigo = permisos.PERFIL_CLIENTE_PH
            request.state.permisos = permisos.permisos_de_perfil(permisos.PERFIL_CLIENTE_PH)
            return None

        with mock.patch("main.verify_session", return_value="1"), mock.patch(
            "main.session_store.esta_revocada", return_value=False
        ), mock.patch("main._aplicar_contexto_permisos", side_effect=_ctx_admin), mock.patch(
            "consultas_web.listar", return_value=[]
        ):
            resp_erp = self.client.get(
                "/herramientas/estado-cuenta",
                cookies={"token_erp": "v1.admin"},
            )
            resp_consultas = self.client.get(
                "/consultas-web",
                cookies={"token_erp": "v1.admin"},
            )
        self.assertEqual(resp_erp.status_code, 200)
        self.assertIn(FAVICON_LINK, _extraer_head(resp_erp.text))
        self.assertEqual(resp_consultas.status_code, 200)
        self.assertIn(FAVICON_LINK, _extraer_head(resp_consultas.text))

        datos_portal = {"conjuntos": [], "conjunto_id": None, "q": "", "unidades": []}
        with mock.patch("main.verify_session", return_value="9"), mock.patch(
            "main.session_store.esta_revocada", return_value=False
        ), mock.patch(
            "main._aplicar_contexto_permisos", side_effect=_ctx_cliente_ph
        ), mock.patch(
            "portal_ph_service.listar_unidades_portal", return_value=datos_portal
        ):
            resp_portal = self.client.get(
                "/portal-ph",
                cookies={"token_erp": "v1.clienteph"},
            )
        self.assertEqual(resp_portal.status_code, 200)
        self.assertIn(FAVICON_LINK, _extraer_head(resp_portal.text))

    def test_respuesta_error_html_incluye_favicon(self) -> None:
        req = SimpleNamespace(url=SimpleNamespace(path="/dashboard"))
        resp = self.main._respuesta_error(req, 503, "Servicio no disponible.")
        self.assertEqual(resp.status_code, 503)
        cuerpo = resp.body.decode("utf-8")
        self.assertIn("/static/img/marca-despacho.svg", cuerpo)


if __name__ == "__main__":
    unittest.main()
