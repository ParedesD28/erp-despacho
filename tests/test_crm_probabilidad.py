"""Probabilidad de pago del CRM: puntaje, historial aislado y facturación mensual."""
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import crm_probabilidad_service as P
import crm_tipificacion as T
from historial_predictivo_carga import filas_desde_facturas, unidad_de_factura

TABLA = "historial_pagos_predictivo"


def _cargar_script():
    ruta = ROOT / "scripts" / "cargar_historial_predictivo.py"
    spec = importlib.util.spec_from_file_location("cargar_historial_predictivo", ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cuotas(desde=(2026, 1), hasta=(2026, 12), valor=100000):
    filas = []
    a, m = desde
    while (a, m) <= hasta:
        filas.append({"concepto": "Expensa Ordinaria", "periodo_anio": a, "periodo_mes": m, "valor_capital": valor})
        m += 1
        if m == 13:
            a, m = a + 1, 1
    return filas


class CrmProbabilidadTests(unittest.TestCase):
    def test_sin_cuotas_queda_sin_datos(self):
        r = P.calcular(corte_anio=2026, corte_mes=12, expensas=[])
        self.assertEqual(r["nivel"], "Sin datos")
        self.assertIsNone(r["puntaje"])

    def test_pago_regular_es_alta(self):
        pagos = [(P._ym(2026, m), 100000) for m in range(7, 12)]
        r = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos, tipo_cartera="PREJURIDICO")
        self.assertEqual(r["nivel"], "Alta")
        self.assertTrue(r["razones"])

    def test_sin_abonos_es_baja(self):
        r = P.calcular(
            corte_anio=2026,
            corte_mes=12,
            expensas=_cuotas(),
            pagos=[],
            tipo_cartera="JURIDICO",
            etapa_actual="1. Presentación de la demanda",
        )
        self.assertEqual(r["nivel"], "Baja")
        self.assertIn("No registra ningún abono", r["razones"])

    def test_acuerdo_incumplido_resta(self):
        pagos = [(P._ym(2026, 11), 50000)]
        base = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos)
        inc = P.calcular(
            corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos, acuerdo={"estado": "INCUMPLIDO"}
        )
        self.assertEqual(inc["puntaje"], base["puntaje"] - 4)

    def test_umbrales(self):
        self.assertEqual(P.nivel_de(60), "Alta")
        self.assertEqual(P.nivel_de(59), "Media")
        self.assertEqual(P.nivel_de(35), "Media")
        self.assertEqual(P.nivel_de(34), "Baja")

    def test_factura_asigna_el_abono_al_mes_anterior(self):
        inv = {
            "unidad_dir": "Bloque 03   APARTAMENTO 042",
            "ref_pago": "342",
            "abono_ultimo_mes": 56000,
            "conceptos": [{"concepto": "CUOTA DE ADMINISTRACION", "valor_mes": 56000}],
            "fecha_comprobante": "2026.10.01",
            "saldo_anterior_pie": 644000,
            "factura_no": "1",
        }
        filas = filas_desde_facturas([inv], 35, 2026, 10, "octubre.pdf")
        self.assertEqual(len(filas), 1)
        f = filas[0]
        self.assertEqual(f["unidad"], "3-42")
        self.assertEqual((f["periodo_anio"], f["periodo_mes"]), (2026, 10))
        self.assertEqual((f["pago_anio"], f["pago_mes"]), (2026, 9))
        self.assertEqual(f["valor_pagado"], 56000)
        self.assertEqual(f["fuente"], "factura")

    def test_ref_pago_corrige_bloque_mal_impreso(self):
        self.assertEqual(unidad_de_factura({"unidad_dir": "Bloque 01   APARTAMENTO 042", "ref_pago": "1042"}, 35), "10-42")
        self.assertEqual(unidad_de_factura({"unidad_dir": "Bloque 01   APARTAMENTO 001", "ref_pago": "1001"}, 37), "1-1")
        self.assertEqual(unidad_de_factura({"unidad_dir": "CL 63 14 80 BL 4 APTO 107", "ref_pago": "4107"}, 37), "4-107")

    def test_historial_une_estado_facturas_y_erp_sin_duplicar(self):
        filas = [
            {"fuente": "estado_cuenta", "fecha": date(2026, 3, 5), "valor_pagado": 100, "corte_estado": date(2026, 9, 9)},
            {"fuente": "estado_cuenta", "fecha": date(2026, 9, 2), "valor_pagado": 50, "corte_estado": date(2026, 9, 9)},
            # factura de octubre: pago de septiembre (mes del corte, incompleto en el estado)
            {"fuente": "factura", "pago_anio": 2026, "pago_mes": 9, "valor_pagado": 300},
            {"fuente": "factura", "pago_anio": 2026, "pago_mes": 10, "valor_pagado": 200},
            # marzo ya cubierto por el estado: la factura no se suma
            {"fuente": "factura", "pago_anio": 2026, "pago_mes": 3, "valor_pagado": 999},
        ]
        erp = [(2026, 10, 200), (2026, 12, 70), (2026, 3, 100)]
        pagos, fuente = P.pagos_desde_historial(filas, erp, (2026, 12))
        self.assertEqual(
            dict(pagos),
            {P._ym(2026, 3): 100, P._ym(2026, 9): 300, P._ym(2026, 10): 200, P._ym(2026, 12): 70},
        )
        self.assertEqual(fuente, "Estado de cuenta y facturas")

    def test_solo_el_predictivo_lee_el_historial(self):
        """Ningún módulo distinto de crm_probabilidad_service puede leer historial_pagos_predictivo."""
        permitidos_lectura = {"crm_probabilidad_service.py"}
        permitidos_escritura = {
            "historial_predictivo_carga.py",
            "scripts/cargar_historial_predictivo.py",
            # La facturación mensual solo comprueba que la tabla exista y delega la escritura.
            "facturacion_mensual_service.py",
        }
        problemas = []
        for path in ROOT.rglob("*"):
            if path.suffix not in {".py", ".sql", ".html", ".js"} or not path.is_file():
                continue
            rel = path.relative_to(ROOT).as_posix()
            if rel.startswith((".venv/", "tests/", "migrations/")) or "/site-packages/" in rel or rel.startswith("node_modules/"):
                continue
            texto = path.read_text(encoding="utf-8", errors="replace")
            if TABLA not in texto:
                continue
            for m in re.finditer(TABLA, texto):
                antes = texto[max(0, m.start() - 400) : m.start()].lower()
                # última palabra clave SQL antes de la mención
                claves = re.findall(
                    r"\b(select|from|join|insert\s+into|update|delete\s+from|create\s+table(?:\s+if\s+not\s+exists)?|references)\b",
                    antes,
                )
                ultima = claves[-1] if claves else ""
                lectura = ultima in ("select", "from", "join")
                if "to_regclass" in texto[max(0, m.start() - 80) : m.start()]:
                    continue
                if lectura and rel not in permitidos_lectura:
                    problemas.append(f"{rel}: lee {TABLA}")
                if not lectura and rel not in permitidos_lectura | permitidos_escritura:
                    problemas.append(f"{rel}: usa {TABLA} fuera del predictivo")
        self.assertFalse(problemas, problemas)

    def test_modulos_de_saldo_no_mencionan_el_historial(self):
        for nombre in [
            "liquidador.py",
            "obligacion_saldo_service.py",
            "sms_saldo_service.py",
            "cartas_cobro_service.py",
            "crm_service.py",
            "facturacion_mensual_service.py",
        ]:
            texto = (ROOT / nombre).read_text(encoding="utf-8")
            if nombre == "facturacion_mensual_service.py":
                # solo comprueba si la tabla existe y delega la escritura
                self.assertTrue("SELECT" not in texto.split(TABLA)[1][:80].upper() or "to_regclass" in texto)
                continue
            self.assertNotIn(TABLA, texto, nombre)

    def test_facturacion_alimenta_predictivo_despues_de_aplicar_el_lote(self):
        texto = (ROOT / "facturacion_mensual_service.py").read_text(encoding="utf-8")
        cuerpo = texto.split("def aplicar_lote", 1)[1]
        self.assertLess(cuerpo.index("INSERT INTO lotes_facturacion_ph"), cuerpo.index("_alimentar_historial_predictivo("))
        self.assertLess(cuerpo.index("_insertar_abono("), cuerpo.index("_alimentar_historial_predictivo("))
        self.assertIn("SAVEPOINT predictivo_historial", texto)

    def test_manifiesto_predictivo_no_esta_en_el_repositorio(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("scripts/carga_inicial_predictivo.json", ignore)
        self.assertFalse((ROOT / "scripts" / "carga_inicial_predictivo.json").exists())

    def test_existencia_de_tablas_usa_el_esquema_activo(self):
        fuente = (ROOT / "crm_probabilidad_service.py").read_text(encoding="utf-8")
        facturacion = (ROOT / "facturacion_mensual_service.py").read_text(encoding="utf-8")
        self.assertIn("db.esquema_catalogo()", fuente)
        self.assertNotIn('f"public.{name}"', fuente)
        self.assertIn("db.esquema_catalogo()", facturacion)
        self.assertNotIn("public.historial_pagos_predictivo", facturacion)

    def test_carga_lee_manifiesto_por_argumento_o_variable(self):
        carga = _cargar_script()
        with tempfile.TemporaryDirectory() as tmp:
            manifiesto = Path(tmp) / "carga.json"
            manifiesto.write_text("{}", encoding="utf-8")
            self.assertEqual(carga.ruta_manifiesto(str(manifiesto)), manifiesto)
            with patch.dict(os.environ, {"CARGA_INICIAL_PREDICTIVO": str(manifiesto)}, clear=False):
                self.assertEqual(carga.ruta_manifiesto(""), manifiesto)
            with patch.dict(os.environ, {"CARGA_INICIAL_PREDICTIVO": ""}, clear=False):
                with self.assertRaises(SystemExit) as ctx:
                    carga.ruta_manifiesto("")
                self.assertIn("CARGA_INICIAL_PREDICTIVO", str(ctx.exception))


    def test_sin_cruce_no_cambia_el_puntaje_base(self):
        pagos = [(P._ym(2026, 11), 50000)]
        base = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos)
        igual = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos, cruce={})
        self.assertEqual(base["puntaje"], igual["puntaje"])
        self.assertEqual(igual["componentes"]["contactabilidad"], 0)
        self.assertEqual(igual["componentes"]["cautelares"], 0)

    def test_numero_errado_resta_y_promesa_cumplida_suma(self):
        pagos = [(P._ym(2026, 11), 50000)]
        base = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos)
        errado = P.calcular(
            corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos,
            cruce={"resultado_contacto": "NUMERO_ERRADO"},
        )
        cumplida = P.calcular(
            corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos,
            cruce={"promesa_estado": "CUMPLIDA"},
        )
        self.assertEqual(errado["puntaje"], max(0, base["puntaje"] - 4))
        self.assertEqual(cumplida["puntaje"], min(100, base["puntaje"] + 5))
        self.assertIn("El número de contacto está errado o no existe", errado["razones"])

    def test_promesa_se_cumple_con_abonos_posteriores(self):
        gestiones = [{
            "resultado_gestion": "PROMESA_PAGO",
            "promesa_pago_fecha": date(2026, 11, 20),
            "promesa_valor": 80000,
            "fecha": date(2026, 10, 5),
        }]
        self.assertEqual(
            P.estado_promesa(gestiones, [(P._ym(2026, 11), 80000)], date(2026, 12, 1)),
            "CUMPLIDA",
        )
        self.assertEqual(
            P.estado_promesa(gestiones, [(P._ym(2026, 11), 10000)], date(2026, 12, 1)),
            "INCUMPLIDA",
        )


class CrmTipificacionTests(unittest.TestCase):
    def test_promesa_rechaza_fecha_pasada_y_anio_equivocado(self):
        hoy = date(2026, 12, 30)
        with self.assertRaises(ValueError):
            T.validar_promesa(date(2026, 12, 1), 100000, hoy)
        with self.assertRaises(ValueError):
            T.validar_promesa(date(2028, 1, 15), 100000, hoy)
        fecha, valor = T.validar_promesa(date(2027, 1, 15), 100000, hoy)
        self.assertEqual(fecha, date(2027, 1, 15))
        self.assertEqual(valor, 100000)

    def test_gestion_vieja_queda_sin_tipificar(self):
        self.assertEqual(T.etiqueta_fila({}), "Sin tipificar")

    def test_promesa_exige_fecha_y_valor(self):
        with self.assertRaises(ValueError):
            T.normalizar(
                canal="LLAMADA",
                resultado_contacto="CONTACTADO_TITULAR",
                resultado_gestion="PROMESA_PAGO",
                promesa_fecha=None,
                promesa_valor=None,
                hoy=date(2026, 12, 30),
            )


if __name__ == "__main__":
    unittest.main()
