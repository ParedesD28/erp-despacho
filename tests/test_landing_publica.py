"""La página pública de gestionlegal.co conserva los datos reales y el tono acordado."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

PLANTILLA = ROOT / "templates" / "landing_gestionlegal.html"
ESTATICA = ROOT / "static" / "landing.html"


def _contraste(frente: str, fondo: str) -> float:
    def canal(hex_color: str, indice: int) -> float:
        valor = int(hex_color[indice : indice + 2], 16) / 255
        return valor / 12.92 if valor <= 0.04045 else ((valor + 0.055) / 1.055) ** 2.4

    def luminancia(hex_color: str) -> float:
        rojo, verde, azul = canal(hex_color, 1), canal(hex_color, 3), canal(hex_color, 5)
        return 0.2126 * rojo + 0.7152 * verde + 0.0722 * azul

    clara, oscura = sorted((luminancia(frente), luminancia(fondo)))
    return (oscura + 0.05) / (clara + 0.05)


class TestLandingPublica(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = PLANTILLA.read_text(encoding="utf-8")
        entorno = Environment(
            loader=FileSystemLoader(str(ROOT / "templates")),
            undefined=StrictUndefined,
            autoescape=True,
        )
        cls.render = entorno.get_template("landing_gestionlegal.html").render()

    def test_la_plantilla_renderiza_sin_variables(self) -> None:
        self.assertIn("Diego Alejandro Paredes García", self.render)
        self.assertNotIn("{{", self.render)

    def test_conserva_datos_reales_y_servicios(self) -> None:
        for texto in (
            "notificacionesdiegoparedes@outlook.com",
            "Diego Alejandro Paredes García",
            "Pereira · Eje Cafetero · Cobertura nacional",
            "Recupere lo que le",
            "Con o sin documento firmado.",
            "Si no recuperamos, usted no paga",
            "Rutas de cobro según sus soportes",
            "Cobro prejurídico",
            "medidas cautelares",
            "Cobro de cartera",
            "Propiedad horizontal",
            "Ley 675 de 2001",
            "Ley 1581 de 2012",
            "Circular 002 de la SIC",
            "WhatsApp o correo",
            "inteligencia artificial",
            "Dosquebradas",
            "Eje Cafetero",
            "Diagnóstico de cartera",
            "Agendar llamada",
            "Cita virtual",
            "Hola, quiero revisar la cartera de mi empresa",
            "Remisiones o comprobantes",
            "Correos o mensajes",
            "¿Con qué soportes cuenta la deuda?",
            'name="ciudad"',
            'action="/diagnostico-cartera"',
            "https://wa.me/573202937064",
            'data-whatsapp="573202937064"',
            'href="/politica-de-datos"',
            'id="diagnostico"',
            'id="preguntas"',
            'id="metodo"',
            'id="propiedad-horizontal"',
        ):
            self.assertIn(texto, self.html, texto)
        for texto in (
            "contacto@gestionlegal.co",
            "EJEMPLO ILUSTRATIVO",
            "Ejemplo ilustrativo",
            "Vista de ejemplo",
            "Portal de clientes",
            "Acceso ERP",
            "no prometo que se cobre todo",
            "no fijo aquí un plazo",
            "la respuesta no es un concepto jurídico",
            "se miran con esos papeles",
            "Cartera comercial de ejemplo",
        ):
            self.assertNotIn(texto, self.html, texto)

    def test_no_inventa_credenciales_ni_recupera_el_tono_anterior(self) -> None:
        prohibido = (
            "T.P.",
            "Ficha de control",
            "Ficha de Control",
            "forense",
            "Forense",
            "precalificación",
            "Régimen disciplinario",
            "[TELEFONO]",
            "[DIRECCION",
            "testimonio",
            "Testimonio",
            "premio",
            "Escribir al despacho",
            "Aquí va la fotografía",
            "soluciones integrales",
            "egresado",
            "Egresado",
            "licencia temporal",
            "Licencia temporal",
            "titulación",
            "L.T.",
        )
        for texto in prohibido:
            self.assertNotIn(texto, self.html, texto)
        self.assertEqual(self.html.count("position: fixed"), 2)
        self.assertNotIn("position:fixed", self.html)
        self.assertNotRegex(self.html, r'id="tasa-ibc"[^>]*\svalue=')

    def test_la_portada_enlaza_el_acceso(self) -> None:
        self.assertEqual(self.html.count('href="/login"'), 2)
        self.assertIn(
            '<a class="btn btn-outline btn-nav" href="/login">Acceso</a>',
            self.html,
        )
        self.assertIn("<li><a href=\"/login\">Acceso</a></li>", self.html)
        self.assertNotIn("Acceso ERP", self.html)
        self.assertNotIn('href="#diagnostico">Diagnóstico</a>', self.html)
        self.assertNotIn('<p class="eyebrow">Diagnóstico</p>', self.html)
        self.assertIn('<h2>Diagnóstico de cartera</h2>', self.html)
        self.assertIn('class="btn cta-float" href="#diagnostico">Pedir diagnóstico</a>', self.html)
        self.assertIn("IntersectionObserver", self.html)

    def test_whatsapp_usa_el_numero_del_despacho(self) -> None:
        self.assertIn('data-whatsapp="573202937064"', self.html)
        self.assertIn("mailto:notificacionesdiegoparedes@outlook.com", self.html)
        self.assertNotIn('action="mailto:', self.html)
        self.assertNotIn("window.location.href", self.html)
        self.assertGreaterEqual(self.html.count("https://wa.me/573202937064"), 8)
        self.assertIn('class="wa-float js-whatsapp"', self.html)
        self.assertEqual(self.html.count('id="diagnostico"'), 1)
        self.assertEqual(self.html.count('id="contacto"'), 0)
        self.assertIn('id="dato-contacto"', self.html)

    def test_fuentes_autoalojadas_existen(self) -> None:
        for nombre in (
            "newsreader-latin.woff2",
            "newsreader-latin-italic.woff2",
            "public-sans-latin.woff2",
        ):
            self.assertIn(f"/static/fonts/{nombre}", self.html)
            self.assertTrue((ROOT / "static" / "fonts" / nombre).is_file(), nombre)

    def test_contraste_de_los_pares_visibles(self) -> None:
        pares = {
            "texto sobre papel": ("#1c2430", "#f6f1e7"),
            "marino sobre papel": ("#1c3348", "#f6f1e7"),
            "texto de botón": ("#f7f3ea", "#1c3348"),
            "texto sobre cartera": ("#f7f3ea", "#1c3348"),
            "placeholder": ("#3e5163", "#fffdf8"),
            "texto sobre pie": ("#1c2430", "#e3d9c8"),
            "texto sobre formulario": ("#1c2430", "#fffdf8"),
            "aviso del formulario": ("#143221", "#e7f0e6"),
            "error del formulario": ("#6d2b22", "#fffdf8"),
            "texto sobre contacto": ("#1c2430", "#ebe3d4"),
        }
        for nombre, (frente, fondo) in pares.items():
            relacion = _contraste(frente, fondo)
            self.assertGreaterEqual(relacion, 7, f"{nombre}: {relacion:.2f}")

    def test_politica_de_datos_sin_inventar_direccion(self) -> None:
        politica = (ROOT / "templates" / "politica_datos.html").read_text(encoding="utf-8")
        for texto in (
            "Diego Alejandro Paredes García",
            "notificacionesdiegoparedes@outlook.com",
            "Ley 1581 de 2012",
            "Pereira",
        ):
            self.assertIn(texto, politica, texto)
        self.assertNotIn("contacto@gestionlegal.co", politica)
        self.assertNotIn("T.P.", politica)
        self.assertNotIn("Calle", politica)
        self.assertNotIn("[DIRECCION", politica)

    def test_copia_estatica_no_sirve_el_diseno_viejo(self) -> None:
        estatica = ESTATICA.read_text(encoding="utf-8")
        self.assertIn('url=/landing', estatica)
        self.assertNotIn("Ficha de control", estatica)
        self.assertNotIn("position: fixed", estatica)


class TestLandingPublicaHttp(unittest.TestCase):
    """Con default-deny RBAC, las páginas públicas deben abrir sin sesión."""

    @classmethod
    def setUpClass(cls) -> None:
        from fastapi.testclient import TestClient

        import main

        cls.client = TestClient(main.app, follow_redirects=False)

    def test_la_raiz_ofrece_acceso_al_login(self) -> None:
        respuesta = self.client.get("/")
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.text
        self.assertEqual(html.count('href="/login"'), 2)
        self.assertIn('class="btn btn-outline btn-nav" href="/login">Acceso</a>', html)
        self.assertIn("<li><a href=\"/login\">Acceso</a></li>", html)
        self.assertNotIn("Acceso ERP", html)
        self.assertNotIn('href="#diagnostico">Diagnóstico</a>', html)
        self.assertIn('class="btn cta-float" href="#diagnostico">Pedir diagnóstico</a>', html)

    def test_paginas_publicas_abren_sin_sesion(self) -> None:
        for ruta, texto in (
            ("/", "Diego Alejandro Paredes García"),
            ("/landing", "Diego Alejandro Paredes García"),
            ("/politica-de-datos", "Ley 1581 de 2012"),
        ):
            with self.subTest(ruta=ruta):
                respuesta = self.client.get(ruta)
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn(texto, respuesta.text)

    def test_politica_de_datos_es_ruta_publica_explicita(self) -> None:
        import permisos

        self.assertTrue(permisos.es_ruta_publica("/politica-de-datos"))
        self.assertFalse(permisos.es_ruta_publica("/politica-de-datos/x"))

    def test_fuentes_se_sirven_sin_sesion(self) -> None:
        for nombre in (
            "newsreader-latin.woff2",
            "newsreader-latin-italic.woff2",
            "public-sans-latin.woff2",
        ):
            respuesta = self.client.get(f"/static/fonts/{nombre}")
            self.assertEqual(respuesta.status_code, 200, nombre)

    def test_no_hay_endpoints_de_escritura_en_la_pagina_publica(self) -> None:
        for ruta in ("/landing", "/politica-de-datos", "/robots.txt", "/sitemap.xml"):
            self.assertEqual(self.client.post(ruta).status_code, 405, ruta)

    def test_seo_de_la_portada_sin_inventar_datos(self) -> None:
        import json
        import re

        respuesta = self.client.get("/")
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.text
        self.assertIn('lang="es-CO"', html)
        self.assertIn("<title>Cobro de cartera empresarial en Colombia | GestionLegal.co</title>", html)
        self.assertIn('rel="canonical" href="https://gestionlegal.co/"', html)
        self.assertIn('property="og:type" content="website"', html)
        self.assertIn('property="og:url" content="https://gestionlegal.co/"', html)
        self.assertIn('property="og:locale" content="es_CO"', html)
        self.assertIn('property="og:site_name" content="GestionLegal.co"', html)
        self.assertIn('name="twitter:card" content="summary"', html)
        self.assertIn("#2450E5", html)
        self.assertNotIn("#14452F", html)
        self.assertNotIn("#12372A", html)
        self.assertEqual(html.count("<h1"), 1)
        for texto in ("egresado", "licencia temporal", "L.T.", "testimonio", "aggregateRating"):
            self.assertNotIn(texto, html, texto)

        bloques = re.findall(
            r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
            html,
            flags=re.S,
        )
        datos = [json.loads(bloque) for bloque in bloques]
        por_tipo = {item["@type"]: item for item in datos}
        legal = por_tipo["LegalService"]
        self.assertEqual(legal["name"], "GestionLegal.co")
        self.assertEqual(legal["url"], "https://gestionlegal.co/")
        self.assertEqual(legal["email"], "notificacionesdiegoparedes@outlook.com")
        self.assertEqual(legal["telephone"], "+573202937064")
        self.assertEqual(legal["areaServed"], ["Colombia", "Pereira, Risaralda"])
        nombres = [
            oferta["itemOffered"]["name"]
            for oferta in legal["hasOfferCatalog"]["itemListElement"]
        ]
        self.assertIn("Recuperación de cartera vencida", nombres)
        self.assertIn("Propiedad horizontal", nombres)
        self.assertNotIn("review", legal)
        self.assertNotIn("streetAddress", json.dumps(legal))

        preguntas = por_tipo["FAQPage"]["mainEntity"]
        self.assertEqual(len(preguntas), 5)
        for pregunta in preguntas:
            self.assertEqual(pregunta["@type"], "Question")
            self.assertIn(f"<h3>{pregunta['name']}</h3>", html)
            self.assertIn(pregunta["acceptedAnswer"]["text"], html)

        self.assertGreaterEqual(_contraste("#ffffff", "#2450E5"), 4.5)
        self.assertGreaterEqual(_contraste("#2450E5", "#F5F3EE"), 4.5)
        self.assertGreaterEqual(_contraste("#2450E5", "#FFFFFF"), 4.5)
        self.assertGreaterEqual(_contraste("#2450E5", "#EEF2FF"), 4.5)

    def test_robots_y_sitemap_son_publicos(self) -> None:
        import permisos

        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.status_code, 200)
        self.assertIn("text/plain", robots.headers.get("content-type", ""))
        self.assertIn("Allow: /", robots.text)
        self.assertIn("Disallow: /login", robots.text)
        self.assertIn("Disallow: /dashboard", robots.text)
        self.assertIn("Disallow: /api/", robots.text)
        self.assertIn("Disallow: /consultas-web", robots.text)
        self.assertIn("Sitemap: https://gestionlegal.co/sitemap.xml", robots.text)

        mapa = self.client.get("/sitemap.xml")
        self.assertEqual(mapa.status_code, 200)
        self.assertIn("application/xml", mapa.headers.get("content-type", ""))
        self.assertIn("https://gestionlegal.co/", mapa.text)
        self.assertNotIn("/login", mapa.text)
        self.assertNotIn("/dashboard", mapa.text)

        self.assertTrue(permisos.es_ruta_publica("/robots.txt"))
        self.assertTrue(permisos.es_ruta_publica("/sitemap.xml"))
        self.assertFalse(permisos.es_ruta_publica("/robots.txt/extra"))


if __name__ == "__main__":
    unittest.main()
