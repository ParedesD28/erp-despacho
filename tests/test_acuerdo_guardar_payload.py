"""El acuerdo de pago debe enviar identificacion_deudor al guardar."""
from __future__ import annotations

import os
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

import agenda_service  # noqa: F401 — registra rutas de agenda
import main
import security
import session_store
import usuarios_service


DEUDOR_VISIBLE = "10030567 - LUIS ALEXANDER PIMIENTA GOMEZ"


class _FormularioAcuerdoParser(HTMLParser):
    """Arma el payload nativo del formulario /acuerdos/guardar."""

    def __init__(self, action: str = "/acuerdos/guardar"):
        super().__init__()
        self.action = action
        self._in_form = False
        self._depth = 0
        self.fields: dict[str, str] = {}
        self.field_ids: dict[str, str] = {}
        self._textarea_name: str | None = None
        self._select_name: str | None = None
        self._select_value: str | None = None
        self._select_first: str | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("action") == self.action and not self._in_form:
            self._in_form = True
            self._depth = 1
            return
        if not self._in_form:
            return
        if tag == "form":
            self._depth += 1
            return
        name = attrs.get("name")
        if tag == "input" and name:
            tipo = (attrs.get("type") or "text").lower()
            if tipo in {"submit", "button", "image", "reset"}:
                return
            self.fields[name] = attrs.get("value") or ""
            if attrs.get("id"):
                self.field_ids[attrs["id"]] = name
        elif tag == "textarea" and name:
            self._textarea_name = name
            self.fields.setdefault(name, "")
        elif tag == "select" and name:
            self._select_name = name
            self._select_value = None
            self._select_first = None
        elif tag == "option" and self._select_name:
            value = attrs.get("value")
            if value is None:
                value = ""
            if self._select_first is None:
                self._select_first = value
            if "selected" in attrs:
                self._select_value = value

    def handle_endtag(self, tag):
        if not self._in_form:
            return
        if tag == "textarea" and self._textarea_name:
            self._textarea_name = None
        if tag == "select" and self._select_name:
            self.fields[self._select_name] = (
                self._select_value
                if self._select_value is not None
                else (self._select_first or "")
            )
            self._select_name = None
        if tag == "form":
            self._depth -= 1
            if self._depth <= 0:
                self._in_form = False

    def handle_data(self, data):
        if self._textarea_name:
            self.fields[self._textarea_name] = (
                self.fields.get(self._textarea_name, "") + data
            )


def _payload_desde_html(html: str, valores: dict[str, str]) -> dict[str, str]:
    parser = _FormularioAcuerdoParser()
    parser.feed(html)
    payload = dict(parser.fields)
    payload.update(valores)
    return payload


class AcuerdoGuardarPayloadTests(unittest.TestCase):
    def test_formulario_agenda_incluye_identificacion_al_elegir_deudor(self):
        html = (ROOT / "templates" / "vencimientos.html").read_text(encoding="utf-8")
        html += (ROOT / "templates" / "partials" / "modal_acuerdo_pago.html").read_text(encoding="utf-8")
        self.assertIn('id="a-buscar"', html)
        self.assertIn('name="identificacion_deudor"', html)
        self.assertRegex(
            html,
            r'id="a-buscar"[^>]*name="identificacion_deudor"|name="identificacion_deudor"[^>]*id="a-buscar"',
        )

        payload = _payload_desde_html(
            html,
            {
                "identificacion_deudor": DEUDOR_VISIBLE,
                "valor_acordado": "4037000",
                "numero_cuotas": "3",
                "frecuencia": "MENSUAL",
                "fecha_compromiso": "2026-12-30",
                "observaciones": "",
            },
        )
        self.assertIn("identificacion_deudor", payload)
        self.assertEqual(payload["identificacion_deudor"], DEUDOR_VISIBLE)
        self.assertTrue(payload["identificacion_deudor"].startswith("10030567"))

    def test_formulario_expediente_incluye_identificacion_al_elegir_deudor(self):
        html = (ROOT / "templates" / "detalle_expediente_v4.html").read_text(
            encoding="utf-8"
        )
        self.assertIn('id="acuerdo-buscador"', html)
        self.assertRegex(
            html,
            r'id="acuerdo-buscador"[^>]*name="identificacion_deudor"|name="identificacion_deudor"[^>]*id="acuerdo-buscador"',
        )
        payload = _payload_desde_html(
            html, {"identificacion_deudor": DEUDOR_VISIBLE}
        )
        self.assertEqual(payload.get("identificacion_deudor"), DEUDOR_VISIBLE)


