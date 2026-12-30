"""Probabilidad de pago del CRM: puntaje, historial aislado y facturación mensual."""
import importlib.util
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import crm_probabilidad_service as P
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


def test_sin_cuotas_queda_sin_datos():
    r = P.calcular(corte_anio=2026, corte_mes=12, expensas=[])
    assert r["nivel"] == "Sin datos"
    assert r["puntaje"] is None


def test_pago_regular_es_alta():
    pagos = [(P._ym(2026, m), 100000) for m in range(7, 12)]
    r = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos, tipo_cartera="PREJURIDICO")
    assert r["nivel"] == "Alta"
    assert r["razones"]


def test_sin_abonos_es_baja():
    r = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=[], tipo_cartera="JURIDICO",
                   etapa_actual="1. Presentación de la demanda")
    assert r["nivel"] == "Baja"
    assert "No registra ningún abono" in r["razones"]


def test_acuerdo_incumplido_resta():
    pagos = [(P._ym(2026, 11), 50000)]
    base = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos)
    inc = P.calcular(corte_anio=2026, corte_mes=12, expensas=_cuotas(), pagos=pagos, acuerdo={"estado": "INCUMPLIDO"})
    assert inc["puntaje"] == base["puntaje"] - 4


def test_umbrales():
    assert P.nivel_de(60) == "Alta"
    assert P.nivel_de(59) == "Media"
    assert P.nivel_de(35) == "Media"
    assert P.nivel_de(34) == "Baja"


def test_factura_asigna_el_abono_al_mes_anterior():
    inv = {"unidad_dir": "Bloque 03   APARTAMENTO 042", "ref_pago": "342", "abono_ultimo_mes": 56000,
           "conceptos": [{"concepto": "CUOTA DE ADMINISTRACION", "valor_mes": 56000}],
           "fecha_comprobante": "2026.10.01", "saldo_anterior_pie": 644000, "factura_no": "1"}
    filas = filas_desde_facturas([inv], 35, 2026, 10, "octubre.pdf")
    assert len(filas) == 1
    f = filas[0]
    assert f["unidad"] == "3-42"
    assert (f["periodo_anio"], f["periodo_mes"]) == (2026, 10)
    assert (f["pago_anio"], f["pago_mes"]) == (2026, 9)
    assert f["valor_pagado"] == 56000
    assert f["fuente"] == "factura"


def test_ref_pago_corrige_bloque_mal_impreso():
    assert unidad_de_factura({"unidad_dir": "Bloque 01   APARTAMENTO 042", "ref_pago": "1042"}, 35) == "10-42"
    assert unidad_de_factura({"unidad_dir": "Bloque 01   APARTAMENTO 001", "ref_pago": "1001"}, 37) == "1-1"
    assert unidad_de_factura({"unidad_dir": "CL 63 14 80 BL 4 APTO 107", "ref_pago": "4107"}, 37) == "4-107"


def test_historial_une_estado_facturas_y_erp_sin_duplicar():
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
    assert dict(pagos) == {P._ym(2026, 3): 100, P._ym(2026, 9): 300, P._ym(2026, 10): 200, P._ym(2026, 12): 70}
    assert fuente == "Estado de cuenta y facturas"


def test_solo_el_predictivo_lee_el_historial():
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
            antes = texto[max(0, m.start() - 400):m.start()].lower()
            # última palabra clave SQL antes de la mención
            claves = re.findall(r"\b(select|from|join|insert\s+into|update|delete\s+from|create\s+table(?:\s+if\s+not\s+exists)?|references)\b", antes)
            ultima = claves[-1] if claves else ""
            lectura = ultima in ("select", "from", "join")
            if "to_regclass" in texto[max(0, m.start() - 40):m.start()]:
                continue
            if lectura and rel not in permitidos_lectura:
                problemas.append(f"{rel}: lee {TABLA}")
            if not lectura and rel not in permitidos_lectura | permitidos_escritura:
                problemas.append(f"{rel}: usa {TABLA} fuera del predictivo")
    assert not problemas, problemas


def test_modulos_de_saldo_no_mencionan_el_historial():
    for nombre in ["liquidador.py", "obligacion_saldo_service.py", "sms_saldo_service.py", "cartas_cobro_service.py",
                   "crm_service.py", "facturacion_mensual_service.py"]:
        texto = (ROOT / nombre).read_text(encoding="utf-8")
        if nombre == "facturacion_mensual_service.py":
            # solo comprueba si la tabla existe y delega la escritura
            assert "SELECT" not in texto.split(TABLA)[1][:80].upper() or "to_regclass" in texto
            continue
        assert TABLA not in texto, nombre


def test_facturacion_alimenta_predictivo_despues_de_aplicar_el_lote():
    texto = (ROOT / "facturacion_mensual_service.py").read_text(encoding="utf-8")
    cuerpo = texto.split("def aplicar_lote", 1)[1]
    assert cuerpo.index("INSERT INTO lotes_facturacion_ph") < cuerpo.index("_alimentar_historial_predictivo(")
    assert cuerpo.index("_insertar_abono(") < cuerpo.index("_alimentar_historial_predictivo(")
    assert "SAVEPOINT predictivo_historial" in texto


def test_manifiesto_predictivo_no_esta_en_el_repositorio():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "scripts/carga_inicial_predictivo.json" in ignore
    assert not (ROOT / "scripts" / "carga_inicial_predictivo.json").exists()


def test_carga_lee_manifiesto_por_argumento_o_variable():
    carga = _cargar_script()
    with tempfile.TemporaryDirectory() as tmp:
        manifiesto = Path(tmp) / "carga.json"
        manifiesto.write_text("{}", encoding="utf-8")
        assert carga.ruta_manifiesto(str(manifiesto)) == manifiesto
        with patch.dict(os.environ, {"CARGA_INICIAL_PREDICTIVO": str(manifiesto)}, clear=False):
            assert carga.ruta_manifiesto("") == manifiesto
        with patch.dict(os.environ, {"CARGA_INICIAL_PREDICTIVO": ""}, clear=False):
            try:
                carga.ruta_manifiesto("")
            except SystemExit as exc:
                assert "CARGA_INICIAL_PREDICTIVO" in str(exc)
            else:
                raise AssertionError("debía pedir la ruta del manifiesto")
