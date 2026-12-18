"""El diagnóstico de cartera se valida y se guarda sin abrir el correo del visitante."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

import consultas_web
import permisos


def _datos(**cambios):
    base = {
        "nombre": "Comercial La 14",
        "contacto": "320 111 2233",
        "tipo": "Empresa o comercio",
        "deudores": "6 a 20",
        "monto": "5 a 20 millones",
        "soportes": ["Facturas", "Pagarés"],
        "antiguedad": "3 a 12 meses",
        "nota": "Clientes del centro de Pereira.",
        "via": "Con ambos",
        "ciudad": "",
        "autorizacion": "si",
    }
    base.update(cambios)
    return base


class _Cursor:
    def __init__(self, fila=None, filas=None):
        self.fila = fila
        self.filas = filas or []
        self.sql = ""
        self.params = None

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = params

    def fetchone(self):
        return self.fila

    def fetchall(self):
        return self.filas

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _Conn:
    def __init__(self, cursor):
        self.cursor_obj = cursor
        self.liberada = False

    def cursor(self, **_kwargs):
        return self.cursor_obj

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def release(self):
        self.liberada = True


class ValidacionTests(unittest.TestCase):
    def test_acepta_whatsapp_o_correo(self):
        por_telefono = consultas_web.validar(_datos())
        self.assertEqual(por_telefono["contacto"], "320 111 2233")
        self.assertEqual(por_telefono["soportes"], "Facturas, Pagarés")
        self.assertEqual(por_telefono["via_soportes"], "Con ambos")
        self.assertEqual(por_telefono["ciudad"], "")

    def test_guarda_ciudad_y_soportes_nuevos(self):
        limpio = consultas_web.validar(_datos(
            ciudad="Dosquebradas",
            via="Sin documento firmado (remisiones, comprobantes, conversaciones)",
            soportes=["Remisiones o comprobantes", "Correos o mensajes", "Otro"],
        ))
        self.assertEqual(limpio["ciudad"], "Dosquebradas")
        self.assertIn("Remisiones o comprobantes", limpio["soportes"])
        self.assertIn("Correos o mensajes", limpio["soportes"])
        por_correo = consultas_web.validar(_datos(contacto="gerencia@la14.example"))
        self.assertEqual(por_correo["contacto"], "gerencia@la14.example")

    def test_rechaza_contacto_inutil_y_soporte_vacio(self):
        with self.assertRaises(consultas_web.ConsultaInvalida):
            consultas_web.validar(_datos(contacto="hola"))
        with self.assertRaises(consultas_web.ConsultaInvalida):
            consultas_web.validar(_datos(soportes=[]))
        with self.assertRaises(consultas_web.ConsultaInvalida):
            consultas_web.validar(_datos(autorizacion=""))

    def test_no_acepta_montos_fuera_de_la_lista(self):
        with self.assertRaises(consultas_web.ConsultaInvalida):
            consultas_web.validar(_datos(monto="exactamente 123456789"))

    def test_las_opciones_estan_en_la_pagina_publica(self):
        html = (ROOT / "templates" / "landing_gestionlegal.html").read_text(encoding="utf-8")
        for grupo in (
            consultas_web.TIPOS,
            consultas_web.DEUDORES,
            consultas_web.MONTOS,
            consultas_web.SOPORTES,
            consultas_web.VIAS,
            consultas_web.ANTIGUEDAD,
        ):
            for opcion in grupo:
                self.assertIn(opcion, html, opcion)


class CupoTests(unittest.TestCase):
    def setUp(self):
        consultas_web.reiniciar_cupos()

    def test_bloquea_el_noveno_envio_en_la_misma_hora(self):
        for _ in range(consultas_web._TOPE):
            self.assertTrue(consultas_web.cupo_disponible("1.2.3.4", ahora=100))
        self.assertFalse(consultas_web.cupo_disponible("1.2.3.4", ahora=100))
        self.assertTrue(consultas_web.cupo_disponible("1.2.3.4", ahora=100 + consultas_web._VENTANA_SEG + 1))


class GuardarTests(unittest.TestCase):
    def test_inserta_parametros_y_devuelve_el_id(self):
        cursor = _Cursor(fila={"id": 15})
        conn = _Conn(cursor)
        with patch.object(consultas_web.db, "get_connection", return_value=conn):
            nuevo = consultas_web.guardar(consultas_web.validar(_datos()))
        self.assertEqual(nuevo, 15)
        self.assertIn("INSERT INTO consultas_web", cursor.sql)
        self.assertNotIn(cursor.params[1], cursor.sql)
        self.assertTrue(conn.liberada)

    def test_listar_no_mezcla_otras_tablas(self):
        cursor = _Cursor(filas=[{
            "id": 3,
            "creado_en": None,
            "tipo": "Empresa o comercio",
            "nombre": "Panadería",
            "contacto": "3001234567",
            "deudores": "1 a 5",
            "monto": "Menos de 5 millones",
            "soportes": "Facturas",
            "antiguedad": "Menos de 3 meses",
            "nota": None,
        }])
        conn = _Conn(cursor)
        with patch.object(consultas_web.db, "get_connection", return_value=conn):
            filas = consultas_web.listar()
        self.assertIn("FROM consultas_web", cursor.sql)
        self.assertNotIn("contactos", cursor.sql.lower())
        self.assertEqual(filas[0]["respuesta"], "https://wa.me/573001234567")
        self.assertTrue(conn.liberada)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient

        import main

        cls.client = TestClient(main.app, follow_redirects=False)

    def setUp(self):
        consultas_web.reiniciar_cupos()

    def _enviar(self, **cambios):
        return self.client.post(
            "/diagnostico-cartera",
            data=_formulario_plano(**cambios),
            headers={"Accept": "application/json"},
        )

    def test_la_ruta_es_publica_y_el_listado_no(self):
        self.assertTrue(permisos.es_ruta_publica("/diagnostico-cartera"))
        self.assertFalse(permisos.es_ruta_publica("/diagnostico-cartera/extra"))
        self.assertFalse(permisos.es_ruta_publica("/consultas-web"))
        cliente = permisos.permisos_de_perfil(permisos.PERFIL_CLIENTE)
        self.assertTrue(permisos.denegar_acceso(cliente, "GET", "/consultas-web"))
        abogado = permisos.permisos_de_perfil(permisos.PERFIL_ABOGADO)
        self.assertFalse(permisos.denegar_acceso(abogado, "GET", "/consultas-web"))

    def test_guarda_sin_mailto_y_rechaza_otro_sitio(self):
        with patch.object(consultas_web, "guardar", return_value=4) as guardar:
            bueno = self._enviar()
        self.assertEqual(bueno.status_code, 200, bueno.text)
        self.assertTrue(bueno.json()["ok"])
        self.assertIn("Recibimos el diagnóstico", bueno.json()["mensaje"])
        guardar.assert_called_once()

        cruzado = self.client.post(
            "/diagnostico-cartera",
            data={"nombre": "X"},
            headers={"Accept": "application/json", "Origin": "https://otro-sitio.example"},
        )
        self.assertEqual(cruzado.status_code, 403)

    def test_el_honeypot_no_guarda(self):
        with patch.object(consultas_web, "guardar") as guardar:
            resp = self._enviar(sitio_web="https://spam.example")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["ok"])
        guardar.assert_not_called()

    def test_sin_base_de_datos_responde_con_whatsapp(self):
        with patch.object(consultas_web, "guardar", side_effect=RuntimeError("db")):
            resp = self._enviar()
        self.assertEqual(resp.status_code, 503)
        self.assertIn("320 293 7064", resp.json()["mensaje"])
        self.assertNotIn("RuntimeError", resp.text)

    def test_sin_sesion_el_listado_pide_login(self):
        resp = self.client.get("/consultas-web")
        self.assertIn(resp.status_code, (302, 303))
        self.assertIn("/login", resp.headers.get("location", ""))

    def test_el_formulario_html_sigue_siendo_legible_sin_javascript(self):
        with patch.object(consultas_web, "guardar", return_value=9):
            resp = self.client.post("/diagnostico-cartera", data=_formulario_plano())
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Diagnóstico recibido", resp.text)
        self.assertIn("text/html", resp.headers.get("content-type", ""))


def _formulario_plano(**cambios):
    datos = _datos(**cambios)
    datos["soporte"] = datos.pop("soportes")
    return datos


if __name__ == "__main__":
    unittest.main()
