"""Probabilidad de pago de las cuentas del CRM.

Puntaje de 0 a 100 con reglas fijas y nivel Alta / Media / Baja / Sin datos.
El historial de pagos del predictivo vive en `historial_pagos_predictivo`, una tabla
aparte que solo lee este módulo. Los abonos históricos de los estados de cuenta NO se
cargan en expensas_ph, así que el liquidador, el saldo del CRM, las cartas, los SMS y la
facturación no cambian.

El puntaje se recalcula una vez al mes, junto con la liquidación del CRM, y se guarda en
`crm_probabilidad_pago`. La lista y la ficha solo leen ese resultado guardado.
"""
from __future__ import annotations

import json
import unicodedata
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Iterable, Optional

from psycopg2.extras import RealDictCursor

import db

UMBRAL_ALTA = 60
UMBRAL_MEDIA = 35

NIVELES = ("Alta", "Media", "Baja", "Sin datos")
TONOS = {"Alta": "emerald", "Media": "amber", "Baja": "rose", "Sin datos": "slate"}

TABLA_HISTORIAL = "historial_pagos_predictivo"
TABLA_PUNTAJES = "crm_probabilidad_pago"


def _ym(anio: int, mes: int) -> int:
    return int(anio) * 12 + (int(mes) - 1)


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _norm(s: Any) -> str:
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()


def nivel_de(puntaje: int) -> str:
    if puntaje >= UMBRAL_ALTA:
        return "Alta"
    if puntaje >= UMBRAL_MEDIA:
        return "Media"
    return "Baja"


def _meses_txt(n: int) -> str:
    return "1 mes" if n == 1 else f"{n} meses"


def pagos_desde_historial(
    filas: Iterable[dict[str, Any]],
    abonos_erp: Iterable[tuple[int, int, float]],
    corte: tuple[int, int],
) -> tuple[list[tuple[int, float]], str]:
    """Une el historial del predictivo con los abonos del ERP sin contar dos veces un mes.

    - Estado de cuenta: cada recibo con su fecha. Cubre hasta el mes de corte del estado;
      si el corte no es fin de mes, ese mes queda incompleto.
    - Factura: «Abono último Mes» corresponde al mes anterior al de la factura
      (pago_anio/pago_mes) y da el total pagado por la unidad en ese mes.
    - Por mes se usa: el estado de cuenta si cubre el mes completo; si no, la factura si
      existe; si no, el estado parcial; y si no hay nada de eso, el abono del ERP.
    """
    fin = _ym(*corte)
    estado: dict[int, float] = defaultdict(float)
    factura: dict[int, float] = defaultdict(float)
    corte_estado: Optional[date] = None
    tiene_estado = False
    tiene_factura = False
    for f in filas:
        fuente = str(f.get("fuente") or "")
        if fuente == "estado_cuenta":
            tiene_estado = True
            c = f.get("corte_estado")
            if c and (corte_estado is None or c > corte_estado):
                corte_estado = c
            if _num(f.get("valor_pagado")) > 0 and f.get("fecha"):
                fe = f["fecha"]
                k = _ym(fe.year, fe.month)
                if k <= fin:
                    estado[k] += _num(f.get("valor_pagado"))
        elif fuente == "factura":
            tiene_factura = True
            if f.get("pago_anio") and f.get("pago_mes"):
                k = _ym(f["pago_anio"], f["pago_mes"])
                if k <= fin:
                    factura[k] = max(factura.get(k, 0.0), _num(f.get("valor_pagado")))
    erp: dict[int, float] = defaultdict(float)
    for a, m, v in abonos_erp:
        k = _ym(a, m)
        if k <= fin:
            erp[k] += _num(v)

    completo_hasta: Optional[int] = None
    if tiene_estado and corte_estado:
        k_corte = _ym(corte_estado.year, corte_estado.month)
        ultimo_dia = monthrange(corte_estado.year, corte_estado.month)[1]
        completo_hasta = k_corte if corte_estado.day >= ultimo_dia else k_corte - 1
    elif tiene_estado:
        completo_hasta = max(estado) if estado else None

    salida: list[tuple[int, float]] = []
    for k in sorted(set(estado) | set(factura) | set(erp)):
        if completo_hasta is not None and k <= completo_hasta:
            v = estado.get(k, 0.0)
        elif k in factura:
            v = factura[k]
        elif k in estado:
            v = estado[k]
        else:
            v = erp.get(k, 0.0)
        if v > 0:
            salida.append((k, v))
    if tiene_estado and tiene_factura:
        fuente = "Estado de cuenta y facturas"
    elif tiene_estado:
        fuente = "Estado de cuenta"
    elif tiene_factura:
        fuente = "Facturas"
    else:
        fuente = "Solo ERP"
    return salida, fuente