class _FakeCursor:
    def __init__(self):
        self.statements = []
        self._last_sql = ""

    def execute(self, sql, params=None):
        self._last_sql = " ".join(str(sql).split())
        self.statements.append((self._last_sql, params))

    def fetchone(self):
        sql = self._last_sql.lower()
        if "from contactos" in sql:
            return {
                "identificacion": "10030567",
                "nombre": "LUIS ALEXANDER PIMIENTA GOMEZ",
                "telefono": "",
            }
        if "to_regclass" in sql:
            return {"existe": False}
        if "returning id" in sql:
            return {"id": 77}
        return None

    def fetchall(self):
        return []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.released = False

    def cursor(self, **kwargs):
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def release(self):
        self.released = True


class AcuerdoGuardarHttpTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        session_store.reset_cache_for_tests()
        self.client = TestClient(main.app, follow_redirects=False)
        self.client.cookies.set(security.SESSION_COOKIE, security.sign_session("1"))
        self.usuario = {
            "id": 1,
            "nombre": "Admin",
            "email": "a@x.com",
            "activo": True,
            "perfil_codigo": "ADMIN",
            "perfil_nombre": "ADMIN",
            "password": "h",
        }
        self._patches = [
            patch.object(session_store, "esta_revocada", return_value=False),
            patch.object(
                usuarios_service, "obtener_usuario_por_id", return_value=self.usuario
            ),
            patch.object(agenda_service, "ensure_schema", return_value=None),
        ]
        for item in self._patches:
            item.start()
            self.addCleanup(item.stop)

    def _post(self, data):
        return self.client.post(
            "/acuerdos/guardar",
            data=data,
            headers={"referer": "http://testserver/vencimientos"},
        )

    def test_payload_con_deudor_no_cae_en_json_de_validacion(self):
        html = (ROOT / "templates" / "vencimientos.html").read_text(encoding="utf-8")
        html += (ROOT / "templates" / "partials" / "modal_acuerdo_pago.html").read_text(encoding="utf-8")
        payload = _payload_desde_html(
            html,
            {
                "identificacion_deudor": DEUDOR_VISIBLE,
                "valor_acordado": "4037000",
                "numero_cuotas": "3",
                "frecuencia": "MENSUAL",
                "fecha_compromiso": "2026-12-30",
            },
        )
        self.assertIn("identificacion_deudor", payload)
        self.assertTrue(str(payload["identificacion_deudor"]).strip())

        cursor = _FakeCursor()
        conn = _FakeConn(cursor)
        with patch.object(agenda_service.db, "get_connection", return_value=conn):
            with patch.object(
                main.expedientes_service, "_table_exists", return_value=False
            ):
                resp = self._post(payload)

        self.assertNotEqual(resp.status_code, 422)
        self.assertNotIn('"Field required"', resp.text)
        consultas_contacto = [
            params
            for sql, params in cursor.statements
            if params and "FROM contactos" in sql
        ]
        self.assertTrue(consultas_contacto, "el guardado debe buscar al deudor")
        self.assertEqual(consultas_contacto[0][0], "10030567")
        self.assertEqual(resp.status_code, 303)
        self.assertIn("Acuerdo", resp.headers.get("location") or "")

    def test_sin_deudor_redirige_con_error_en_espanol(self):
        resp = self._post(
            {
                "valor_acordado": "4037000",
                "numero_cuotas": "3",
                "frecuencia": "MENSUAL",
                "fecha_compromiso": "2026-12-30",
            }
        )
        self.assertEqual(resp.status_code, 303)
        location = resp.headers.get("location") or ""
        parsed = urlparse(location)
        self.assertEqual(parsed.path, "/vencimientos")
        error = parse_qs(parsed.query).get("error", [""])[0]
        self.assertIn("Seleccione una persona", unquote(error))
        self.assertNotIn("Field required", resp.text)
        self.assertNotIn("identificacion_deudor", resp.text)

    def test_validacion_html_no_muestra_json_crudo(self):
        resp = self._post(
            {
                "identificacion_deudor": "10030567",
                "valor_acordado": "4037000",
                "numero_cuotas": "3",
                "frecuencia": "MENSUAL",
                "fecha_compromiso": "",
            }
        )
        self.assertEqual(resp.status_code, 303)
        location = resp.headers.get("location") or ""
        self.assertTrue(location.startswith("/vencimientos?"))
        error = parse_qs(urlparse(location).query).get("error", [""])[0]
        self.assertIn("fecha", unquote(error).lower())
        self.assertNotEqual(resp.headers.get("content-type", "").split(";")[0], "application/json")
