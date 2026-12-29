"""CRM: nombres, búsqueda, estados, cuotas y rótulos de usuario."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "ERP_SESSION_SECRET",
    "ci-dummy-secret-not-used-in-production-000000",
)

import acuerdo_export
import crm_service
import permisos


class CrmEtiquetasTests(unittest.TestCase):
    def test_nombre_con_nomenclatura_entre_parentesis(self):
        etiqueta = crm_service.etiqueta_cuenta(
            "Carlos Marino Fuentes Bermúdez",
            conjunto="Mirador",
            torre_apto="2-33",
            radicado="EXP-0033",
        )
        self.assertEqual(
            etiqueta,
            "Carlos Marino Fuentes Bermúdez (Mirador 2-33)",
        )
        self.assertNotIn("EXP-", etiqueta)

    def test_conjunto_largo_se_acorta_sin_perder_unidad(self):
        corto = crm_service.conjunto_corto(
            "UNIDAD RESIDENCIAL LOS ALCÁZARES PROPIEDAD HORIZONTAL"
        )
        self.assertIn("ALC", corto.upper())
        etiqueta = crm_service.etiqueta_cuenta(
            "Marta Ejemplo Villamil",
            conjunto="UNIDAD RESIDENCIAL LOS ALCÁZARES PROPIEDAD HORIZONTAL",
            torre_apto="2-304",
            radicado="EXP-0921",
        )
        self.assertTrue(etiqueta.startswith("Marta Ejemplo Villamil ("))
        self.assertIn("2-304", etiqueta)
        self.assertNotIn("EXP-", etiqueta)

    def test_cuenta_sin_inmueble_usa_acreedor_y_obligacion(self):
        etiqueta = crm_service.etiqueta_cuenta(
            "Ana Ejemplo Ríos",
            acreedor="Comercial Andina S.A.S.",
            tipo_obligacion="Pagaré",
            numero_obligacion="45821",
            radicado="EXP-0200",
        )
        self.assertEqual(
            etiqueta,
            "Ana Ejemplo Ríos (Pagaré 45821)",
        )
        self.assertNotIn("conjunto", etiqueta.casefold())
        self.assertNotIn("Sin conjunto", etiqueta)

    def test_automatizaciones_se_rotulan_sistema(self):
        self.assertEqual(crm_service.rotulo_usuario("SISTEMA_SMS"), "Sistema")
        self.assertEqual(crm_service.rotulo_usuario("Bot Claude"), "Sistema")
        self.assertEqual(crm_service.rotulo_usuario("ERP"), "Sistema")
        self.assertEqual(crm_service.rotulo_usuario("Laura Ejemplo"), "Laura Ejemplo")


class CrmNombreYFestivoTests(unittest.TestCase):
    def test_apellidos_primero_pasan_al_final(self):
        self.assertEqual(
            crm_service.nombre_para_mostrar("LEON CALDERON JUAN ANDRES"),
            "Juan Andres Leon Calderon",
        )
        self.assertEqual(crm_service.nombre_para_mostrar("ALEXAnDER ALVAREZ"), "Alexander Alvarez")
        self.assertEqual(crm_service.nombre_para_mostrar("Marta Ejemplo Villamil"), "Marta Ejemplo Villamil")

    def test_celular_colombiano(self):
        self.assertTrue(crm_service.es_celular("3001234567"))
        self.assertFalse(crm_service.es_celular("6012345678"))

    def test_domingo_y_navidad_no_son_habiles(self):
        self.assertTrue(crm_service.es_dia_no_habil(date(2026, 12, 25)))
        self.assertTrue(crm_service.es_dia_no_habil(date(2026, 12, 27)))
        self.assertFalse(crm_service.es_dia_no_habil(date(2026, 12, 28)))


class CrmCuotasTests(unittest.TestCase):
    def test_genera_fechas_desde_meses_seleccionados(self):
        fechas = crm_service.fechas_cuotas_meses(["2027-03", "2027-01", "2027-02"], 4)
        self.assertEqual(fechas, [date(2027, 1, 4), date(2027, 2, 4), date(2027, 3, 4)])

    def test_genera_meses_y_respeta_fin_de_mes(self):
        fechas = crm_service.fechas_cuotas_mensuales("2027-01", 31, 3)
        self.assertEqual(
            fechas,
            [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)],
        )

    def test_estado_acuerdo_vigente_e_incumplido(self):
        vigente = crm_service.clasificar_estado(
            saldo=1000,
            tiene_gestiones=True,
            acuerdo={"estado": "PENDIENTE"},
            cuotas=[{"numero_cuota": 1, "fecha_vencimiento": date(2027, 1, 15), "estado": "PENDIENTE"}],
            hoy=date(2026, 12, 29),
        )
        self.assertEqual(vigente["codigo"], "acuerdo_vigente")
        incumplido = crm_service.clasificar_estado(
            saldo=1000,
            tiene_gestiones=True,
            acuerdo={"estado": "PENDIENTE"},
            cuotas=[{"numero_cuota": 1, "fecha_vencimiento": date(2026, 12, 1), "estado": "PENDIENTE"}],
            hoy=date(2026, 12, 29),
        )
        self.assertEqual(incumplido["codigo"], "acuerdo_incumplido")
        pagada = crm_service.clasificar_estado(
            saldo=0,
            tiene_gestiones=False,
            acuerdo=None,
            cuotas=[],
            hoy=date(2026, 12, 29),
        )
        self.assertEqual(pagada["codigo"], "pagada")


class CrmPlantillasYPermisosTests(unittest.TestCase):
    def test_listado_busca_sin_exigir_conjunto(self):
        html = (ROOT / "templates" / "crm.html").read_text(encoding="utf-8")
        self.assertIn('name="q"', html)
        self.assertIn("Cédula, nombre, unidad", html)
        self.assertIn("acreedor, obligación o radicado", html)
        self.assertNotIn("Cuentas de propiedad horizontal", html)
        self.assertIn(">Todos</option>", html)
        self.assertIn("Conjunto, si aplica", html)
        self.assertNotIn("Seleccione un conjunto...", html)
        self.assertIn("c.deudor_nombre", html)
        self.assertIn("c.ubicacion", html)
        self.assertIn("Mis cuentas", html)
        self.assertIn("Asignar selección", html)

    def test_ficha_reemplaza_promesa_por_boton_de_acuerdo(self):
        html = (ROOT / "templates" / "crm_cuenta.html").read_text(encoding="utf-8")
        modal = (ROOT / "templates" / "partials" / "modal_acuerdo_pago.html").read_text(encoding="utf-8")
        venc = (ROOT / "templates" / "vencimientos.html").read_text(encoding="utf-8")
        self.assertIn("Acuerdo de pago", html)
        self.assertIn('partials/modal_acuerdo_pago.html', html)
        self.assertIn('partials/modal_acuerdo_pago.html', venc)
        self.assertIn("Registrar acuerdo de pago", modal)
        self.assertIn('action="{{ acuerdo_action }}"', modal)
        self.assertIn('name="valor_acordado"', modal)
        self.assertIn('name="numero_cuotas"', modal)
        self.assertIn('name="dia_pago"', modal)
        self.assertIn('name="meses_pago"', (ROOT / "static" / "js" / "acuerdo_pago_modal.js").read_text(encoding="utf-8"))
        self.assertIn("Vista previa de las cuotas", modal)
        self.assertNotIn("Promesa de pago", html)
        self.assertIn("No contactar", html)
        self.assertIn("Acuerdo por verificar", html)
        self.assertIn("Descargar Word", html)
        self.assertIn("Descargar PDF", html)
        self.assertIn("Encargado", html)
        self.assertNotIn("Auxiliar", html)
        self.assertIn("Cancelar", html)
        self.assertIn("ya tiene un acuerdo vigente", modal)
        self.assertIn("Registrar acuerdo de pago", html)

    def test_rutas_crm_siguen_protegidas(self):
        auxiliar = permisos.permisos_de_perfil(permisos.PERFIL_AUXILIAR)
        self.assertFalse(permisos.denegar_acceso(auxiliar, "POST", "/crm/acuerdo"))
        self.assertFalse(permisos.denegar_acceso(auxiliar, "POST", "/crm/banderas"))
        consulta = permisos.permisos_de_perfil(permisos.PERFIL_CONSULTA)
        self.assertTrue(permisos.denegar_acceso(consulta, "POST", "/crm/acuerdo"))
        self.assertTrue(crm_service.puede_asignar_cartera("ADMIN"))
        self.assertFalse(crm_service.puede_asignar_cartera("ABOGADO"))
        self.assertFalse(crm_service.puede_asignar_cartera("AUXILIAR_COBRO"))


class AcuerdoExportTests(unittest.TestCase):
    def _cuenta(self):
        return {
            "deudor_nombre": "Carlos Marino Fuentes Bermúdez",
            "deudor_identificacion": "1098765432",
            "conjunto_nombre": "Mirador",
            "torre_apto": "2-33",
            "radicado_interno": "EXP-0033",
            "radicado_rama": "",
            "acuerdo": {
                "id": 7,
                "valor_acordado": 1700000,
                "numero_cuotas": 2,
                "fecha_compromiso": date(2027, 1, 15),
                "created_at": date(2026, 12, 29),
            },
            "cuotas": [
                {"numero_cuota": 1, "fecha_vencimiento": date(2027, 1, 15), "valor_cuota": 850000, "anulado": False},
                {"numero_cuota": 2, "fecha_vencimiento": date(2027, 2, 15), "valor_cuota": 850000, "anulado": False},
            ],
        }

    def test_marcadores_documentados_existen_en_plantilla(self):
        texto = (ROOT / "templates" / "docs" / "acuerdo_pago_marcadores.txt").read_text(encoding="utf-8")
        for clave in ("deudor", "cedula", "acreedor", "concepto", "conjunto", "unidad", "radicado", "valor_acuerdo", "numero_cuotas", "dia_pago", "fecha_acuerdo"):
            self.assertIn(clave, texto)
        self.assertTrue((ROOT / "templates" / "docs" / "acuerdo_pago.docx").is_file())

    def test_exporta_word_y_pdf_con_datos_del_acuerdo(self):
        contexto = acuerdo_export.contexto_acuerdo(self._cuenta())
        self.assertEqual(contexto["deudor"], "Carlos Marino Fuentes Bermúdez")
        self.assertEqual(contexto["dia_pago"], 15)
        self.assertEqual(len(contexto["cuotas"]), 2)
        docx = acuerdo_export.render_docx(contexto)
        pdf = acuerdo_export.render_pdf(contexto)
        self.assertGreater(len(docx.getvalue()), 1000)
        self.assertTrue(pdf.getvalue().startswith(b"%PDF"))
        from docx import Document
        docx.seek(0)
        texto = "\n".join(p.text for p in Document(docx).paragraphs)
        self.assertIn("Carlos Marino Fuentes Bermúdez", texto)
        self.assertIn("EXP-0033", texto)
        self.assertNotIn("{{ deudor }}", texto)

    def test_exporta_acuerdo_sin_inmueble_con_acreedor_y_concepto(self):
        cuenta = self._cuenta()
        cuenta.update(
            {
                "deudor_nombre": "Ana Ejemplo Ríos",
                "deudor_identificacion": "52111222",
                "conjunto_nombre": "",
                "torre_apto": "",
                "acreedor_nombre": "Comercial Andina S.A.S.",
                "tipo_obligacion_nombre": "Pagaré",
                "numero_obligacion": "45821",
                "radicado_interno": "EXP-0200",
            }
        )
        contexto = acuerdo_export.contexto_acuerdo(cuenta)
        self.assertEqual(contexto["acreedor"], "Comercial Andina S.A.S.")
        self.assertEqual(contexto["concepto"], "Pagaré · 45821")
        self.assertEqual(contexto["conjunto"], "")
        self.assertEqual(contexto["unidad"], "")
        docx = acuerdo_export.render_docx(contexto)
        pdf = acuerdo_export.render_pdf(contexto)
        self.assertTrue(pdf.getvalue().startswith(b"%PDF"))
        from docx import Document
        docx.seek(0)
        texto = "\n".join(p.text for p in Document(docx).paragraphs)
        self.assertIn("Comercial Andina S.A.S.", texto)
        self.assertIn("Pagaré · 45821", texto)
        self.assertNotIn("Conjunto:", texto)
        self.assertNotIn("Unidad:", texto)
        self.assertNotIn("{{ acreedor }}", texto)


if __name__ == "__main__":
    unittest.main()