_NO_EFECTIVO = [
    "no contest", "no responde", "sin obtener respuesta", "buzon", "correo de voz", "no ha sido activado",
    "fuera de servicio", "no esta en uso", "numero equivocado", "no conoce", "o conoce", "cuelga",
    "finalizo la llamada", "esta ocupado",
]


def clasificar_gestion(g: dict[str, Any]) -> Optional[str]:
    """Carteo, correos, SMS y notas no cuentan como respuesta del deudor."""
    t = _norm(g.get("resumen"))
    tipo = str(g.get("tipo_contacto") or "")
    if g.get("anulado") or str(g.get("estado") or "") == "ANULADO":
        return None
    if tipo in ("Carteo físico", "Correo Electrónico", "Nota interna", "Registro de cartera") or str(g.get("estado") or "") == "ENVIADO_OPERADOR":
        return "envio"
    if tipo == "Acuerdo Manual":
        return "acuerdo"
    if "no realiza acuerdo" in t or "no es posible" in t or "no paga" in t or "se proceda con la demanda" in t:
        return "negativo"
    if any(k in t for k in ["acepta acuerdo", "puede pagar", "interes en pagar", "intencion de acuerdo",
                            "interes de realizar acuerdo", "realiza pago", "realizo el pago", "interes en acuerdos"]):
        return "compromiso"
    if any(k in t for k in _NO_EFECTIVO):
        if "responde por whatsapp" in t or "el deudor responde" in t or "indica que se le llame" in t:
            return "efectivo"
        return "no_efectivo"
    if any(k in t for k in ["acuerdo", "arreglo", "manifiesta", "indica", "refiere", "titular", "conversacion",
                            "comunico", "establece comunicacion", "establece contacto", "habla por whatsapp", "dice que"]):
        return "efectivo"
    return "no_efectivo"


def resultado_gestiones(gestiones: Iterable[dict[str, Any]]) -> Optional[str]:
    clases = [c for c in (clasificar_gestion(g) for g in gestiones) if c and c != "envio"]
    if not clases:
        return None
    if "acuerdo" in clases or "compromiso" in clases:
        return "compromiso"
    if "efectivo" in clases:
        return "efectivo"
    if "negativo" in clases:
        return "negativo"
    return "sin_respuesta"


def evaluar_acuerdo(acuerdo: Optional[dict[str, Any]], cuotas: Iterable[dict[str, Any]], hoy: date) -> Optional[dict[str, Any]]:
    if not acuerdo:
        return None
    est = str(acuerdo.get("estado") or "").upper()
    vencida = False
    for c in cuotas or []:
        if c.get("anulado"):
            continue
        ec = str(c.get("estado") or "").upper()
        fv = c.get("fecha_vencimiento")
        if ec == "INCUMPLIDO":
            vencida = True
        if ec not in ("CUMPLIDO", "CUMPLIO", "PAGADA", "ANULADO") and fv and fv < hoy:
            vencida = True
    return {"estado": est, "cuota_vencida": vencida}


