"""Fase 3: un solo tipo y calidad, alimentos, radicación y reloj del listado."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

import etapas_procesales as ep
import fase2_catalogo as cat
import migrate
import plazos_procesales as pp
import radicacion_service
import reloj_listado


class _Req:
    class state:
        permisos = []

    class url:
        path = "/expedientes"

    class query_params:
        error = None
        mensaje = None


class _FakeCursor:
    def __init__(self):
        self.statements = []
        self._fetchone_queue = []
        self._fetchall_queue = []

    def execute(self, sql, params=None):
        normalized = " ".join(str(sql).split())
        self.statements.append((normalized, params))
        if "pg_advisory_xact_lock" in normalized:
            return
        if "MAX(CAST(SUBSTRING(radicado_interno" in normalized:
            self._fetchone_queue.append({"max": 17})
            return
        if "FROM contactos" in normalized and "WHERE identificacion IN" in normalized:
            self._fetchall_queue.append(
                [
                    {"id": 1, "identificacion": "800", "nombre": "ACREEDOR"},
                    {"id": 2, "identificacion": "900", "nombre": "DEUDOR"},
                ]
            )
            return

    def fetchone(self):
        if self._fetchone_queue:
            return self._fetchone_queue.pop(0)
        return None

    def fetchall(self):
        if self._fetchall_queue:
            return self._fetchall_queue.pop(0)
        return []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.released = False

    def cursor(self, cursor_factory=None):
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def release(self):
        self.released = True


class ClasificacionTests(unittest.TestCase):
    def test_alimentos_deriva_ejecutivo_y_conserva_flags(self):
        fila = next(t for t in cat.TIPOS if t["codigo"] == "EJECUTIVO_ALIMENTOS")
        self.assertEqual(fila["nombre"], "Ejecutivo de alimentos")
        self.assertTrue(fila["plazos_automaticos"])
        self.assertTrue(fila["aplica_317"])
        self.assertTrue(fila["activo"])
        self.assertEqual(cat.naturaleza_de_tipo("EJECUTIVO_ALIMENTOS"), "EJECUTIVO")
        self.assertEqual(cat.plazo("EJECUTIVO_ALIMENTOS", "EXCEPCIONES")["dias"], 10)
        self.assertIn("Ejecutivo de alimentos", [t["nombre"] for t in cat.opciones_tramite()])

    def test_verbal_restitucion_y_tutela_no_se_vuelven_ejecutivo(self):
        for codigo in ("VERBAL", "RESTITUCION", "TUTELA", "INSOLVENCIA_PNNC"):
            self.assertEqual(cat.naturaleza_de_tipo(codigo), "VERBAL", codigo)
        self.assertEqual(cat.naturaleza_de_tipo("MONITORIO"), "EJECUTIVO")
        self.assertIsNone(cat.naturaleza_de_tipo("NO_EXISTE"))

    def test_crear_alimentos_y_editar_calidad(self):
        creado = cat.preparar_clasificacion(
            tipo_tramite_codigo="ejecutivo_alimentos",
            calidad="demandante_ejecutante",
            naturaleza="VERBAL",
            tipo_obligacion_codigo="PAGARE",
            exigir_tramite=True,
        )
        self.assertEqual(creado["naturaleza"], "EJECUTIVO")
        self.assertEqual(creado["tipo_tramite_codigo"], "EJECUTIVO_ALIMENTOS")
        self.assertEqual(creado["calidad"], "DEMANDANTE_EJECUTANTE")

        editado = cat.preparar_clasificacion(
            tipo_tramite_codigo="EJECUTIVO_ALIMENTOS",
            calidad="DEMANDADO_EJECUTADO",
            tipo_obligacion_codigo="PAGARE",
            exigir_tramite=True,
        )
        self.assertEqual(editado["calidad"], "DEMANDADO_EJECUTADO")
        self.assertEqual(editado["naturaleza"], "EJECUTIVO")

    def test_cuotas_solo_con_ejecutivo_ph_y_tutela_no_acepta_demandante(self):
        with self.assertRaises(ValueError):
            cat.preparar_clasificacion(
                tipo_tramite_codigo="EJECUTIVO_PH",
                calidad="DEMANDANTE_EJECUTANTE",
                tipo_obligacion_codigo="PAGARE",
                exigir_tramite=True,
            )
        with self.assertRaises(ValueError):
            cat.preparar_clasificacion(
                tipo_tramite_codigo="EJECUTIVO_SINGULAR",
                calidad="DEMANDANTE_EJECUTANTE",
                tipo_obligacion_codigo="CUOTAS_ADMINISTRACION",
                exigir_tramite=True,
            )
        with self.assertRaises(ValueError):
            cat.preparar_clasificacion(
                tipo_tramite_codigo="TUTELA",
                calidad="DEMANDANTE_EJECUTANTE",
                exigir_tramite=True,
            )
        tutela = cat.preparar_clasificacion(
            tipo_tramite_codigo="TUTELA",
            calidad="ACCIONANTE",
            exigir_tramite=True,
        )
        self.assertEqual(tutela["naturaleza"], "VERBAL")

    def test_sin_tipo_se_conserva_la_naturaleza_vieja(self):
        previo = cat.preparar_clasificacion(naturaleza="ejECUTIVO")
        self.assertEqual(previo["naturaleza"], "EJECUTIVO")
        self.assertEqual(previo["tipo_tramite_codigo"], "")
        with self.assertRaises(ValueError):
            cat.preparar_clasificacion(exigir_tramite=True)

    def test_sugerencia_de_lo_que_ya_existe(self):
        self.assertEqual(
            cat.sugerir_tipo_inicial({}, {"tipo_obligacion_codigo": "CUOTAS_ADMINISTRACION"}),
            "EJECUTIVO_PH",
        )
        self.assertEqual(
            cat.sugerir_tipo_inicial({}, {"tipo_obligacion_codigo": "LETRA_CAMBIO"}),
            "EJECUTIVO_SINGULAR",
        )
        self.assertEqual(cat.sugerir_tipo_inicial({"naturaleza": "VERBAL"}, None), "VERBAL")
        self.assertEqual(cat.sugerir_tipo_inicial({"naturaleza": "EJECUTIVO"}, None), "")


class RadicarYEditarTests(unittest.TestCase):
    def test_radicar_alimentos_guarda_tipo_calidad_y_naturaleza_ejecutiva(self):
        cur = _FakeCursor()
        conn = _FakeConn(cur)
        vistos = {}

        def tipo_proceso(cursor, codigo):
            vistos["naturaleza"] = codigo
            return {"id": 4, "codigo": codigo}

        with patch.object(radicacion_service.db, "get_connection", return_value=conn):
            with patch.object(radicacion_service.catalogos_service, "obtener_tipo_proceso", side_effect=tipo_proceso):
                with patch.object(
                    radicacion_service.catalogos_service,
                    "obtener_tipo_obligacion",
                    return_value={
                        "id": 9,
                        "codigo": "PAGARE",
                        "requiere_conjunto": False,
                        "requiere_inmueble": False,
                        "requiere_documento": True,
                    },
                ):
                    with patch.object(
                        radicacion_service.expedientes_service,
                        "_cols",
                        return_value={
                            "radicado_interno", "radicado_rama", "estado_rama", "tipo_cartera",
                            "tipo_proceso_id", "naturaleza", "etapa_actual", "juzgado", "estado",
                            "inmueble_id", "pretensiones", "medidas_cautelares", "abogado_id",
                            "tipo_tramite_codigo", "tipo_tramite_motivo", "calidad", "calidad_motivo",
                        },
                    ):
                        with patch.object(radicacion_service.expedientes_service, "_table_exists", return_value=True):
                            with patch.object(radicacion_service.obligaciones_service, "crear_obligacion", return_value=50):
                                with patch.object(radicacion_service.obligaciones_service, "vincular_partes_obligacion"):
                                    with patch.object(radicacion_service.obligaciones_service, "vincular_obligacion_a_proceso"):
                                        resultado = radicacion_service.radicar_proceso(
                                            naturaleza="VERBAL",
                                            tipo_obligacion_codigo="PAGARE",
                                            tipo_cartera="PREJURIDICO",
                                            radicado_rama="",
                                            juzgado=None,
                                            apto="",
                                            conjunto_id_raw="",
                                            conjunto_nombre="",
                                            abogado_id=None,
                                            medidas="",
                                            pretensiones=0,
                                            capital_titulo=1500000,
                                            documento_referencia="AL-1",
                                            fecha_exigibilidad="",
                                            demandantes=["800"],
                                            nuevos_dem=[],
                                            demandados=["900"],
                                            nuevos_ddo=[],
                                            tipo_tramite_codigo="EJECUTIVO_ALIMENTOS",
                                            calidad="DEMANDANTE_EJECUTANTE",
                                        )

        self.assertEqual(vistos["naturaleza"], "EJECUTIVO")
        self.assertEqual(resultado["naturaleza"], "EJECUTIVO")
        self.assertEqual(resultado["tipo_tramite_codigo"], "EJECUTIVO_ALIMENTOS")
        self.assertEqual(resultado["calidad"], "DEMANDANTE_EJECUTANTE")
        self.assertTrue(conn.released)
        insert = next(params for sql, params in cur.statements if sql.startswith("INSERT INTO procesos"))
        self.assertIn("EJECUTIVO_ALIMENTOS", insert)
        self.assertIn("DEMANDANTE_EJECUTANTE", insert)
        self.assertIn("EJECUTIVO", insert)
        self.assertIn(4, insert)

    def test_la_edicion_deriva_naturaleza_antes_de_validar_la_obligacion(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        bloque = source.split("async def guardar_expediente_estructurado", 1)[1].split(
            "def _exigir_tabla_proceso_inactivaciones", 1
        )[0]
        self.assertLess(
            bloque.find("preparar_clasificacion"),
            bloque.find('if naturaleza == "EJECUTIVO" and not obligaciones_actuales'),
        )
        self.assertIn("tipo_tramite_codigo", bloque)
        self.assertIn("clasif[campo]", bloque)


class MigracionAlimentosTests(unittest.TestCase):
    def test_sql_idempotente_con_los_flags_pedidos(self):
        path = ROOT / "migrations" / "20261212_fase3_ejecutivo_alimentos.sql"
        sql = path.read_text(encoding="utf-8")
        self.assertRegex(path.stem, migrate.VERSION_RE)
        self.assertIn("EJECUTIVO_ALIMENTOS", sql)
        self.assertIn("Ejecutivo de alimentos", sql)
        self.assertIn("ON CONFLICT (codigo) DO UPDATE", sql)
        self.assertIn("plazos_automaticos = TRUE", sql)
        self.assertIn("aplica_317 = TRUE", sql)
        self.assertIn("activo = TRUE", sql)
        self.assertNotRegex(sql, r"(?im)^\s*(BEGIN|COMMIT|ROLLBACK)\s*;")


class PlazoRadicacionTests(unittest.TestCase):
    _TEXTO = (
        "Radicación de la demanda ejecutiva con solicitud de medidas cautelares por SIUGJ"
    )

    def test_la_radicacion_con_solicitud_de_cautelares_queda_en_presentacion(self):
        plazo = pp.mapear_actuacion_a_plazo(
            "Radicación de la demanda",
            self._TEXTO,
            etapa=ep.ETAPAS_PROCESALES[0],
        )
        self.assertEqual(plazo.codigo, "PRESENTACION")
        self.assertEqual(plazo.responsable, pp.RESPONSABLE_JUZGADO)
        self.assertEqual(pp.etiqueta_reloj(plazo.responsable), "Despacho")
        self.assertFalse(plazo.genera_vencimiento)
        self.assertIsNone(plazo.termino_dias)
        self.assertNotEqual(plazo.codigo, "MEDIDAS_CAUTELARES")

    def test_un_embargo_que_no_es_la_demanda_sigue_siendo_cautelar(self):
        plazo = pp.mapear_actuacion_a_plazo("Auto", "Se decreta embargo de cuentas")
        self.assertEqual(plazo.codigo, "MEDIDAS_CAUTELARES")
        self.assertEqual(plazo.responsable, pp.RESPONSABLE_PARTE)
        self.assertTrue(plazo.genera_vencimiento)
        self.assertEqual(plazo.termino_dias, 15)

    def test_inadmitir_la_radicacion_no_se_convierte_en_presentacion(self):
        plazo = pp.mapear_actuacion_a_plazo("Auto", "Se inadmite la radicación de la demanda")
        self.assertEqual(plazo.codigo, "INADMISION_SUBSANAR")


class RelojListadoResponsableVacioTests(unittest.TestCase):
    def _dias(self, inicio, fin):
        return (fin - inicio).days

    def _semaforo(self, responsable, dias):
        return "verde"

    def test_presentacion_sin_responsable_no_sale_como_termino_incierto(self):
        campos = reloj_listado.resolver_reloj_listado(
            tipo_cartera="JURIDICO",
            actuacion={
                "responsable": None,
                "fecha_actuacion": date(2026, 12, 1),
                "tipo_actuacion": "Radicación de la demanda",
                "descripcion": PlazoRadicacionTests._TEXTO,
                "etapa_asociada": ep.ETAPAS_PROCESALES[0],
            },
            hoy=date(2026, 12, 5),
            dias_habiles=self._dias,
            semaforo=self._semaforo,
        )
        self.assertFalse(campos["reloj_incierto"])
        self.assertEqual(campos["reloj_responsable"], "Juzgado")
        self.assertEqual(campos["reloj_duenio"], "Despacho")
        self.assertEqual(campos["reloj_alerta"], "")
        self.assertEqual(campos["reloj_dias"], 4)

    def test_texto_irreconocible_sigue_en_aviso_rojo(self):
        campos = reloj_listado.resolver_reloj_listado(
            tipo_cartera="JURIDICO",
            actuacion={
                "responsable": "",
                "fecha_actuacion": date(2026, 11, 1),
                "tipo_actuacion": "Nota",
                "descripcion": "sin indicios de plazo",
            },
            hoy=date(2026, 12, 5),
            dias_habiles=self._dias,
            semaforo=self._semaforo,
        )
        self.assertTrue(campos["reloj_incierto"])
        self.assertIn("Abogado", campos["reloj_alerta"])


class PantallasTests(unittest.TestCase):
    def _html(self, nombre, **ctx):
        import main

        return main.templates.env.get_template(nombre).render(request=_Req(), **ctx)

    def test_cabecera_de_expedientes_no_comprime_el_titulo(self):
        html = self._html(
            "expedientes.html",
            procesos=[],
            estado_filtro="ACTIVOS",
            **cat.contexto_tramite(),
        )
        self.assertLess(html.find("Índice de Expedientes"), html.find("filtros-expedientes"))
        self.assertIn("cabecera-expedientes", html)
        self.assertIn("flex-wrap", html)
        self.assertIn("Ejecutivo de alimentos", html)
        self.assertNotIn("lg:flex-row", html.split("cabecera-expedientes", 1)[1].split("cuerpo-tabla", 1)[0])

    def test_radicar_ofrece_tipo_calidad_y_alimentos(self):
        html = self._html(
            "procesos.html",
            contactos_clientes=[],
            contactos_contrapartes=[],
            abogados=[],
            tipos_proceso=[],
            tipos_obligacion=[{"codigo": "CUOTAS_ADMINISTRACION", "nombre": "Cuotas", "requiere_documento": False, "requiere_conjunto": True, "requiere_inmueble": True}],
            conjuntos=[],
            **cat.contexto_tramite(),
        )
        self.assertIn('id="tipo_tramite_codigo"', html)
        self.assertIn('id="calidad"', html)
        self.assertIn('id="naturaleza"', html)
        self.assertIn("Ejecutivo de alimentos", html)
        self.assertIn('data-naturaleza="EJECUTIVO"', html)
        self.assertIn("EJECUTIVO_ALIMENTOS", html)
        self.assertIn('data-naturaleza="VERBAL"', html)

    def test_revision_muestra_alimentos_y_permite_guardar_un_caso(self):
        html = self._html(
            "revision_tramite.html",
            filas=[{
                "radicado": "EXP-0001",
                "tipo": None,
                "tipo_nombre": "",
                "calidad": "DEMANDANTE_EJECUTANTE",
                "calidad_nombre": "Apoderado del demandante o ejecutante",
                "auto": False,
                "motivo": "Elegir a mano",
                "ya_tipo": "",
                "ya_tipo_nombre": "",
                "ya_calidad": "",
            }],
            **cat.contexto_tramite(),
        )
        self.assertIn("Ejecutivo de alimentos", html)
        self.assertIn("/expedientes/revision-tramite/guardar", html)
        self.assertIn("Guardar este caso", html)
        self.assertIn('name="tipo_tramite_codigo"', html)
        self.assertIn('name="calidad"', html)

    def test_el_editor_pide_tipo_y_calidad(self):
        tpl = (ROOT / "templates" / "detalle_expediente_v4.html").read_text(encoding="utf-8")
        self.assertIn('id="tipo-tramite-editor"', tpl)
        self.assertIn('id="calidad-editor"', tpl)
        self.assertIn('id="naturaleza-editor"', tpl)
        self.assertIn("sincronizarTramiteEditor", tpl)
        self.assertNotIn(">Naturaleza</option>", tpl)
