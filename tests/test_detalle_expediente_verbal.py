"""Ficha jurídica sin obligación financiera y cabecera sin códigos crudos."""
from __future__ import annotations

import inspect
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

from jinja2 import Environment, FileSystemLoader

import etapas_procesales as ep
import expedientes_service
import fase2_catalogo as cat
import fechas_display
import permisos

E3 = ep.ETAPAS_PROCESALES[2]

_COLS = {
    "procesos": {"radicado_interno", "tipo_cartera", "etapa_actual"},
    "actuaciones": {
        "id",
        "radicado_interno",
        "fecha",
        "etapa",
        "descripcion",
        "usuario",
        "tipificacion_sugerida",
    },
}


class _QP(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _request():
    return SimpleNamespace(
        state=SimpleNamespace(
            permisos=list(permisos.permisos_de_perfil(permisos.PERFIL_ABOGADO)),
            perfil_codigo=permisos.PERFIL_ABOGADO,
        ),
        query_params=_QP(),
        url=SimpleNamespace(path="/expediente/EXP-0142"),
    )


def _proceso(**extra):
    base = {
        "radicado_interno": "EXP-0142",
        "tipo_cartera": "JURIDICO",
        "estado": "ACTIVO",
        "etapa_actual": "3. Admisión",
        "inmueble": {
            "conjunto_id": 7,
            "torre_apto": "2-14",
            "conjunto_residencial": "Los Almendros",
        },
        "inmueble_id": 9,
        "juzgado": "Juzgado 3 Civil del Circuito de Medellín",
        "naturaleza": "VERBAL",
        "tipo_tramite_codigo": "VERBAL",
        "tipo_tramite_nombre": cat.nombre_tipo("VERBAL"),
        "calidad": cat.CALIDAD_DEMANDANTE,
        "calidad_etiqueta": cat.ETIQUETA_CALIDAD[cat.CALIDAD_DEMANDANTE],
        "radicado_rama": "05001310300320260014500",
        "estado_rama": None,
        "pretensiones": 7717730,
        "abogado_asignado": "Ana Gómez",
        "abogado_id": 1,
        "medidas_cautelares": "Embargo de remanentes",
        "propietarios_inmueble": [],
    }
    base.update(extra)
    return base


def _actuacion():
    return {
        "id": 50,
        "actuacion_id": 12,
        "fecha": date(2026, 3, 2),
        "etapa": "3. Admisión",
        "descripcion": "Se admite la demanda verbal",
        "es_manual": True,
        "origen": "manual",
        "responsable": "Juzgado",
    }


def render_detalle(**overrides) -> str:
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")))
    import fechas_display

    fechas_display.instalar(env)
    ctx = {
        "request": _request(),
        "proceso": _proceso(),
        "demandantes": [
            {
                "nombre": "Conjunto Residencial Los Almendros",
                "identificacion": "805001157",
                "tipo_identificacion": "NIT",
            }
        ],
        "demandados": [
            {"nombre": "Carlos Pérez", "identificacion": "42016719", "tipo_identificacion": "CC"},
            {"nombre": "Laura Mejía", "identificacion": "1032456789", "tipo_identificacion": "CC"},
        ],
        "obligaciones": [],
        "obligacion_principal": None,
        "contactos": [],
        "abogados": [{"id": 1, "nombre": "Ana Gómez"}],
        "actuaciones": [_actuacion()],
        "timeline": [_actuacion()],
        "tramos_reloj": [],
        "reloj": {"duenio": "Abogado", "dias": 25, "nos_toca": True, "alerta": ""},
        "reloj_tipo": {
            "duenio": "Contraparte",
            "nos_toca": False,
            "texto": "Contestación",
            "aviso_121": "Oportunidad: el juzgado superó el año del art. 121. Se puede pedir.",
        },
        "totales_reloj": {"despacho": 4, "firma": 2},
        "etapas_actuacion": ["3. Admisión", "4. Medidas Cautelares"],
        "alertas_expediente": [],
        "tareas_proceso": [],
        "usuarios_tareas": [],
        "acuerdos_crm": [],
        "audit_ediciones": [],
        "conjuntos": [],
        "inmueble_bloque": "2",
        "inmueble_apartamento": "14",
        "demandante_ids": {"900111222"},
        "demandado_ids": {"71222333"},
    }
    ctx.update(overrides)
    return env.get_template("detalle_expediente_v4.html").render(**ctx)


def _cabecera(html: str) -> str:
    return html.split('id="cabecera-expediente"', 1)[1].split("</section>", 1)[0]


class _ActCursor:
    def __init__(self):
        self.proceso = {"tipo_cartera": "JURIDICO", "etapa_actual": None}
        self.actuaciones = []
        self._next = 1
        self._res = []
        self.rowcount = 0
        self.sqls = []

    def execute(self, sql, params=None):
        s = " ".join(sql.split())
        self.sqls.append(s)
        if "obligacion" in s.lower():
            raise AssertionError(f"SQL de obligación inesperado: {s}")
        self._res = []
        if s.startswith("SELECT tipo_cartera"):
            self._res = [(self.proceso["tipo_cartera"],)]
        elif "FOR UPDATE" in s:
            self._res = [(1,)]
        elif s.startswith("SELECT etapa FROM actuaciones"):
            self._res = [(a["etapa"],) for a in self.actuaciones]
        elif s.startswith("UPDATE procesos SET etapa_actual"):
            self.proceso["etapa_actual"] = params[0]
        elif s.startswith("INSERT INTO actuaciones"):
            cols = [c.strip() for c in s.split("(", 1)[1].split(")", 1)[0].split(",")]
            row = dict(zip(cols, params))
            row["id"] = self._next
            self._next += 1
            self.actuaciones.append(row)
            self._res = [(row["id"],)]
        elif s.startswith("UPDATE actuaciones SET"):
            set_part = s.split("SET", 1)[1].split("WHERE", 1)[0]
            cols = [p.split("=")[0].strip() for p in set_part.split(",")]
            aid, rad = params[len(cols)], params[len(cols) + 1]
            hits = [
                a
                for a in self.actuaciones
                if a["id"] == aid and a.get("radicado_interno") == rad
            ]
            self.rowcount = 0
            if hits:
                for i, col in enumerate(cols):
                    hits[0][col] = params[i]
                self.rowcount = 1
        else:
            raise AssertionError(f"SQL inesperado: {s}")

    def fetchone(self):
        return self._res[0] if self._res else None

    def fetchall(self):
        return list(self._res)


class VerbalSinObligacionTests(unittest.TestCase):
    def test_la_ficha_no_muestra_obligacion_ni_tarjeta_blanca(self):
        detalle = (ROOT / "templates" / "detalle_expediente_v4.html").read_text(encoding="utf-8")
        self.assertNotIn("Obligación financiera", detalle)
        self.assertNotIn("{% if obligacion_principal %}", detalle)
        self.assertNotIn("Reloj del tipo", detalle)
        self.assertNotIn("Nuestro cliente", detalle)
        self.assertIn("Memoria del expediente", detalle)
        self.assertLess(detalle.index('id="cabecera-expediente"'), detalle.index("Memoria del expediente"))

    def test_verbal_muestra_memoria_y_permite_registrar(self):
        html = render_detalle()
        self.assertNotIn("Obligación financiera", html)
        self.assertIn("Memoria del expediente", html)
        self.assertIn("Se admite la demanda verbal", html)
        self.assertIn("＋ Actuación", html)
        self.assertIn('id="act-modal"', html)
        self.assertIn('action="/actuacion/nueva"', html)
        self.assertIn('id="act-edit-modal"', html)
        self.assertIn('action="/actuacion/editar"', html)
        self.assertIn("Despacho", html)
        self.assertIn("Radicado Rama", html)
        self.assertIn("Pretensiones", html)
        self.assertIn(">Abogado<", html)
        self.assertIn("Reloj Parte vs Juzgado", html)
        self.assertIn("Medidas cautelares", html)
        self.assertIn(">CRM<", html)
        self.assertIn("Juzgado 3 Civil del Circuito de Medellín", html)
        modal = html.split('id="act-modal"', 1)[1].split('id="act-edit-modal"', 1)[0]
        self.assertIn('name="radicado_interno" value="EXP-0142"', modal)
        self.assertIn('name="fecha"', modal)
        self.assertIn('name="etapa"', modal)
        self.assertIn('name="descripcion"', modal)

    def test_tutela_restitucion_e_insolvencia_tambien_muestran_memoria(self):
        casos = (
            ("TUTELA", cat.CALIDAD_ACCIONANTE, "EXP-0201"),
            ("RESTITUCION", cat.CALIDAD_DEMANDANTE, "EXP-0202"),
            ("INSOLVENCIA_PNNC", cat.CALIDAD_DEUDOR, "EXP-0203"),
        )
        for codigo, calidad, radicado in casos:
            html = render_detalle(
                proceso=_proceso(
                    radicado_interno=radicado,
                    tipo_tramite_codigo=codigo,
                    tipo_tramite_nombre=cat.nombre_tipo(codigo),
                    calidad=calidad,
                    calidad_etiqueta=cat.ETIQUETA_CALIDAD[calidad],
                    naturaleza="VERBAL",
                )
            )
            self.assertNotIn("Obligación financiera", html, codigo)
            self.assertIn("Memoria del expediente", html, codigo)
            self.assertIn("＋ Actuación", html, codigo)
            self.assertIn(cat.nombre_tipo(codigo), _cabecera(html), codigo)
            self.assertIn(cat.ETIQUETA_CALIDAD[calidad], _cabecera(html), codigo)
            self.assertNotIn(codigo, _cabecera(html), codigo)
            self.assertNotIn(calidad, _cabecera(html), codigo)


class CabeceraLegibleTests(unittest.TestCase):
    def test_tipo_y_calidad_legibles_sin_duplicar_partes_ni_reloj(self):
        html = render_detalle()
        cab = _cabecera(html)
        antes = html.split('id="cabecera-expediente"', 1)[0]
        self.assertIn("Verbal civil o comercial", cab)
        self.assertIn("Apoderado del demandante o ejecutante", cab)
        self.assertIn("JURÍDICO", cab)
        self.assertNotIn("VERBAL", cab)
        self.assertNotIn("DEMANDANTE_EJECUTANTE", cab)
        self.assertNotIn("EJECUTIVO_PH", cab)
        self.assertNotIn("Nuestro cliente", html)
        self.assertNotIn("Reloj del tipo", html)
        self.assertNotIn("Conjunto Residencial Los Almendros", antes)
        self.assertNotIn("Carlos Pérez", antes)
        self.assertEqual(cab.count("Conjunto Residencial Los Almendros"), 1)
        self.assertEqual(cab.count("Carlos Pérez"), 1)
        self.assertIn("Cliente / Demandante", cab)
        self.assertIn("Demandado(s)", cab)
        self.assertIn("text-sky-300", cab)
        self.assertIn("text-rose-300", cab)
        self.assertIn("NIT 805001157", cab)
        self.assertIn("CC 42016719", cab)
        self.assertIn("CC 1032456789", cab)
        self.assertIn("Laura Mejía", cab)
        self.assertNotIn("|", cab)
        self.assertIn("$7.717.730", cab)
        self.assertNotIn("$7717730", html)
        self.assertIn("lg:grid-cols-4", cab)
        self.assertIn("bg-slate-800/80", cab)
        self.assertNotIn("bg-white", cab)
        self.assertIn("Juzgado 3 Civil del Circuito de Medellín", cab)
        self.assertIn("Ana Gómez", cab)
        self.assertIn("05001310300320260014500", cab)
        self.assertEqual(cab.count("Dueño ahora"), 1)
        self.assertIn("Abogado · 25 d", cab)
        self.assertNotIn(">Contraparte<", cab)
        self.assertIn(
            "Oportunidad: el juzgado superó el año del art. 121. Se puede pedir.",
            cab,
        )
        self.assertEqual(
            cab.count("Oportunidad: el juzgado superó el año del art. 121. Se puede pedir."),
            1,
        )

    def test_calidad_de_defensa_etiqueta_cliente_y_contraparte(self):
        html = render_detalle(
            proceso=_proceso(
                calidad=cat.CALIDAD_DEMANDADO,
                calidad_etiqueta=cat.ETIQUETA_CALIDAD[cat.CALIDAD_DEMANDADO],
            ),
            reloj_tipo=None,
        )
        cab = _cabecera(html)
        self.assertIn("Apoderado del demandado o ejecutado", cab)
        self.assertIn("Cliente / Demandante", cab)
        self.assertIn("Demandado(s)", cab)
        self.assertNotIn("DEMANDADO_EJECUTADO", cab)
        self.assertEqual(cab.count("Conjunto Residencial Los Almendros"), 1)
        self.assertEqual(cab.count("Carlos Pérez"), 1)
        self.assertNotIn("art. 121", cab)

    def test_sin_nombre_legible_no_imprime_el_codigo(self):
        html = render_detalle(
            proceso=_proceso(
                tipo_tramite_nombre="",
                calidad_etiqueta="",
                tipo_tramite_codigo="VERBAL",
                calidad="DEMANDANTE_EJECUTANTE",
            )
        )
        cab = _cabecera(html)
        self.assertNotIn("VERBAL", cab)
        self.assertNotIn("DEMANDANTE_EJECUTANTE", cab)
        self.assertIn("Cliente / Demandante", cab)

    def test_la_vista_rellena_nombres_desde_el_catalogo(self):
        import main

        src = inspect.getsource(main.detalle_expediente)
        self.assertIn('proceso["tipo_tramite_nombre"] = _tramite.nombre_tipo(', src)
        self.assertIn('proceso["calidad_etiqueta"] = _tramite.ETIQUETA_CALIDAD.get(', src)
        self.assertEqual(cat.nombre_tipo("VERBAL"), "Verbal civil o comercial")
        self.assertEqual(
            cat.ETIQUETA_CALIDAD[cat.CALIDAD_DEMANDANTE],
            "Apoderado del demandante o ejecutante",
        )
        self.assertEqual(
            cat.nombre_tipo("EJECUTIVO_PH"),
            "Ejecutivo de propiedad horizontal",
        )


class EjecutivoConObligacionTests(unittest.TestCase):
    def test_ejecutivo_ph_conserva_obligacion_y_memoria(self):
        html = render_detalle(
            proceso=_proceso(
                radicado_interno="EXP-0301",
                tipo_tramite_codigo="EJECUTIVO_PH",
                tipo_tramite_nombre=cat.nombre_tipo("EJECUTIVO_PH"),
                naturaleza="EJECUTIVO",
                calidad=cat.CALIDAD_DEMANDANTE,
                calidad_etiqueta=cat.ETIQUETA_CALIDAD[cat.CALIDAD_DEMANDANTE],
            ),
            obligacion_principal={
                "id": 44,
                "tipo_obligacion_nombre": "Cuotas de administración",
                "tipo_obligacion_codigo": "CUOTAS_ADMINISTRACION",
                "numero_documento": "CERT-9",
                "fuente_saldo": "CERTIFICADO",
                "estado": "ACTIVA",
            },
            obligaciones=[{"id": 44}],
        )
        cab = _cabecera(html)
        self.assertIn("Ejecutivo de propiedad horizontal", cab)
        self.assertIn("Apoderado del demandante o ejecutante", cab)
        self.assertNotIn("EJECUTIVO_PH", cab)
        self.assertNotIn("DEMANDANTE_EJECUTANTE", cab)
        self.assertNotIn("Obligación financiera", html)
        self.assertNotIn("Cuotas de administración", html)
        self.assertIn("Liquidar", html)
        self.assertIn("Memoria del expediente", html)
        self.assertIn("Se admite la demanda verbal", html)
        self.assertIn("＋ Actuación", html)
        self.assertIn('id="act-modal"', html)
        self.assertIn("Reloj Parte vs Juzgado", html)
        self.assertIn("Medidas cautelares", html)
        self.assertIn(">CRM<", html)
        self.assertLess(html.index('id="cabecera-expediente"'), html.index("Memoria del expediente"))
        self.assertIn("$7.717.730", cab)
        self.assertEqual(cab.count("Dueño ahora"), 1)
        self.assertNotIn("Reloj del tipo", html)


class FormatoCabeceraTests(unittest.TestCase):
    def test_pretensiones_usan_punto_de_miles(self):
        self.assertEqual(fechas_display.formatear_pesos(7717730), "$7.717.730")
        self.assertEqual(fechas_display.formatear_pesos("7.717.730"), "$7.717.730")
        self.assertEqual(fechas_display.formatear_pesos("85.000.000"), "$85.000.000")
        self.assertEqual(fechas_display.formatear_pesos(None), "$0")
        self.assertNotIn(",", fechas_display.formatear_pesos(7717730))

    def test_identificacion_con_tipo_o_numero_limpio(self):
        self.assertEqual(
            fechas_display.etiqueta_identificacion(
                {"identificacion": "42016719", "tipo_identificacion": "CC"}
            ),
            "CC 42016719",
        )
        self.assertEqual(
            fechas_display.etiqueta_identificacion(
                {"identificacion": "805001157", "tipo_identificacion": "NIT"}
            ),
            "NIT 805001157",
        )
        self.assertEqual(
            fechas_display.etiqueta_identificacion(
                {"identificacion": "900111222-1"}
            ),
            "NIT 900111222-1",
        )
        self.assertEqual(
            fechas_display.etiqueta_identificacion(
                {"identificacion": "71222333", "tipo": "Contraparte"}
            ),
            "71222333",
        )

    def test_reparto_pendiente_sale_en_ambar(self):
        html = render_detalle(
            proceso=_proceso(radicado_rama="", estado_rama="PENDIENTE_REPARTO")
        )
        cab = _cabecera(html)
        self.assertIn("PENDIENTE DE REPARTO", cab)
        self.assertIn("text-amber-300", cab)
        self.assertNotIn("NO APLICA", cab)


class ActuacionesSinObligacionTests(unittest.TestCase):
    def setUp(self):
        p1 = patch("expedientes_service._cols", new=lambda cur, table: set(_COLS[table]))
        p2 = patch(
            "expedientes_service._table_exists",
            new=lambda cur, table: table in _COLS,
        )
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)

    def test_crear_y_editar_verbal_no_exige_obligacion(self):
        cur = _ActCursor()
        aid = expedientes_service.registrar_actuacion(
            cur,
            "EXP-VERBAL",
            fecha="2026-04-01",
            etapa=E3,
            descripcion="Se admite la demanda verbal",
        )
        self.assertEqual(aid, 1)
        self.assertEqual(cur.actuaciones[0]["radicado_interno"], "EXP-VERBAL")
        self.assertEqual(cur.actuaciones[0]["descripcion"], "Se admite la demanda verbal")
        self.assertEqual(cur.proceso["etapa_actual"], E3)
        ok = expedientes_service.actualizar_actuacion(
            cur,
            "EXP-VERBAL",
            aid,
            fecha="2026-04-02",
            etapa=E3,
            descripcion="Admisión corregida",
        )
        self.assertTrue(ok)
        self.assertEqual(cur.actuaciones[0]["descripcion"], "Admisión corregida")
        self.assertTrue(cur.sqls)
        self.assertFalse(any("obligacion" in s.lower() for s in cur.sqls))

    def test_rutas_no_consultan_obligacion_principal(self):
        import main

        nueva = inspect.getsource(main.nueva_actuacion)
        editar = inspect.getsource(main.editar_actuacion)
        alta = inspect.getsource(expedientes_service.registrar_actuacion)
        cambio = inspect.getsource(expedientes_service.actualizar_actuacion)
        for bloque in (nueva, editar, alta, cambio):
            self.assertNotIn("obligacion_principal", bloque)
            self.assertNotIn("obligaciones", bloque.lower())


if __name__ == "__main__":
    unittest.main()