def calcular(
    *,
    corte_anio: int,
    corte_mes: int,
    expensas: Iterable[dict[str, Any]],
    pagos: Optional[Iterable[tuple[int, float]]] = None,
    abonos_estado: Optional[Iterable[tuple[int, int, float]]] = None,
    acuerdo: Optional[dict[str, Any]] = None,
    resultado_gestion: Optional[str] = None,
    tipo_cartera: Optional[str] = None,
    etapa_actual: Optional[str] = None,
    cruce: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Puntaje de una cuenta con corte al último día del mes indicado.

    pagos: lista (mes_ym, valor) ya unida con pagos_desde_historial. Si es None se usan los
    abonos del ERP y, si se pasan, abonos_estado (anio, mes, valor).
    """
    fin = _ym(corte_anio, corte_mes)
    filas = [e for e in expensas if _ym(e["periodo_anio"], e["periodo_mes"]) <= fin]
    cargos = [e for e in filas if e["concepto"] in ("Expensa Ordinaria", "Cuota Extraordinaria")]
    if not cargos:
        return {"puntaje": None, "nivel": "Sin datos", "razones": ["Sin cuotas cargadas en el ERP"], "componentes": {}}

    por_mes: dict[int, float] = defaultdict(float)
    if pagos is not None:
        for k, v in pagos:
            if k <= fin:
                por_mes[k] += float(v)
    else:
        if abonos_estado is not None:
            for a, m, v in abonos_estado:
                if _ym(a, m) <= fin:
                    por_mes[_ym(a, m)] += float(v)
        for e in filas:
            if e["concepto"] == "Abono":
                k = _ym(e["periodo_anio"], e["periodo_mes"])
                if abonos_estado is None or k not in por_mes:
                    por_mes[k] += _num(e["valor_capital"])

    meses_ab = sorted(k for k, v in por_mes.items() if v > 0)
    comp: dict[str, int] = {}
    razones: list[tuple[int, str, str]] = []

    m = (fin - meses_ab[-1]) if meses_ab else None
    if m is None:
        comp["recencia"] = 0
        razones.append((25, "No registra ningún abono", "-"))
    elif m <= 1:
        comp["recencia"] = 25
        razones.append((25, "Abonó en el último mes" if m == 0 else "Abonó el mes pasado", "+"))
    elif m <= 3:
        comp["recencia"] = 17
        razones.append((17, f"Su último abono fue hace {_meses_txt(m)}", "+"))
    elif m <= 6:
        comp["recencia"] = 9
        razones.append((9, f"Su último abono fue hace {_meses_txt(m)}", "+"))
    elif m <= 12:
        comp["recencia"] = 3
        razones.append((15, f"No abona desde hace {_meses_txt(m)}", "-"))
    else:
        comp["recencia"] = 0
        razones.append((20, f"No abona desde hace {_meses_txt(m)}", "-"))

    n6 = sum(1 for k in meses_ab if fin - 5 <= k <= fin)
    n12 = sum(1 for k in meses_ab if fin - 11 <= k <= fin)
    comp["regularidad_6"] = round(20 * n6 / 6)
    comp["regularidad_12"] = round(10 * n12 / 12)
    if n6 >= 3:
        razones.append((comp["regularidad_6"], f"Abonó en {n6} de los últimos 6 meses", "+"))
    elif n6 == 0 and m is not None:
        razones.append((12, "No abonó en los últimos 6 meses", "-"))

    ordinarias = sorted(
        [e for e in cargos if e["concepto"] == "Expensa Ordinaria" and _num(e["valor_capital"]) > 0],
        key=lambda e: _ym(e["periodo_anio"], e["periodo_mes"]),
    )
    cuota = _num(ordinarias[-1]["valor_capital"]) if ordinarias else None
    meses_ord_6 = len({_ym(e["periodo_anio"], e["periodo_mes"]) for e in ordinarias
                       if fin - 5 <= _ym(e["periodo_anio"], e["periodo_mes"]) <= fin})
    abonos_6 = sum(v for k, v in por_mes.items() if fin - 5 <= k <= fin)
    pct = abonos_6 / (cuota * meses_ord_6) if cuota and meses_ord_6 else None
    if pct is None:
        comp["pct_cuota"] = 0
    elif pct >= 0.8:
        comp["pct_cuota"] = 15
    elif pct >= 0.5:
        comp["pct_cuota"] = 11
    elif pct >= 0.25:
        comp["pct_cuota"] = 7
    elif pct > 0:
        comp["pct_cuota"] = 3
    else:
        comp["pct_cuota"] = 0
    if pct is not None and pct >= 0.5:
        if pct > 1.05:
            razones.append((comp["pct_cuota"], "En 6 meses abonó más de lo que suman las cuotas de administración de ese periodo", "+"))
        else:
            razones.append((comp["pct_cuota"], f"En 6 meses abonó cerca del {round(pct * 100)} % de las cuotas de administración de ese periodo", "+"))

    cargos_3 = sum(_num(e["valor_capital"]) for e in cargos if fin - 2 <= _ym(e["periodo_anio"], e["periodo_mes"]) <= fin)
    abonos_3 = sum(v for k, v in por_mes.items() if fin - 2 <= k <= fin)
    if cargos_3 <= 0:
        comp["tendencia"] = 5
    elif abonos_3 >= cargos_3:
        comp["tendencia"] = 10
        razones.append((10, "En los últimos 3 meses abonó tanto o más de lo que se le cobró, así que su deuda no creció", "+"))
    elif abonos_3 >= 0.5 * cargos_3:
        comp["tendencia"] = 6
    elif abonos_3 > 0:
        comp["tendencia"] = 3
    else:
        comp["tendencia"] = 0
        razones.append((6, "En los últimos 3 meses no abonó y su deuda siguió creciendo", "-"))

    estado_acuerdo = str((acuerdo or {}).get("estado") or "").upper()
    if not acuerdo:
        comp["acuerdos"] = 4
    elif estado_acuerdo == "INCUMPLIDO" or (acuerdo or {}).get("cuota_vencida"):
        comp["acuerdos"] = 0
        razones.append((8, "Tiene un acuerdo de pago incumplido", "-"))
    else:
        comp["acuerdos"] = 8
        razones.append((6, "Cumplió su acuerdo de pago" if estado_acuerdo == "CUMPLIDO" else "Tiene un acuerdo de pago vigente", "+"))

    comp["gestiones"] = {"compromiso": 8, "efectivo": 6, "sin_respuesta": 2, "negativo": 1}.get(resultado_gestion or "", 4)
    if resultado_gestion == "compromiso":
        razones.append((8, "Mostró intención de pago o acuerdo en la gestión", "+"))
    elif resultado_gestion == "efectivo":
        razones.append((6, "Hubo contacto efectivo, sin compromiso de pago", "+"))
    elif resultado_gestion == "negativo":
        razones.append((5, "En la gestión dijo que no pagaría o que no haría acuerdo", "-"))

    if (tipo_cartera or "").upper() == "PREJURIDICO":
        comp["etapa"] = 4
    elif (etapa_actual or "").startswith("7"):
        comp["etapa"] = 1
    elif (etapa_actual or "").startswith(("3", "5")):
        comp["etapa"] = 2
    else:
        comp["etapa"] = 3

    _aplicar_cruce(comp, razones, cruce or {})

    puntaje = max(0, min(100, sum(comp.values())))
    nivel = nivel_de(puntaje)
    pos = sorted([r for r in razones if r[2] == "+"], key=lambda r: -r[0])
    neg = sorted([r for r in razones if r[2] == "-"], key=lambda r: -r[0])
    if nivel == "Alta":
        sel = pos[:3] if len(pos) >= 2 else pos + neg[:1]
    elif nivel == "Baja":
        sel = neg[:2] + pos[:1] if pos else neg[:3]
    else:
        sel = (pos[:2] + neg[:1]) if pos else neg[:3]
    textos: list[str] = []
    for r in sel + pos + neg:
        if r[1] not in textos:
            textos.append(r[1])
    comp["version"] = 2
    return {"puntaje": puntaje, "nivel": nivel, "razones": textos[:4], "componentes": comp}


def _aplicar_cruce(comp: dict[str, int], razones: list[tuple[int, str, str]], cruce: dict[str, Any]) -> None:
    """Ajustes del cruce con el ERP. Sin dato, el ajuste es 0: no castiga."""
    contacto = str(cruce.get("resultado_contacto") or "")
    gestion = str(cruce.get("resultado_gestion") or "")
    if contacto == "CONTACTADO_TITULAR":
        comp["contactabilidad"] = 4
        razones.append((4, "En la última gestión se contactó al titular", "+"))
    elif contacto == "CONTACTADO_TERCERO":
        comp["contactabilidad"] = 2
        razones.append((2, "En la última gestión se contactó a un tercero", "+"))
    elif contacto == "NUMERO_ERRADO":
        comp["contactabilidad"] = -4
        razones.append((4, "El número de contacto está errado o no existe", "-"))
    elif contacto in ("NO_CONTESTA", "BUZON"):
        comp["contactabilidad"] = -1
        razones.append((1, "En la última gestión no hubo contacto efectivo", "-"))
    elif contacto == "MENSAJE_LEIDO":
        comp["contactabilidad"] = 0
    else:
        comp["contactabilidad"] = 0

    promesa = str(cruce.get("promesa_estado") or "")
    if promesa == "CUMPLIDA":
        comp["promesa"] = 5
        razones.append((5, "Cumplió la promesa de pago con abonos posteriores", "+"))
    elif promesa == "INCUMPLIDA":
        comp["promesa"] = -5
        razones.append((5, "La promesa de pago venció sin el abono prometido", "-"))
    elif promesa == "VIGENTE":
        comp["promesa"] = 2
        razones.append((2, "Tiene una promesa de pago vigente", "+"))
    else:
        comp["promesa"] = 0

    if gestion == "PAGO_O_SOPORTE":
        comp["resultado_tipificado"] = 3
        razones.append((3, "En la gestión dijo que pagó o envió soporte", "+"))
    elif gestion == "SOLICITA_ACUERDO":
        comp["resultado_tipificado"] = 2
        razones.append((2, "En la gestión solicitó un acuerdo", "+"))
    elif gestion == "SE_NIEGA":
        comp["resultado_tipificado"] = -3
        razones.append((3, "En la gestión se negó o discutió la deuda", "-"))
    elif gestion == "FALLECIDO":
        comp["resultado_tipificado"] = -3
        razones.append((3, "Se informó que el deudor falleció", "-"))
    elif gestion == "VENDIO_INMUEBLE":
        comp["resultado_tipificado"] = -2
        razones.append((2, "Se informó que vendió el inmueble", "-"))
    elif gestion == "DIFICIL_ECONOMIA":
        comp["resultado_tipificado"] = -1
    elif gestion == "INMUEBLE_ARRENDADO":
        comp["resultado_tipificado"] = -1
        razones.append((1, "El inmueble está arrendado: quien debe sería el arrendatario", "-"))
    else:
        comp["resultado_tipificado"] = 0

    etapa = str(cruce.get("etapa_actual") or "")
    notificado = bool(cruce.get("notificado"))
    demanda = bool(cruce.get("demanda_presentada"))
    mandamiento = bool(cruce.get("mandamiento"))
    estado_rama = str(cruce.get("estado_rama") or "").upper()
    ajuste_proc = 0
    if notificado or etapa.startswith("5"):
        ajuste_proc += 2
        razones.append((2, "El deudor ya figura notificado en el proceso", "+"))
    if mandamiento:
        ajuste_proc += 1
        razones.append((1, "Hay mandamiento de pago en el proceso", "+"))
    elif demanda or etapa.startswith("1"):
        ajuste_proc -= 1
    if estado_rama == "ASIGNADO":
        ajuste_proc += 0
    comp["proceso"] = ajuste_proc

    medidas = str(cruce.get("medidas") or "").upper()
    if any(k in medidas for k in ("PRACTIC", "DECRET", "INSCRIT", "SECUESTRO")):
        comp["cautelares"] = 3
        razones.append((3, "Hay embargo o medida cautelar practicada", "+"))
    elif any(k in medidas for k in ("EMBARGO", "CAUTELAR", "SOLICIT")):
        comp["cautelares"] = 1
        razones.append((1, "Se pidieron medidas cautelares", "+"))
    else:
        comp["cautelares"] = 0

    unidad = str(cruce.get("unidad") or "").upper()
    if any(k in unidad for k in ("PARQ", "GARAJE", "GJE")):
        comp["inmueble"] = 1
        razones.append((1, "La unidad figura como parqueadero o garaje", "+"))
    else:
        comp["inmueble"] = 0


def _table_exists(cur, name: str) -> bool:
    # En modo pruebas el esquema es DB_SCHEMA, no public.
    schema = db.esquema_catalogo()
    cur.execute("SELECT to_regclass(%s) IS NOT NULL AS ok", (f"{schema}.{name}",))
    row = cur.fetchone()
    return bool(row["ok"] if isinstance(row, dict) else row[0])


def clave_unidad(texto: Any) -> str:
    from certificados_deuda_repository import clave_canonica_unidad

    t = str(texto or "").strip()
    return clave_canonica_unidad(t) or t.upper()


def _cuentas_crm(cur) -> list[dict[str, Any]]:
    import crm_service

    cur.execute(crm_service._sql_cuentas_base(cur) + " ORDER BY p.radicado_interno")
    filas = [dict(r) for r in cur.fetchall()]
    cur.execute("SELECT radicado_interno, etapa_actual, estado_rama, medidas_cautelares FROM procesos")
    etapas = {str(r["radicado_interno"]): dict(r) for r in cur.fetchall()}
    vistos = set()
    salida = []
    for f in filas:
        oid = f.get("obligacion_id")
        if not oid or int(oid) in vistos:
            continue
        vistos.add(int(oid))
        info = etapas.get(str(f["radicado_interno"])) or {}
        f["etapa_actual"] = info.get("etapa_actual")
        f["estado_rama"] = info.get("estado_rama")
        f["medidas_cautelares"] = info.get("medidas_cautelares")
        salida.append(f)
    return salida


def _fecha_gestion(valor: Any) -> Optional[date]:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return None


def estado_promesa(
    gestiones: Iterable[dict[str, Any]],
    pagos: Iterable[tuple[int, float]],
    hoy: date,
) -> Optional[str]:
    """Cumplida, incumplida o vigente, según abonos cargados después de la promesa."""
    promesas = []
    for g in gestiones:
        if g.get("anulado") or str(g.get("estado") or "") == "ANULADO":
            continue
        if str(g.get("resultado_gestion") or "") != "PROMESA_PAGO":
            continue
        fecha_p = g.get("promesa_pago_fecha")
        if isinstance(fecha_p, datetime):
            fecha_p = fecha_p.date()
        if not fecha_p:
            continue
        promesas.append((fecha_p, _num(g.get("promesa_valor")), _fecha_gestion(g.get("fecha"))))
    if not promesas:
        return None
    fecha_p, valor, desde = max(promesas, key=lambda x: x[0])
    pagado = 0.0
    desde_ym = _ym(desde.year, desde.month) if desde else 0
    hasta_ym = _ym(fecha_p.year, fecha_p.month)
    for k, v in pagos:
        if desde_ym < k <= max(hasta_ym, _ym(hoy.year, hoy.month)):
            pagado += float(v)
    if valor > 0 and pagado + 0.01 >= valor:
        return "CUMPLIDA"
    if hoy > fecha_p:
        return "INCUMPLIDA"
    return "VIGENTE"


def _texto_actuaciones(filas: Iterable[dict[str, Any]]) -> str:
    partes = []
    for a in filas:
        partes.append(str(a.get("tipo_actuacion") or ""))
        partes.append(str(a.get("descripcion") or ""))
    return " ".join(partes).upper()


def calcular_cuentas(cur, anio: int, mes: int, *, hasta_gestion: Optional[date] = None) -> list[dict[str, Any]]:
    """Calcula el puntaje de todas las cuentas del CRM. Solo lee; no guarda nada."""
    cuentas = _cuentas_crm(cur)
    hoy = hasta_gestion or date(anio + (mes // 12), mes % 12 + 1, 1)
    oids = [int(c["obligacion_id"]) for c in cuentas]
    inms = [int(c["inmueble_id"]) for c in cuentas if c.get("inmueble_id")]

    expensas: dict[int, list] = defaultdict(list)
    if oids:
        cur.execute(
            """
            SELECT obligation_id, inmueble_id, concepto, periodo_anio, periodo_mes, valor_capital
            FROM expensas_ph
            WHERE obligation_id = ANY(%s) OR inmueble_id = ANY(%s)
            """,
            (oids, inms),
        )
        obl_por_inm = {int(c["inmueble_id"]): int(c["obligacion_id"]) for c in cuentas if c.get("inmueble_id")}
        for r in cur.fetchall():
            oid = r["obligation_id"] or obl_por_inm.get(int(r["inmueble_id"] or 0))
            if oid:
                expensas[int(oid)].append(dict(r))

    historial_obl: dict[int, list] = defaultdict(list)
    historial_unidad: dict[tuple[int, str], list] = defaultdict(list)
    if _table_exists(cur, TABLA_HISTORIAL):
        cur.execute(
            """
            SELECT conjunto_id, unidad, obligacion_id, inmueble_id, fecha, valor_pagado,
                   pago_anio, pago_mes, fuente, corte_estado
            FROM historial_pagos_predictivo
            """
        )
        for r in cur.fetchall():
            r = dict(r)
            if r.get("obligacion_id"):
                historial_obl[int(r["obligacion_id"])].append(r)
            historial_unidad[(int(r["conjunto_id"]), str(r["unidad"]))].append(r)

    rads = {str(c["radicado_interno"]) for c in cuentas}
    gestiones: dict[str, list] = defaultdict(list)
    if _table_exists(cur, "gestiones_crm"):
        cur.execute(
            """
            SELECT *
            FROM gestiones_crm
            WHERE fecha < %s
            """,
            (hoy,),
        )
        rad_por_obl = {int(c["obligacion_id"]): str(c["radicado_interno"]) for c in cuentas}
        rad_por_inm = {int(c["inmueble_id"]): str(c["radicado_interno"]) for c in cuentas if c.get("inmueble_id")}
        for g in cur.fetchall():
            g = dict(g)
            rr = str(g["radicado_interno"]) if g.get("radicado_interno") in rads else None
            if rr is None and g.get("obligacion_id"):
                rr = rad_por_obl.get(int(g["obligacion_id"]))
            if rr is None and g.get("inmueble_id"):
                rr = rad_por_inm.get(int(g["inmueble_id"]))
            if rr:
                gestiones[rr].append(g)

    acuerdos: dict[int, dict] = {}
    acuerdos_inm: dict[int, dict] = {}
    cuotas_ac: dict[int, list] = defaultdict(list)
    if oids:
        cur.execute(
            """
            SELECT * FROM acuerdos_pago
            WHERE UPPER(COALESCE(estado,'')) NOT IN ('ANULADO','ELIMINADO')
              AND (obligacion_id = ANY(%s) OR inmueble_id = ANY(%s))
            ORDER BY id
            """,
            (oids, inms),
        )
        for a in cur.fetchall():
            a = dict(a)
            if a.get("obligacion_id"):
                acuerdos[int(a["obligacion_id"])] = a
            if a.get("inmueble_id"):
                acuerdos_inm[int(a["inmueble_id"])] = a
        ids_ac = list({int(a["id"]) for a in list(acuerdos.values()) + list(acuerdos_inm.values())})
        if ids_ac:
            cur.execute("SELECT * FROM acuerdos_pago_cuotas WHERE acuerdo_id = ANY(%s)", (ids_ac,))
            for c in cur.fetchall():
                cuotas_ac[int(c["acuerdo_id"])].append(dict(c))

    actuaciones: dict[str, list] = defaultdict(list)
    if _table_exists(cur, "actuaciones_proceso"):
        cur.execute(
            """
            SELECT radicado_interno, tipo_actuacion, descripcion
            FROM actuaciones_proceso
            """
        )
        for r in cur.fetchall():
            actuaciones[str(r["radicado_interno"])].append(dict(r))

    salida = []
    for c in cuentas:
        oid = int(c["obligacion_id"])
        rad = str(c["radicado_interno"])
        hist = list(historial_obl.get(oid, []))
        if c.get("conjunto_id") and c.get("torre_apto"):
            for r in historial_unidad.get((int(c["conjunto_id"]), clave_unidad(c["torre_apto"])), []):
                if r not in hist and (not r.get("obligacion_id") or int(r["obligacion_id"]) == oid):
                    hist.append(r)
        ex = expensas.get(oid, [])
        abonos_erp = [(e["periodo_anio"], e["periodo_mes"], _num(e["valor_capital"])) for e in ex if e["concepto"] == "Abono"]
        pagos, fuente = pagos_desde_historial(hist, abonos_erp, (anio, mes))
        acuerdo = acuerdos.get(oid) or (acuerdos_inm.get(int(c["inmueble_id"])) if c.get("inmueble_id") else None)
        ac = evaluar_acuerdo(acuerdo, cuotas_ac.get(int(acuerdo["id"]), []) if acuerdo else [], hoy)
        gs = gestiones.get(rad, [])
        tipificadas = [g for g in gs if g.get("resultado_contacto") or g.get("resultado_gestion")]
        def _orden(g):
            f = g.get("fecha")
            if isinstance(f, datetime):
                return f
            if isinstance(f, date):
                return datetime.combine(f, datetime.min.time())
            return datetime.min

        ultima_tip = max(tipificadas, key=_orden) if tipificadas else {}
        texto_act = _texto_actuaciones(actuaciones.get(rad, []))
        medidas = " ".join(
            [
                str(c.get("medidas_cautelares") or ""),
                texto_act,
            ]
        )
        etapa = str(c.get("etapa_actual") or "")
        cruce = {
            "resultado_contacto": ultima_tip.get("resultado_contacto"),
            "resultado_gestion": ultima_tip.get("resultado_gestion"),
            "promesa_estado": estado_promesa(gs, pagos, hoy if isinstance(hoy, date) else date(anio, mes, 1)),
            "etapa_actual": etapa,
            "estado_rama": c.get("estado_rama"),
            "notificado": etapa.startswith("5") or "NOTIFIC" in texto_act,
            "demanda_presentada": etapa.startswith("1") or "DEMANDA" in texto_act or "RADICACION" in texto_act,
            "mandamiento": "MANDAMIENTO" in texto_act or etapa.startswith("3"),
            "medidas": medidas,
            "unidad": c.get("torre_apto"),
        }
        res = calcular(
            corte_anio=anio,
            corte_mes=mes,
            expensas=ex,
            pagos=pagos,
            acuerdo=ac,
            resultado_gestion=resultado_gestiones(gs),
            tipo_cartera=c.get("tipo_cartera"),
            etapa_actual=c.get("etapa_actual"),
            cruce=cruce,
        )
        salida.append({
            "obligacion_id": oid,
            "radicado_interno": rad,
            "deudor": str(c.get("deudor_nombre") or "").split("|")[0].strip(),
            "unidad": c.get("torre_apto"),
            "conjunto": c.get("conjunto_nombre"),
            "tipo_cartera": c.get("tipo_cartera"),
            "fuente_historial": fuente,
            **res,
        })
    return salida


def recalcular_mes(anio: Optional[int] = None, mes: Optional[int] = None, *, forzar: bool = False) -> int:
    """Calcula y guarda el puntaje del mes. Si el mes ya está calculado no lo repite, salvo forzar."""
    import crm_service

    hoy = crm_service.hoy_colombia()
    anio = int(anio or hoy.year)
    mes = int(mes or hoy.month)
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if not (_table_exists(cur, TABLA_PUNTAJES) and _table_exists(cur, TABLA_HISTORIAL)):
                    return 0
                if not forzar:
                    cur.execute(
                        f"SELECT componentes FROM {TABLA_PUNTAJES} WHERE anio=%s AND mes=%s LIMIT 1",
                        (anio, mes),
                    )
                    previa = cur.fetchone()
                    if previa:
                        comp_prev = previa.get("componentes") if isinstance(previa, dict) else None
                        if isinstance(comp_prev, str):
                            comp_prev = json.loads(comp_prev)
                        if isinstance(comp_prev, dict) and int(comp_prev.get("version") or 0) >= 2:
                            return 0
                resultados = calcular_cuentas(cur, anio, mes)
                for r in resultados:
                    cur.execute(
                        f"""
                        INSERT INTO {TABLA_PUNTAJES}
                            (obligacion_id, anio, mes, puntaje, nivel, razones, componentes, fuente_historial, calculado_en)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                        ON CONFLICT (obligacion_id, anio, mes) DO UPDATE
                           SET puntaje=EXCLUDED.puntaje, nivel=EXCLUDED.nivel, razones=EXCLUDED.razones,
                               componentes=EXCLUDED.componentes, fuente_historial=EXCLUDED.fuente_historial,
                               calculado_en=CURRENT_TIMESTAMP
                        """,
                        (r["obligacion_id"], anio, mes, r["puntaje"], r["nivel"],
                         json.dumps(r["razones"], ensure_ascii=False), json.dumps(r["componentes"], ensure_ascii=False),
                         r["fuente_historial"]),
                    )
                return len(resultados)
    finally:
        conn.release()


def puntajes_mes(cur, obligacion_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """Puntaje guardado del mes para la lista y la ficha del CRM. No recalcula."""
    ids = [int(x) for x in obligacion_ids if x]
    if not ids or not _table_exists(cur, TABLA_PUNTAJES):
        return {}
    import crm_service

    hoy = crm_service.hoy_colombia()
    cur.execute(
        f"""
        SELECT DISTINCT ON (obligacion_id) obligacion_id, anio, mes, puntaje, nivel, razones, fuente_historial
        FROM {TABLA_PUNTAJES}
        WHERE obligacion_id = ANY(%s) AND (anio < %s OR (anio = %s AND mes <= %s))
        ORDER BY obligacion_id, anio DESC, mes DESC
        """,
        (ids, hoy.year, hoy.year, hoy.month),
    )
    salida = {}
    for r in cur.fetchall():
        r = dict(r)
        razones = r.get("razones")
        if isinstance(razones, str):
            razones = json.loads(razones)
        nivel = r["nivel"]
        salida[int(r["obligacion_id"])] = {
            "puntaje": r["puntaje"],
            "nivel": nivel,
            "tono": TONOS.get(nivel, "slate"),
            "razones": razones or [],
            "fuente_historial": r.get("fuente_historial"),
            "periodo": f"{int(r['anio'])}-{int(r['mes']):02d}",
        }
    return salida


def adjuntar(cur, cuentas: list[dict[str, Any]]) -> None:
    mapa = puntajes_mes(cur, [c.get("obligacion_id") for c in cuentas])
    for c in cuentas:
        c["probabilidad"] = mapa.get(int(c["obligacion_id"])) if c.get("obligacion_id") else None
