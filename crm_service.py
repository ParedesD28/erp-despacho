"""CRM de cobranza: listado, ficha, estados y acuerdos de pago.

Las cuentas se identifican por el nombre del deudor, con la nomenclatura
entre paréntesis. Los acuerdos viven en acuerdos_pago / acuerdos_pago_cuotas.
La columna histórica gestiones_crm.promesa_pago_fecha se conserva y ya no
se pide en el formulario.
"""
from __future__ import annotations

import re
import unicodedata
from calendar import monthrange
from datetime import date, datetime
from typing import Any, Optional

from psycopg2.extras import RealDictCursor

import db
import expedientes_service
import obligacion_saldo_service
from fase2_cobro import clausula_proceso_es_cobro

USUARIO_SISTEMA = "Sistema"
USUARIOS_AUTOMATICOS = {
    "ERP",
    "SISTEMA_SMS",
    "SISTEMA",
    "BOT CLAUDE",
    "BOT VISION",
    "ABOGADO ERP",
    "SISTEMA SMS",
}

TIPOS_CONTACTO = (
    ("Llamada Telefónica", "Llamada"),
    ("Mensaje de WhatsApp", "WhatsApp"),
    ("Correo Electrónico", "Correo"),
    ("Carteo físico", "Carteo"),
    ("Visita Presencial", "Visita"),
)

ESTADOS_CUENTA = (
    ("hoy", "Por gestionar hoy"),
    ("sin_gestionar", "Sin gestionar"),
    ("en_gestion", "En gestión"),
    ("acuerdo_vigente", "Acuerdo vigente"),
    ("acuerdo_incumplido", "Acuerdo incumplido"),
    ("pagada", "Pagada / Al día"),
    ("todas", "Todas"),
)

_PREFIJOS_CONJUNTO = (
    "CONJUNTO CERRADO ",
    "UNIDAD RESIDENCIAL ",
    "AGRUPACION ",
    "AGRUPACIÓN ",
)


def hoy_colombia() -> date:
    return datetime.now(obligacion_saldo_service.TZ_COLOMBIA).date()


def mes_inicial_acuerdo() -> str:
    hoy = hoy_colombia()
    mes = hoy.month + 1
    anio = hoy.year + (1 if mes == 13 else 0)
    if mes == 13:
        mes = 1
    return f"{anio:04d}-{mes:02d}"


def nombre_usuario_sesion(request) -> str:
    nombre = str(getattr(getattr(request, "state", None), "user_nombre", "") or "").strip()
    if nombre:
        return nombre
    email = str(getattr(getattr(request, "state", None), "user_email", "") or "").strip()
    if email:
        return email
    return "Usuario"


def rotulo_usuario(usuario: Any) -> str:
    texto = str(usuario or "").strip()
    if not texto:
        return USUARIO_SISTEMA
    if texto.upper() in USUARIOS_AUTOMATICOS:
        return USUARIO_SISTEMA
    return texto


_PARTICULAS_NOMBRE = {"de", "del", "la", "las", "los", "y", "e"}


def capitalizar_nombre(valor: Any) -> str:
    palabras = []
    for i, parte in enumerate(str(valor or "").split()):
        bajo = parte.lower()
        if i and bajo in _PARTICULAS_NOMBRE:
            palabras.append(bajo)
        else:
            palabras.append(bajo[:1].upper() + bajo[1:] if bajo else "")
    return " ".join(p for p in palabras if p)


def nombre_para_mostrar(valor: Any, override: Any = None) -> str:
    """Usa el nombre visible cargado a mano; si no hay, el nombre del contacto en tipo título."""
    if str(override or "").strip():
        return capitalizar_nombre(override)
    return capitalizar_nombre(valor)


def es_celular(valor: Any) -> bool:
    digits = re.sub(r"\D", "", str(valor or ""))
    if digits.startswith("57") and len(digits) == 12:
        digits = digits[2:]
    return len(digits) == 10 and digits.startswith("3")


def _pascua(anio: int) -> date:
    a = anio % 19
    b = anio // 100
    c = anio % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return date(anio, mes, dia)


def _siguiente_lunes(fecha: date) -> date:
    if fecha.weekday() == 0:
        return fecha
    return fecha.fromordinal(fecha.toordinal() + (7 - fecha.weekday()))


def festivos_colombia(anio: int) -> set[date]:
    pascua = _pascua(anio)
    fijos = {
        date(anio, 1, 1),
        date(anio, 5, 1),
        date(anio, 7, 20),
        date(anio, 8, 7),
        date(anio, 12, 8),
        date(anio, 12, 25),
        pascua.fromordinal(pascua.toordinal() - 3),
        pascua.fromordinal(pascua.toordinal() - 2),
    }
    trasladables = [
        date(anio, 1, 6),
        date(anio, 3, 19),
        date(anio, 6, 29),
        date(anio, 8, 15),
        date(anio, 10, 12),
        date(anio, 11, 1),
        date(anio, 11, 11),
        pascua.fromordinal(pascua.toordinal() + 39),
        pascua.fromordinal(pascua.toordinal() + 60),
        pascua.fromordinal(pascua.toordinal() + 68),
    ]
    fijos.update(_siguiente_lunes(f) for f in trasladables)
    return fijos


def es_dia_no_habil(fecha: date) -> bool:
    if fecha.weekday() >= 5:
        return True
    return fecha in festivos_colombia(fecha.year)


def _sin_tildes(valor: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", valor) if not unicodedata.combining(c)
    )


def conjunto_corto(nombre: Any) -> str:
    texto = " ".join(str(nombre or "").split())
    if not texto:
        return ""
    plano = _sin_tildes(texto).upper()
    for prefijo in _PREFIJOS_CONJUNTO:
        pref = _sin_tildes(prefijo).upper()
        if plano.startswith(pref):
            texto = texto[len(prefijo) :].strip()
            plano = _sin_tildes(texto).upper()
            break
    for sufijo in (
        " PROPIEDAD HORIZONTAL",
        " P.H.",
        " PH",
    ):
        if plano.endswith(_sin_tildes(sufijo).upper()):
            texto = texto[: -len(sufijo)].strip(" .")
            break
    return texto or str(nombre or "").strip()


def nomenclatura_cuenta(
    *,
    conjunto: Any = None,
    torre_apto: Any = None,
    radicado: Any = None,
    acreedor: Any = None,
    tipo_obligacion: Any = None,
    numero_obligacion: Any = None,
) -> str:
    partes = []
    corto = conjunto_corto(conjunto)
    unidad = " ".join(str(torre_apto or "").split())
    if corto and unidad:
        partes.append(f"{corto} {unidad}")
    elif corto:
        partes.append(corto)
    elif unidad:
        partes.append(unidad)
    else:
        tipo = " ".join(str(tipo_obligacion or "").split())
        numero = " ".join(str(numero_obligacion or "").split())
        if tipo and numero:
            partes.append(f"{tipo} {numero}")
        elif tipo:
            partes.append(tipo)
        elif numero:
            partes.append(numero)
    return " · ".join(partes)


def etiqueta_cuenta(
    nombre: Any,
    *,
    conjunto: Any = None,
    torre_apto: Any = None,
    radicado: Any = None,
    acreedor: Any = None,
    tipo_obligacion: Any = None,
    numero_obligacion: Any = None,
) -> str:
    deudor = " ".join(str(nombre or "").split()) or "Sin nombre"
    nomen = nomenclatura_cuenta(
        conjunto=conjunto,
        torre_apto=torre_apto,
        radicado=radicado,
        acreedor=acreedor,
        tipo_obligacion=tipo_obligacion,
        numero_obligacion=numero_obligacion,
    )
    if nomen:
        return f"{deudor} ({nomen})"
    return deudor


def _etiqueta_de_fila(fila: dict) -> str:
    return etiqueta_cuenta(
        fila.get("deudor_nombre"),
        conjunto=fila.get("conjunto_nombre"),
        torre_apto=fila.get("torre_apto"),
        radicado=fila.get("radicado_interno"),
        acreedor=fila.get("acreedor_nombre"),
        tipo_obligacion=fila.get("tipo_obligacion_nombre") or fila.get("tipo_obligacion"),
        numero_obligacion=fila.get("numero_obligacion"),
    )


def _sumar_meses(fecha: date, meses: int) -> date:
    base = fecha.month - 1 + meses
    anio = fecha.year + base // 12
    mes = base % 12 + 1
    dia = min(fecha.day, monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def fechas_cuotas_mensuales(mes_inicio: str, dia_pago: int, numero_cuotas: int) -> list[date]:
    texto = str(mes_inicio or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}", texto):
        raise ValueError("Indique el mes inicial del acuerdo.")
    anio, mes = (int(x) for x in texto.split("-"))
    if mes < 1 or mes > 12:
        raise ValueError("El mes inicial no es válido.")
    dia = int(dia_pago)
    if dia < 1 or dia > 31:
        raise ValueError("El día de pago debe estar entre 1 y 31.")
    n = int(numero_cuotas)
    if n < 1 or n > 120:
        raise ValueError("El número de cuotas debe estar entre 1 y 120.")
    primera = date(anio, mes, min(dia, monthrange(anio, mes)[1]))
    return [_sumar_meses(primera, i) for i in range(n)]


def fechas_cuotas_meses(meses_pago: list[str], dia_pago: int) -> list[date]:
    dia = int(dia_pago)
    if dia < 1 or dia > 31:
        raise ValueError("El día de pago debe estar entre 1 y 31.")
    vistos = []
    for raw in meses_pago or []:
        texto = str(raw or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}", texto):
            raise ValueError("Hay un mes de pago no válido.")
        if texto not in vistos:
            vistos.append(texto)
    if not vistos:
        raise ValueError("Seleccione los meses de pago.")
    if len(vistos) > 120:
        raise ValueError("El número de cuotas debe estar entre 1 y 120.")
    vistos.sort()
    fechas = []
    for texto in vistos:
        anio, mes = (int(x) for x in texto.split("-"))
        if mes < 1 or mes > 12:
            raise ValueError("Hay un mes de pago no válido.")
        fechas.append(date(anio, mes, min(dia, monthrange(anio, mes)[1])))
    return fechas


_TABLAS_PRESENTES: set[str] = set()
_COLUMNAS_PRESENTES: set[str] = set()


def _table_exists(cur, name: str) -> bool:
    if name in _TABLAS_PRESENTES:
        return True
    existe = expedientes_service._table_exists(cur, name)
    if existe:
        _TABLAS_PRESENTES.add(name)
    return existe


def _column_exists(cur, table: str, column: str) -> bool:
    clave = f"{table}.{column}"
    if clave in _COLUMNAS_PRESENTES:
        return True
    cur.execute(
        """
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema=current_schema()
          AND table_name=%s
          AND column_name=%s
        LIMIT 1
        """,
        (table, column),
    )
    existe = cur.fetchone() is not None
    if existe:
        _COLUMNAS_PRESENTES.add(clave)
    return existe


def _clausula_no_excluido_crm(cur=None) -> str:
    """Oculta procesos marcados. Si la columna aún no existe, no filtra."""
    if cur is None:
        return ""
    if not _column_exists(cur, "procesos", "excluir_crm"):
        return ""
    return "AND COALESCE(p.excluir_crm, FALSE) = FALSE"


def _banderas(cur, radicado: str) -> dict:
    vacio = {"no_contactar": False, "acuerdo_por_verificar": False}
    if not radicado or not _table_exists(cur, "crm_cuenta_banderas"):
        return vacio
    cur.execute(
        """
        SELECT no_contactar, acuerdo_por_verificar
        FROM crm_cuenta_banderas
        WHERE radicado_interno=%s
        LIMIT 1
        """,
        (radicado,),
    )
    row = cur.fetchone()
    if not row:
        return vacio
    return {
        "no_contactar": bool(row.get("no_contactar")),
        "acuerdo_por_verificar": bool(row.get("acuerdo_por_verificar")),
    }


def guardar_banderas(
    cur,
    *,
    radicado: str,
    no_contactar: bool,
    acuerdo_por_verificar: bool,
    usuario: str,
) -> None:
    if no_contactar and acuerdo_por_verificar:
        raise ValueError("No contactar y posible acuerdo no pueden estar marcados a la vez.")
    if not _table_exists(cur, "crm_cuenta_banderas"):
        raise ValueError("Falta la tabla de banderas del CRM. Aplique la migración pendiente.")
    cur.execute(
        """
        INSERT INTO crm_cuenta_banderas
            (radicado_interno, no_contactar, acuerdo_por_verificar, actualizado_por, updated_at)
        VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
        ON CONFLICT (radicado_interno) DO UPDATE
           SET no_contactar=EXCLUDED.no_contactar,
               acuerdo_por_verificar=EXCLUDED.acuerdo_por_verificar,
               actualizado_por=EXCLUDED.actualizado_por,
               updated_at=CURRENT_TIMESTAMP
        """,
        (radicado, bool(no_contactar), bool(acuerdo_por_verificar), usuario),
    )


def limpiar_banderas_por_acuerdo(
    cur,
    *,
    radicado: Optional[str] = None,
    obligacion_id: Optional[int] = None,
    usuario: str = "",
) -> None:
    """Al crear un acuerdo de pago se quitan No contactar y Posible acuerdo."""
    if not _table_exists(cur, "crm_cuenta_banderas"):
        return
    radicados = []
    if radicado:
        radicados.append(str(radicado).strip())
    elif obligacion_id and _table_exists(cur, "proceso_obligaciones"):
        cur.execute(
            "SELECT DISTINCT radicado_interno FROM proceso_obligaciones WHERE obligacion_id=%s",
            (int(obligacion_id),),
        )
        radicados = [str(r["radicado_interno"]) for r in cur.fetchall() if r.get("radicado_interno")]
    for item in radicados:
        if not item:
            continue
        guardar_banderas(
            cur,
            radicado=item,
            no_contactar=False,
            acuerdo_por_verificar=False,
            usuario=usuario or "sistema",
        )


def _acuerdo_cuenta(cur, *, obligacion_id: Optional[int], inmueble_id: Optional[int], identificacion: str) -> Optional[dict]:
    if not _table_exists(cur, "acuerdos_pago"):
        return None
    condiciones = ["UPPER(COALESCE(estado,'PENDIENTE')) NOT IN ('ANULADO','ELIMINADO')"]
    params: list[Any] = []
    if obligacion_id:
        condiciones.append("obligacion_id=%s")
        params.append(int(obligacion_id))
    elif inmueble_id:
        condiciones.append("inmueble_id=%s")
        params.append(int(inmueble_id))
    elif identificacion:
        condiciones.append(
            "REGEXP_REPLACE(COALESCE(identificacion_deudor::text,''),'[^0-9]','','g')"
            " = REGEXP_REPLACE(%s,'[^0-9]','','g')"
        )
        params.append(identificacion)
    else:
        return None
    cur.execute(
        f"""
        SELECT id, valor_acordado, numero_cuotas, cuota_actual, fecha_compromiso,
               estado, frecuencia, observaciones, identificacion_deudor, nombre_deudor,
               created_at
        FROM acuerdos_pago
        WHERE {' AND '.join(condiciones)}
        ORDER BY CASE UPPER(COALESCE(estado,'PENDIENTE'))
                    WHEN 'PENDIENTE' THEN 0
                    WHEN 'INCUMPLIDO' THEN 1
                    WHEN 'CUMPLIDO' THEN 2
                    ELSE 3
                 END,
                 id DESC
        LIMIT 1
        """,
        params,
    )
    row = cur.fetchone()
    return dict(row) if row else None


def _cuotas_acuerdo(cur, acuerdo_id: int) -> list[dict]:
    if not _table_exists(cur, "acuerdos_pago_cuotas"):
        return []
    cur.execute(
        """
        SELECT id, numero_cuota, fecha_vencimiento, valor_cuota, estado, anulado
        FROM acuerdos_pago_cuotas
        WHERE acuerdo_id=%s
        ORDER BY numero_cuota
        """,
        (int(acuerdo_id),),
    )
    return [dict(r) for r in cur.fetchall()]


def _cuota_vencida(cuotas: list[dict], hoy: date) -> Optional[dict]:
    for cuota in cuotas:
        if cuota.get("anulado"):
            continue
        estado = str(cuota.get("estado") or "PENDIENTE").upper()
        if estado in {"CUMPLIDO", "CUMPLIO", "CUMPLIÓ", "PAGADA", "ANULADO"}:
            continue
        fecha = cuota.get("fecha_vencimiento")
        if isinstance(fecha, datetime):
            fecha = fecha.date()
        if isinstance(fecha, date) and fecha < hoy:
            return cuota
    return None


def clasificar_estado(
    *,
    saldo: Optional[float],
    tiene_gestiones: bool,
    acuerdo: Optional[dict],
    cuotas: list[dict],
    hoy: Optional[date] = None,
) -> dict:
    hoy = hoy or hoy_colombia()
    saldo_n = None if saldo is None else float(saldo)
    if saldo_n is not None and saldo_n <= 0.009:
        return {
            "codigo": "pagada",
            "etiqueta": "Pagada / Al día",
            "detalle": "Saldo en cero",
            "tono": "emerald",
        }

    estado_acuerdo = str((acuerdo or {}).get("estado") or "").upper()
    vencida = _cuota_vencida(cuotas, hoy) if acuerdo else None
    marcada = any(str(c.get("estado") or "").upper() == "INCUMPLIDO" and not c.get("anulado") for c in cuotas)
    if acuerdo and (estado_acuerdo == "INCUMPLIDO" or vencida or marcada):
        detalle = "Acuerdo marcado como incumplido"
        if vencida:
            fecha = vencida.get("fecha_vencimiento")
            detalle = f"Cuota {vencida.get('numero_cuota')} venció el {fecha}"
        return {
            "codigo": "acuerdo_incumplido",
            "etiqueta": "Acuerdo incumplido",
            "detalle": detalle,
            "tono": "rose",
        }
    if acuerdo and estado_acuerdo in {"PENDIENTE", "ACTIVO", ""}:
        proxima = None
        for cuota in cuotas:
            if cuota.get("anulado"):
                continue
            if str(cuota.get("estado") or "PENDIENTE").upper() in {"CUMPLIDO", "CUMPLIO", "CUMPLIÓ", "PAGADA", "ANULADO", "INCUMPLIDO"}:
                continue
            proxima = cuota
            break
        detalle = "Acuerdo vigente"
        if proxima:
            detalle = f"Próxima cuota: {proxima.get('fecha_vencimiento')}"
        return {
            "codigo": "acuerdo_vigente",
            "etiqueta": "Acuerdo vigente",
            "detalle": detalle,
            "tono": "emerald",
        }
    if tiene_gestiones:
        return {
            "codigo": "en_gestion",
            "etiqueta": "En gestión",
            "detalle": "Hay gestiones registradas",
            "tono": "blue",
        }
    return {
        "codigo": "sin_gestionar",
        "etiqueta": "Sin gestionar",
        "detalle": "Pendiente de primera gestión",
        "tono": "slate",
    }


def ultimo_dia_mes(hoy: Optional[date] = None) -> date:
    hoy = hoy or hoy_colombia()
    return date(hoy.year, hoy.month, monthrange(hoy.year, hoy.month)[1])


def _texto_fila(row) -> str:
    if row is None:
        return ""
    if isinstance(row, dict):
        return ":".join(str(row[k]) for k in row if k != "oid")
    return ":".join(str(x) for x in row)


def huellas_liquidacion(cur, obligacion_ids: list[int]) -> dict[int, str]:
    """Una consulta por tabla, con la misma huella que el cálculo cuenta por cuenta."""
    ids = [int(x) for x in obligacion_ids if x]
    partes = {oid: [] for oid in ids}
    if not ids:
        return {}
    if _table_exists(cur, "expensas_ph"):
        cur.execute(
            """
            SELECT obligation_id AS oid, COUNT(*) AS n, COALESCE(SUM(valor_capital),0) AS suma,
                   COUNT(*) FILTER (WHERE UPPER(COALESCE(estado,'')) IN ('PAGADO','PAGADA','CANCELADO','CANCELADA')) AS pagadas
            FROM expensas_ph
            WHERE obligation_id = ANY(%s)
            GROUP BY obligation_id
            """,
            (ids,),
        )
        encontrados = {int(r["oid"]): r for r in cur.fetchall()}
        for oid in ids:
            row = encontrados.get(oid)
            partes[oid].append("e:" + (_texto_fila(row) if row else "0:0:0"))
    if _table_exists(cur, "obligacion_movimientos"):
        cur.execute(
            """
            SELECT obligacion_id AS oid, COUNT(*) AS n, COALESCE(SUM(valor),0) AS suma
            FROM obligacion_movimientos
            WHERE obligacion_id = ANY(%s)
            GROUP BY obligacion_id
            """,
            (ids,),
        )
        encontrados = {int(r["oid"]): r for r in cur.fetchall()}
        for oid in ids:
            row = encontrados.get(oid)
            partes[oid].append("m:" + (_texto_fila(row) if row else "0:0"))
    if _table_exists(cur, "recaudos_contabilidad"):
        cur.execute(
            """
            SELECT obligacion_id AS oid, COUNT(*) AS n, COALESCE(SUM(valor_total),0) AS suma,
                   COUNT(*) FILTER (WHERE UPPER(COALESCE(estado_conciliacion,'')) LIKE %s) AS pagados
            FROM recaudos_contabilidad
            WHERE obligacion_id = ANY(%s)
            GROUP BY obligacion_id
            """,
            ("%PAG%", ids),
        )
        encontrados = {int(r["oid"]): r for r in cur.fetchall()}
        for oid in ids:
            row = encontrados.get(oid)
            partes[oid].append("r:" + (_texto_fila(row) if row else "0:0:0"))
    return {oid: "|".join(items) for oid, items in partes.items()}


def huella_liquidacion(cur, obligacion_id: int) -> str:
    return huellas_liquidacion(cur, [int(obligacion_id)]).get(int(obligacion_id), "")


def saldos_en_cache(cur, obligacion_ids: list[int]) -> dict[int, Optional[float]]:
    """Saldo ya guardado del mes. La lista no recalcula ni consulta el liquidador."""
    ids = [int(x) for x in obligacion_ids if x]
    if not ids or not _table_exists(cur, "crm_liquidacion_mes"):
        return {}
    hoy = hoy_colombia()
    cur.execute(
        """
        SELECT obligacion_id, saldo
        FROM crm_liquidacion_mes
        WHERE anio=%s AND mes=%s AND obligacion_id = ANY(%s)
        """,
        (hoy.year, hoy.month, ids),
    )
    return {
        int(row["obligacion_id"]): None if row["saldo"] is None else float(row["saldo"])
        for row in cur.fetchall()
    }


def saldos_guardados(cur, obligacion_ids: list[int]) -> dict[int, Optional[float]]:
    """Lee la liquidación del mes. Solo recalcula las cuentas sin fila vigente y guarda esa fila."""
    ids = [int(x) for x in obligacion_ids if x]
    if not ids or not _table_exists(cur, "crm_liquidacion_mes"):
        return {}
    hoy = hoy_colombia()
    cur.execute(
        """
        SELECT obligacion_id, saldo, huella
        FROM crm_liquidacion_mes
        WHERE anio=%s AND mes=%s AND obligacion_id = ANY(%s)
        """,
        (hoy.year, hoy.month, ids),
    )
    guardados = {}
    faltan = []
    # Leer la caché ANTES de calcular las huellas: huellas_liquidacion usa el mismo
    # cursor y reemplaza el resultado pendiente. Si se leía después, la caché
    # parecía vacía (recaudos_contabilidad no tiene filas) y cada apertura
    # recalculaba la liquidación de todas las cuentas.
    filas_guardadas = cur.fetchall()
    huellas = huellas_liquidacion(cur, ids)
    for row in filas_guardadas:
        oid = int(row["obligacion_id"])
        huella_actual = huellas.get(oid, "")
        saldo = None if row["saldo"] is None else float(row["saldo"])
        # Un saldo vacío con movimientos se vuelve a calcular: la lista no debe quedar en blanco.
        if str(row["huella"] or "") != huella_actual or (saldo is None and _tiene_movimientos(huella_actual)):
            faltan.append(oid)
            continue
        guardados[oid] = saldo
    presentes = set(guardados) | set(faltan)
    faltan.extend(oid for oid in ids if oid not in presentes)
    pendientes = []
    for oid in faltan:
        saldo = _calcular_saldo_mes(oid)
        guardados[oid] = saldo
        pendientes.append((oid, saldo, huellas.get(oid, "")))
    if pendientes:
        _persistir_liquidaciones(pendientes)
    return guardados


def _tiene_movimientos(huella: str) -> bool:
    for parte in str(huella or "").split("|"):
        if parte.startswith(("e:", "m:", "r:")):
            numeros = [p for p in parte.split(":")[1:] if p not in {"", "0", "0.0"}]
            if numeros:
                return True
    return False


def _calcular_saldo_mes(obligacion_id: int) -> Optional[float]:
    try:
        info = obligacion_saldo_service.calcular_saldo_obligacion(
            int(obligacion_id), fecha_corte=ultimo_dia_mes()
        )
        return None if info.get("saldo_total") is None else float(info["saldo_total"])
    except Exception:
        return None


def _persistir_liquidaciones(filas: list[tuple[int, Optional[float], str]]) -> None:
    """Guarda la caché en su propia transacción. La lectura de /crm no confirma y, al cerrar, deshace lo escrito."""
    if not filas:
        return
    hoy = hoy_colombia()
    conn = db.get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if not _table_exists(cur, "crm_liquidacion_mes"):
                return
            for obligacion_id, saldo, huella in filas:
                cur.execute(
                    """
                    INSERT INTO crm_liquidacion_mes (obligacion_id, anio, mes, saldo, huella, calculado_en)
                    VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                    ON CONFLICT (obligacion_id, anio, mes) DO UPDATE
                       SET saldo=EXCLUDED.saldo, huella=EXCLUDED.huella, calculado_en=CURRENT_TIMESTAMP
                    """,
                    (int(obligacion_id), hoy.year, hoy.month, saldo, huella),
                )
        conn.commit()
    finally:
        conn.release()


def _guardar_liquidacion(cur, obligacion_id: int) -> Optional[float]:
    saldo = _calcular_saldo_mes(obligacion_id)
    huella = huella_liquidacion(cur, int(obligacion_id))
    if not _table_exists(cur, "crm_liquidacion_mes"):
        return saldo
    hoy = hoy_colombia()
    cur.execute(
        """
        INSERT INTO crm_liquidacion_mes (obligacion_id, anio, mes, saldo, huella, calculado_en)
        VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
        ON CONFLICT (obligacion_id, anio, mes) DO UPDATE
           SET saldo=EXCLUDED.saldo, huella=EXCLUDED.huella, calculado_en=CURRENT_TIMESTAMP
        """,
        (int(obligacion_id), hoy.year, hoy.month, saldo, huella),
    )
    return saldo


_LIQUIDACION_EN_CURSO = False


def programar_liquidacion(obligacion_ids: list[int]) -> None:
    global _LIQUIDACION_EN_CURSO
    if _LIQUIDACION_EN_CURSO or not obligacion_ids:
        return
    _LIQUIDACION_EN_CURSO = True
    import threading

    ids = list(dict.fromkeys(int(x) for x in obligacion_ids))

    def _correr():
        global _LIQUIDACION_EN_CURSO
        try:
            reconstruir_liquidaciones(ids)
        finally:
            _LIQUIDACION_EN_CURSO = False

    threading.Thread(target=_correr, daemon=True, name="crm-liquidacion").start()


def reconstruir_liquidaciones(obligacion_ids: Optional[list[int]] = None) -> int:
    conn = db.get_connection()
    hechos = 0
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if not _table_exists(cur, "crm_liquidacion_mes"):
                    return 0
                if obligacion_ids:
                    ids = [int(x) for x in obligacion_ids]
                else:
                    cur.execute("SELECT id FROM obligaciones")
                    ids = [int(r["id"]) for r in cur.fetchall()]
                for oid in ids:
                    _guardar_liquidacion(cur, oid)
                    hechos += 1
                    # Un lote corto evita acumular liquidaciones en memoria.
                    if hechos % 5 == 0:
                        conn.commit()
        return hechos
    finally:
        conn.release()


def backfill_liquidaciones_pendientes() -> int:
    """Completa en segundo plano las cuentas que aún no tienen saldo del mes."""
    conn = db.get_connection()
    hechos = 0
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if not _table_exists(cur, "crm_liquidacion_mes"):
                return 0
            hoy = hoy_colombia()
            filtro_crm = ""
            if _column_exists(cur, "procesos", "excluir_crm"):
                filtro_crm = """
                  AND NOT EXISTS (
                    SELECT 1
                    FROM proceso_obligaciones po
                    JOIN procesos p ON p.radicado_interno=po.radicado_interno
                    WHERE po.obligacion_id=o.id
                      AND COALESCE(p.excluir_crm, FALSE) = TRUE
                  )
                """
            cur.execute(
                f"""
                SELECT o.id
                FROM obligaciones o
                LEFT JOIN crm_liquidacion_mes c
                  ON c.obligacion_id=o.id AND c.anio=%s AND c.mes=%s
                WHERE (c.obligacion_id IS NULL OR c.saldo IS NULL)
                {filtro_crm}
                ORDER BY o.id
                """,
                (hoy.year, hoy.month),
            )
            ids = [int(r["id"]) for r in cur.fetchall()]
        for oid in ids:
            # No usar "with conn": al salir devuelve la conexión al pool y la cierra.
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                _guardar_liquidacion(cur, oid)
            conn.commit()
            hechos += 1
        return hechos
    finally:
        conn.release()


def saldo_liquidador(obligacion_id: Optional[int], cur=None) -> Optional[float]:
    if not obligacion_id:
        return None
    if cur is None:
        conn = db.get_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as propio:
                return saldos_guardados(propio, [int(obligacion_id)]).get(int(obligacion_id))
        finally:
            conn.release()
    return saldos_guardados(cur, [int(obligacion_id)]).get(int(obligacion_id))


def _saldo_lista(cur, obligacion_id: Optional[int], inmueble_id: Optional[int]) -> Optional[float]:
    return saldo_liquidador(obligacion_id, cur)


def _fecha_simple(valor: Any) -> Optional[date]:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()[:10]
    if not texto:
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def _mora_dias(cur, inmueble_id: Optional[int], hoy: date, fecha_exigibilidad: Any = None) -> int:
    if not inmueble_id or not _table_exists(cur, "expensas_ph"):
        inicio = _fecha_simple(fecha_exigibilidad)
        if inicio and inicio < hoy:
            return (hoy - inicio).days
        return 0
    cur.execute(
        """
        SELECT MIN(fecha_vencimiento) AS primera
        FROM expensas_ph
        WHERE inmueble_id=%s
          AND UPPER(COALESCE(estado, 'EN MORA')) NOT IN ('PAGADO', 'PAGADA', 'CANCELADO', 'CANCELADA')
        """,
        (int(inmueble_id),),
    )
    row = cur.fetchone()
    primera = row.get("primera") if row else None
    if isinstance(primera, datetime):
        primera = primera.date()
    if isinstance(primera, date) and primera < hoy:
        return (hoy - primera).days
    return 0


def _saldo_ficha(obligacion_id: Optional[int]) -> Optional[float]:
    return saldo_liquidador(obligacion_id)


def _ultima_gestion(cur, radicado: str, obligacion_id: Optional[int], inmueble_id: Optional[int]) -> Optional[dict]:
    if not _table_exists(cur, "gestiones_crm"):
        return None
    condiciones = ["radicado_interno=%s"]
    params: list[Any] = [radicado]
    if obligacion_id:
        condiciones.append("obligacion_id=%s")
        params.append(int(obligacion_id))
    if inmueble_id:
        condiciones.append("(radicado_interno IS NULL AND inmueble_id=%s)")
        params.append(int(inmueble_id))
    cur.execute(
        f"""
        SELECT tipo_contacto, resumen, usuario, fecha
        FROM gestiones_crm
        WHERE ({' OR '.join(condiciones)})
          AND COALESCE(anulado, FALSE)=FALSE
        ORDER BY fecha DESC
        LIMIT 1
        """,
        params,
    )
    row = cur.fetchone()
    return dict(row) if row else None


def _tiene_gestiones(cur, radicado: str, obligacion_id: Optional[int], inmueble_id: Optional[int]) -> bool:
    return _ultima_gestion(cur, radicado, obligacion_id, inmueble_id) is not None


def listar_conjuntos(cur) -> list[dict]:
    cur.execute(
        """
        SELECT id, nombre
        FROM conjuntos_residenciales
        WHERE COALESCE(activo, TRUE)=TRUE
        ORDER BY nombre
        """
    )
    return [dict(r) for r in cur.fetchall()]


def _sql_cuentas_base(cur=None) -> str:
    cobro = clausula_proceso_es_cobro("p")
    excluir_crm = _clausula_no_excluido_crm(cur)
    asignacion_select = "NULL::integer AS auxiliar_id, NULL::text AS auxiliar_nombre"
    asignacion_join = ""
    if cur is not None and _table_exists(cur, "crm_cuenta_asignacion"):
        asignacion_select = "asig.auxiliar_id, aux.nombre AS auxiliar_nombre"
        asignacion_join = """
        LEFT JOIN crm_cuenta_asignacion asig ON asig.radicado_interno=p.radicado_interno
        LEFT JOIN abogados aux ON aux.id=asig.auxiliar_id
        """
    return f"""
        SELECT
            p.radicado_interno,
            p.radicado_rama,
            p.tipo_cartera,
            p.naturaleza,
            p.estado,
            p.inmueble_id,
            COALESCE(tit.nombre, deu.nombre, dem.nombres, '') AS deudor_nombre,
            COALESCE(tit.identificacion, deu.identificacion, dem.identificaciones, '') AS deudor_identificacion,
            COALESCE(tit.id, deu.id) AS deudor_contacto_id,
            COALESCE(partes.texto, '') AS partes_busqueda,
            pob.obligacion_id,
            i.conjunto_id,
            COALESCE(cr.nombre, i.conjunto_residencial, '') AS conjunto_nombre,
            i.torre_apto,
            COALESCE(acr.nombre, demte.nombre, '') AS acreedor_nombre,
            COALESCE(tob.nombre, o.tipo_titulo, '') AS tipo_obligacion_nombre,
            COALESCE(o.numero_documento, '') AS numero_obligacion,
            o.fecha_exigibilidad,
            {asignacion_select}
        FROM procesos p
        LEFT JOIN inmuebles_ph i ON i.id=p.inmueble_id
        LEFT JOIN conjuntos_residenciales cr ON cr.id=i.conjunto_id
        {asignacion_join}
        LEFT JOIN LATERAL (
            SELECT po.obligacion_id
            FROM proceso_obligaciones po
            WHERE po.radicado_interno=p.radicado_interno
            ORDER BY po.es_principal DESC, po.id
            LIMIT 1
        ) pob ON TRUE
        LEFT JOIN obligaciones o ON o.id=pob.obligacion_id
        LEFT JOIN tipos_obligacion tob ON tob.id=o.tipo_obligacion_id
        LEFT JOIN contactos acr ON acr.id=o.acreedor_contacto_id
        LEFT JOIN LATERAL (
            SELECT c.id, c.nombre, c.identificacion
            FROM obligacion_partes op
            JOIN contactos c ON c.id=op.contacto_id
            WHERE op.obligacion_id=pob.obligacion_id
              AND op.rol='DEUDOR'
            ORDER BY op.es_principal DESC, c.nombre
            LIMIT 1
        ) deu ON TRUE
        LEFT JOIN LATERAL (
            SELECT c.nombre
            FROM proceso_partes pp
            JOIN contactos c ON c.id=pp.contacto_id
            WHERE pp.radicado_interno=p.radicado_interno
              AND UPPER(pp.rol)='DEMANDANTE'
            ORDER BY pp.es_principal DESC, c.nombre
            LIMIT 1
        ) demte ON TRUE
        LEFT JOIN LATERAL (
            SELECT c.id, c.nombre, c.identificacion
            FROM inmueble_propietarios ip
            JOIN contactos c ON c.id=ip.contacto_id
            WHERE ip.inmueble_id=p.inmueble_id
            ORDER BY ip.es_principal DESC, c.nombre
            LIMIT 1
        ) tit ON TRUE
        LEFT JOIN LATERAL (
            SELECT STRING_AGG(DISTINCT COALESCE(c.nombre,'') || ' ' || COALESCE(c.identificacion,''), ' | ') AS texto
            FROM contactos c
            WHERE c.id IN (
                SELECT ip2.contacto_id FROM inmueble_propietarios ip2 WHERE ip2.inmueble_id=p.inmueble_id
                UNION
                SELECT op2.contacto_id FROM obligacion_partes op2 WHERE op2.obligacion_id=pob.obligacion_id
                UNION
                SELECT pp2.contacto_id FROM proceso_partes pp2 WHERE pp2.radicado_interno=p.radicado_interno
            )
        ) partes ON TRUE
        LEFT JOIN LATERAL (
            SELECT
                STRING_AGG(DISTINCT c.identificacion, '|' ORDER BY c.identificacion) AS identificaciones,
                STRING_AGG(DISTINCT c.nombre, ' | ' ORDER BY c.nombre) AS nombres
            FROM proceso_partes pp
            JOIN contactos c ON c.id=pp.contacto_id
            WHERE pp.radicado_interno=p.radicado_interno
              AND UPPER(pp.rol)='DEMANDADO'
        ) dem ON TRUE
        WHERE UPPER(COALESCE(p.estado,'ACTIVO')) <> 'INACTIVO'
          AND {cobro}
          {excluir_crm}
    """


def _coincide_busqueda(cuenta: dict, q: str) -> bool:
    if not q:
        return True
    needle = _sin_tildes(q).casefold()
    digits = re.sub(r"\D", "", q)
    campos = [
        cuenta.get("deudor_nombre"),
        cuenta.get("deudor_identificacion"),
        cuenta.get("torre_apto"),
        cuenta.get("conjunto_nombre"),
        cuenta.get("acreedor_nombre"),
        cuenta.get("tipo_obligacion_nombre"),
        cuenta.get("numero_obligacion"),
        cuenta.get("radicado_interno"),
        cuenta.get("radicado_rama"),
        cuenta.get("etiqueta"),
        cuenta.get("partes_busqueda"),
        cuenta.get("nombre_visible"),
    ]
    blob = _sin_tildes(" ".join(str(c or "") for c in campos)).casefold()
    if needle in blob:
        return True
    if digits and digits in re.sub(r"\D", "", str(cuenta.get("deudor_identificacion") or "") + str(cuenta.get("partes_busqueda") or "")):
        return True
    return False


def listar_cuentas(
    cur,
    *,
    q: str = "",
    conjunto_id: Optional[int] = None,
    etapa: str = "",
    estado: str = "hoy",
    vista: str = "todas",
    auxiliar_id: Optional[int] = None,
    pagina: int = 1,
    probabilidad: str = "",
) -> dict:
    hoy = hoy_colombia()
    cur.execute(_sql_cuentas_base(cur) + " ORDER BY p.radicado_interno DESC")
    filas = [dict(r) for r in cur.fetchall()]
    cuentas = []
    vista_n = str(vista or "todas").strip() or "todas"
    candidatas = []
    for fila in filas:
        if conjunto_id and int(fila.get("conjunto_id") or 0) != int(conjunto_id):
            continue
        if vista_n == "mias":
            if not auxiliar_id or int(fila.get("auxiliar_id") or 0) != int(auxiliar_id):
                continue
        elif vista_n == "sin_asignar":
            if fila.get("auxiliar_id"):
                continue
        etapa_n = str(etapa or "").strip().upper()
        if etapa_n in {"JURIDICO", "PREJURIDICO"}:
            if str(fila.get("tipo_cartera") or "").upper() != etapa_n:
                continue
        nombre = str(fila.get("deudor_nombre") or "").split("|")[0].strip()
        fila["deudor_nombre_crudo"] = nombre
        fila["deudor_nombre"] = nombre_para_mostrar(nombre)
        fila["ubicacion"] = nomenclatura_cuenta(
            conjunto=fila.get("conjunto_nombre"),
            torre_apto=fila.get("torre_apto"),
            tipo_obligacion=fila.get("tipo_obligacion_nombre"),
            numero_obligacion=fila.get("numero_obligacion"),
        )
        fila["etiqueta"] = fila["deudor_nombre"]
        if not _coincide_busqueda(fila, q):
            continue
        candidatas.append(fila)

    radicados = [str(f["radicado_interno"]) for f in candidatas]
    obligaciones = [int(f["obligacion_id"]) for f in candidatas if f.get("obligacion_id")]
    gestiones = {}
    if radicados and _table_exists(cur, "gestiones_crm"):
        cur.execute(
            """
            SELECT DISTINCT ON (radicado_interno)
                   radicado_interno, tipo_contacto, resumen, usuario, fecha
            FROM gestiones_crm
            WHERE radicado_interno = ANY(%s)
              AND COALESCE(anulado, FALSE)=FALSE
            ORDER BY radicado_interno, fecha DESC
            """,
            (radicados,),
        )
        gestiones = {str(r["radicado_interno"]): dict(r) for r in cur.fetchall()}
    banderas_map = {}
    if radicados and _table_exists(cur, "crm_cuenta_banderas"):
        cur.execute(
            """
            SELECT radicado_interno, no_contactar, acuerdo_por_verificar
            FROM crm_cuenta_banderas
            WHERE radicado_interno = ANY(%s)
            """,
            (radicados,),
        )
        banderas_map = {str(r["radicado_interno"]): dict(r) for r in cur.fetchall()}
    acuerdos = {}
    if obligaciones:
        cur.execute(
            """
            SELECT DISTINCT ON (obligacion_id) *
            FROM acuerdos_pago
            WHERE obligacion_id = ANY(%s)
              AND UPPER(COALESCE(estado,'')) NOT IN ('ANULADO','ELIMINADO')
            ORDER BY obligacion_id, id DESC
            """,
            (obligaciones,),
        )
        acuerdos = {int(r["obligacion_id"]): dict(r) for r in cur.fetchall()}
    cuotas_map: dict[int, list] = {}
    acuerdo_ids = [int(a["id"]) for a in acuerdos.values()]
    if acuerdo_ids:
        cur.execute(
            """
            SELECT *
            FROM acuerdos_pago_cuotas
            WHERE acuerdo_id = ANY(%s)
            ORDER BY acuerdo_id, numero_cuota
            """,
            (acuerdo_ids,),
        )
        for r in cur.fetchall():
            cuotas_map.setdefault(int(r["acuerdo_id"]), []).append(dict(r))

    saldos_mes = saldos_en_cache(cur, obligaciones)
    visibles_nombre = {}
    ids_contacto = [int(f["deudor_contacto_id"]) for f in candidatas if f.get("deudor_contacto_id")]
    if ids_contacto and _table_exists(cur, "crm_nombre_visible"):
        cur.execute(
            "SELECT contacto_id, nombre_visible FROM crm_nombre_visible WHERE contacto_id = ANY(%s)",
            (ids_contacto,),
        )
        visibles_nombre = {int(r["contacto_id"]): r["nombre_visible"] for r in cur.fetchall()}
    for fila in candidatas:
        override = visibles_nombre.get(int(fila["deudor_contacto_id"])) if fila.get("deudor_contacto_id") else None
        fila["deudor_nombre"] = nombre_para_mostrar(fila.get("deudor_nombre_crudo"), override)
    for fila in candidatas:
        radicado = str(fila["radicado_interno"])
        ultima = gestiones.get(radicado)
        acuerdo = acuerdos.get(int(fila["obligacion_id"])) if fila.get("obligacion_id") else None
        cuotas = cuotas_map.get(int(acuerdo["id"]), []) if acuerdo else []
        saldo = saldos_mes.get(int(fila["obligacion_id"])) if fila.get("obligacion_id") else None
        estado_info = clasificar_estado(
            saldo=saldo,
            tiene_gestiones=ultima is not None,
            acuerdo=acuerdo,
            cuotas=cuotas,
            hoy=hoy,
        )
        marcas = banderas_map.get(radicado) or {}
        fila.update(
            {
                "saldo": saldo,
                "mora_dias": 0,
                "estado_cuenta": estado_info,
                "ultima_gestion": ultima,
                "no_contactar": bool(marcas.get("no_contactar")),
                "acuerdo_por_verificar": bool(marcas.get("acuerdo_por_verificar")),
                "acuerdo": acuerdo,
            }
        )
        if ultima:
            ultima["usuario_visible"] = rotulo_usuario(ultima.get("usuario"))
        cuentas.append(fila)

    # Probabilidad de pago: lee el puntaje guardado del mes (no recalcula).
    import crm_probabilidad_service

    crm_probabilidad_service.adjuntar(cur, cuentas)
    niveles_probabilidad = {n: 0 for n in crm_probabilidad_service.NIVELES}
    for cuenta in cuentas:
        prob = cuenta.get("probabilidad")
        if prob:
            niveles_probabilidad[prob["nivel"]] = niveles_probabilidad.get(prob["nivel"], 0) + 1
    probabilidad_n = str(probabilidad or "").strip()
    if probabilidad_n in crm_probabilidad_service.NIVELES:
        cuentas = [c for c in cuentas if (c.get("probabilidad") or {}).get("nivel") == probabilidad_n]
    else:
        probabilidad_n = ""

    conteos = {codigo: 0 for codigo, _ in ESTADOS_CUENTA}
    conteos["todas"] = len(cuentas)
    por_hoy = []
    for cuenta in cuentas:
        codigo = cuenta["estado_cuenta"]["codigo"]
        conteos[codigo] = conteos.get(codigo, 0) + 1
        gestionar_hoy = (
            not cuenta["no_contactar"]
            and codigo in {"sin_gestionar", "acuerdo_incumplido"}
        )
        if gestionar_hoy:
            por_hoy.append(cuenta)
    conteos["hoy"] = len(por_hoy)

    estado_n = str(estado or "hoy").strip() or "hoy"
    if estado_n == "hoy":
        visibles = por_hoy
    elif estado_n == "todas":
        visibles = cuentas
    else:
        visibles = [c for c in cuentas if c["estado_cuenta"]["codigo"] == estado_n]

    prioridad = {
        "acuerdo_incumplido": 0,
        "sin_gestionar": 1,
        "en_gestion": 2,
        "acuerdo_vigente": 3,
        "pagada": 4,
    }
    visibles.sort(
        key=lambda c: (
            prioridad.get(c["estado_cuenta"]["codigo"], 9),
            # Dentro de cada estado, primero el puntaje más alto.
            -((c.get("probabilidad") or {}).get("puntaje") if (c.get("probabilidad") or {}).get("puntaje") is not None else -1),
            -(c.get("mora_dias") or 0),
            str(c.get("deudor_nombre") or ""),
        )
    )
    otras = [c for c in cuentas if c not in visibles] if estado_n == "hoy" else []
    pagina_n = max(1, int(pagina or 1))
    tamano = 40
    inicio = (pagina_n - 1) * tamano
    pagina_visibles = visibles[inicio : inicio + tamano]
    return {
        "cuentas": pagina_visibles,
        "otras": otras[:12],
        "conteos": conteos,
        "total_filtrado": len(cuentas),
        "total_vista": len(visibles),
        "pagina": pagina_n,
        "paginas": max(1, (len(visibles) + tamano - 1) // tamano),
        "hoy": hoy,
        "niveles_probabilidad": niveles_probabilidad,
        "probabilidad": probabilidad_n,
    }


def _propietarios(cur, cuenta: dict) -> list[dict]:
    propietarios: list[dict] = []
    inmueble_id = cuenta.get("inmueble_id")
    if inmueble_id and _table_exists(cur, "inmueble_propietarios"):
        cur.execute(
            """
            SELECT c.id, c.identificacion, c.nombre, c.telefono, c.email, ip.es_principal
            FROM inmueble_propietarios ip
            JOIN contactos c ON c.id=ip.contacto_id
            WHERE ip.inmueble_id=%s
            ORDER BY ip.es_principal DESC, c.nombre ASC
            """,
            (int(inmueble_id),),
        )
        propietarios = [dict(r) for r in cur.fetchall()]
    if not propietarios and cuenta.get("obligacion_id"):
        cur.execute(
            """
            SELECT c.id, c.identificacion, c.nombre, c.telefono, c.email, op.es_principal
            FROM obligacion_partes op
            JOIN contactos c ON c.id=op.contacto_id
            WHERE op.obligacion_id=%s
              AND op.rol='DEUDOR'
            ORDER BY op.es_principal DESC, c.nombre ASC
            """,
            (int(cuenta["obligacion_id"]),),
        )
        propietarios = [dict(r) for r in cur.fetchall()]
    if not propietarios and cuenta.get("radicado_interno"):
        cur.execute(
            """
            SELECT c.id, c.identificacion, c.nombre, c.telefono, c.email, pp.es_principal
            FROM proceso_partes pp
            JOIN contactos c ON c.id=pp.contacto_id
            WHERE pp.radicado_interno=%s
              AND UPPER(pp.rol)='DEMANDADO'
            ORDER BY pp.es_principal DESC, c.nombre ASC
            """,
            (cuenta["radicado_interno"],),
        )
        propietarios = [dict(r) for r in cur.fetchall()]

    canales_ok = _table_exists(cur, "contacto_canales")
    for prop in propietarios:
        canales = []
        if canales_ok and prop.get("id"):
            cur.execute(
                """
                SELECT id, tipo, valor, es_principal, fuente, fecha_reporte
                FROM contacto_canales
                WHERE contacto_id=%s
                ORDER BY es_principal DESC, tipo, valor
                """,
                (int(prop["id"]),),
            )
            canales = [dict(r) for r in cur.fetchall()]
        if not canales:
            if prop.get("telefono"):
                canales.append(
                    {
                        "tipo": "TELEFONO",
                        "valor": prop["telefono"],
                        "es_principal": True,
                        "fuente": "",
                        "fecha_reporte": None,
                    }
                )
            if prop.get("email"):
                canales.append(
                    {
                        "tipo": "EMAIL",
                        "valor": prop["email"],
                        "es_principal": True,
                        "fuente": "",
                        "fecha_reporte": None,
                    }
                )
        visibles = []
        marcas = {}
        if prop.get("id") and _table_exists(cur, "crm_contacto_marcas"):
            cur.execute(
                """
                SELECT tipo, valor, estado, marcado_por, marcado_en
                FROM crm_contacto_marcas
                WHERE contacto_id=%s
                """,
                (int(prop["id"]),),
            )
            for marca in cur.fetchall():
                marcas[(str(marca["tipo"]).upper(), str(marca["valor"]))] = dict(marca)
        for canal in canales:
            tipo = str(canal.get("tipo") or "").upper()
            if tipo in {"TELEFONO", "CELULAR", "MOVIL"} and not es_celular(canal.get("valor")):
                continue
            marca = marcas.get((tipo if tipo != "CELULAR" else "TELEFONO", str(canal.get("valor") or "")))
            if not marca and tipo == "TELEFONO":
                marca = marcas.get(("TELEFONO", str(canal.get("valor") or "")))
            canal["marca"] = (marca or {}).get("estado") or ""
            canal["marca_por"] = (marca or {}).get("marcado_por") or ""
            canal["marca_en"] = (marca or {}).get("marcado_en")
            visibles.append(canal)
        prop["canales"] = visibles
        prop["nombre"] = nombre_para_mostrar(prop.get("nombre"))
        prop["rol_visible"] = "Deudor principal" if prop.get("es_principal") else "Copropietario"
    return propietarios


def _historial(cur, cuenta: dict) -> list[dict]:
    historial: list[dict] = []
    if _table_exists(cur, "gestiones_crm"):
        condiciones = ["radicado_interno=%s"]
        params: list[Any] = [cuenta["radicado_interno"]]
        if cuenta.get("obligacion_id"):
            condiciones.append("obligacion_id=%s")
            params.append(int(cuenta["obligacion_id"]))
        if cuenta.get("inmueble_id"):
            condiciones.append("(radicado_interno IS NULL AND inmueble_id=%s)")
            params.append(int(cuenta["inmueble_id"]))
        cur.execute(
            f"""
            SELECT id, tipo_contacto AS tipo,
                   identificacion_deudor AS deudor_nombre,
                   resumen, promesa_pago_fecha AS promesa,
                   usuario, fecha, canal, resultado_contacto, resultado_gestion, promesa_valor
            FROM gestiones_crm
            WHERE ({' OR '.join(condiciones)})
              AND COALESCE(anulado, FALSE)=FALSE
            ORDER BY fecha DESC
            LIMIT 200
            """,
            params,
        )
        import crm_tipificacion

        historial = []
        for r in cur.fetchall():
            fila = dict(r) | {"tabla_origen": "gestiones_crm"}
            fila["tipificacion"] = crm_tipificacion.etiqueta_fila(fila)
            historial.append(fila)

    if _table_exists(cur, "gestiones_cartera"):
        ids_deudores = [
            str(x).strip()
            for x in str(cuenta.get("identificaciones_demandado") or cuenta.get("deudor_identificacion") or "").split("|")
            if str(x).strip()
        ]
        if ids_deudores:
            cur.execute(
                """
                SELECT * FROM gestiones_cartera
                WHERE REGEXP_REPLACE(
                    COALESCE(identificacion_deudor::text,''),
                    '[^0-9]', '', 'g'
                ) = ANY(%s)
                LIMIT 200
                """,
                (ids_deudores,),
            )
            for r in cur.fetchall():
                d = dict(r)
                if d.get("anulado") is True or str(d.get("estado", "")).upper() == "ANULADO":
                    continue
                gestion_fecha = next(
                    (
                        d.get(name)
                        for name in (
                            "fecha",
                            "fecha_gestion",
                            "created_at",
                            "createdAt",
                            "timestamp",
                            "fecha_registro",
                            "created",
                        )
                        if d.get(name) is not None
                    ),
                    None,
                )
                g_id = d.get("id") or d.get("id_gestion") or d.get("gestion_id")
                historial.append(
                    {
                        "id": g_id,
                        "tipo": d.get("tipo_contacto") or "WhatsApp IA",
                        "deudor_nombre": d.get("identificacion_deudor") or "",
                        "resumen": d.get("resumen", ""),
                        "promesa": d.get("promesa_pago_fecha"),
                        "usuario": d.get("usuario", USUARIO_SISTEMA),
                        "fecha": gestion_fecha,
                        "tabla_origen": "gestiones_cartera",
                    }
                )
    for item in historial:
        item["usuario_visible"] = rotulo_usuario(item.get("usuario"))
    historial.sort(key=lambda x: str(x.get("fecha") or ""), reverse=True)
    return historial


def cargar_cuenta(cur, radicado: str) -> Optional[dict]:
    rid = str(radicado or "").strip()
    if not rid:
        return None
    cur.execute(_sql_cuentas_base(cur) + " AND p.radicado_interno=%s LIMIT 1", (rid,))
    row = cur.fetchone()
    if not row:
        return None
    cuenta = dict(row)
    nombre = str(cuenta.get("deudor_nombre") or "").split("|")[0].strip()
    override = None
    if cuenta.get("deudor_contacto_id") and _table_exists(cur, "crm_nombre_visible"):
        cur.execute(
            "SELECT nombre_visible FROM crm_nombre_visible WHERE contacto_id=%s",
            (int(cuenta["deudor_contacto_id"]),),
        )
        fila_nombre = cur.fetchone()
        if fila_nombre:
            override = fila_nombre["nombre_visible"] if isinstance(fila_nombre, dict) else fila_nombre[0]
    cuenta["deudor_nombre"] = nombre_para_mostrar(nombre, override)
    cuenta["ubicacion"] = nomenclatura_cuenta(
        conjunto=cuenta.get("conjunto_nombre"),
        torre_apto=cuenta.get("torre_apto"),
        tipo_obligacion=cuenta.get("tipo_obligacion_nombre"),
        numero_obligacion=cuenta.get("numero_obligacion"),
    )
    cuenta["etiqueta"] = cuenta["deudor_nombre"]
    propietarios = _propietarios(cur, cuenta)
    if propietarios and not cuenta.get("deudor_nombre"):
        cuenta["deudor_nombre"] = propietarios[0].get("nombre") or ""
        cuenta["deudor_identificacion"] = propietarios[0].get("identificacion") or ""
        cuenta["etiqueta"] = _etiqueta_de_fila(cuenta)
    hoy = hoy_colombia()
    ultima = _ultima_gestion(cur, rid, cuenta.get("obligacion_id"), cuenta.get("inmueble_id"))
    acuerdo = _acuerdo_cuenta(
        cur,
        obligacion_id=cuenta.get("obligacion_id"),
        inmueble_id=cuenta.get("inmueble_id"),
        identificacion=str(cuenta.get("deudor_identificacion") or "").split("|")[0],
    )
    cuotas = _cuotas_acuerdo(cur, int(acuerdo["id"])) if acuerdo else []
    saldo = saldo_liquidador(cuenta.get("obligacion_id"), cur)
    for cuota in cuotas:
        fecha = cuota.get("fecha_vencimiento")
        if isinstance(fecha, datetime):
            fecha = fecha.date()
        cuota["dia_no_habil"] = bool(isinstance(fecha, date) and es_dia_no_habil(fecha))
    estado_info = clasificar_estado(
        saldo=saldo,
        tiene_gestiones=ultima is not None,
        acuerdo=acuerdo,
        cuotas=cuotas,
        hoy=hoy,
    )
    pagado = 0.0
    cumplidas = 0
    proxima = None
    for cuota in cuotas:
        if cuota.get("anulado"):
            continue
        if str(cuota.get("estado") or "").upper() in {"CUMPLIDO", "PAGADA"}:
            cumplidas += 1
            pagado += float(cuota.get("valor_cuota") or 0)
        elif proxima is None:
            proxima = cuota
    cuenta.update(
        {
            "propietarios": propietarios,
            "historial": _historial(cur, cuenta),
            "saldo": saldo,
            "mora_dias": _mora_dias(
                cur,
                cuenta.get("inmueble_id"),
                hoy,
                cuenta.get("fecha_exigibilidad"),
            ),
            "estado_cuenta": estado_info,
            "banderas": _banderas(cur, rid),
            "acuerdo": acuerdo,
            "cuotas": cuotas,
            "acuerdo_pagado": pagado,
            "acuerdo_cumplidas": cumplidas,
            "proxima_cuota": proxima,
            "ultima_gestion": ultima,
        }
    )
    import crm_probabilidad_service

    crm_probabilidad_service.adjuntar(cur, [cuenta])
    return cuenta


def identificacion_vinculada(
    cur,
    *,
    ident: str,
    obligacion_id: int | None,
    radicado: str | None,
    inmueble_id: int | None,
) -> bool:
    digits = "REGEXP_REPLACE(COALESCE(c.identificacion::text,''),'[^0-9]','','g')"
    needle = "REGEXP_REPLACE(%s,'[^0-9]','','g')"

    if obligacion_id:
        cur.execute(
            f"""
            SELECT 1
            FROM obligacion_partes op
            JOIN contactos c ON c.id=op.contacto_id
            WHERE op.obligacion_id=%s
              AND op.rol='DEUDOR'
              AND {digits} = {needle}
            LIMIT 1
            """,
            (int(obligacion_id), ident),
        )
        if cur.fetchone():
            return True

    if radicado and _table_exists(cur, "proceso_partes"):
        cur.execute(
            f"""
            SELECT 1
            FROM proceso_partes pp
            JOIN contactos c ON c.id=pp.contacto_id
            WHERE pp.radicado_interno=%s
              AND UPPER(pp.rol)='DEMANDADO'
              AND {digits} = {needle}
            LIMIT 1
            """,
            (radicado, ident),
        )
        if cur.fetchone():
            return True

    if inmueble_id and _table_exists(cur, "inmueble_propietarios"):
        cur.execute(
            f"""
            SELECT 1
            FROM inmueble_propietarios ip
            JOIN contactos c ON c.id=ip.contacto_id
            WHERE ip.inmueble_id=%s
              AND {digits} = {needle}
            LIMIT 1
            """,
            (int(inmueble_id), ident),
        )
        if cur.fetchone():
            return True

    return False


def _honorarios_o_nulo(valor: Any) -> Optional[float]:
    texto = str(valor or "").strip().replace(",", ".")
    if not texto:
        return None
    try:
        numero = float(texto)
    except ValueError as exc:
        raise ValueError("Los honorarios deben ser un valor numérico.") from exc
    if numero < 0:
        raise ValueError("Los honorarios no pueden ser negativos.")
    return round(numero, 2)


def registrar_acuerdo(
    cur,
    request,
    *,
    radicado: str,
    identificacion_deudor: str,
    valor_acordado: float,
    numero_cuotas: int,
    dia_pago: int,
    mes_inicio: str,
    observaciones: str = "",
    meses_pago: list[str] | None = None,
    honorarios: Any = None,
    cuenta_pago: str = "",
) -> dict:
    cuenta = cargar_cuenta(cur, radicado)
    if not cuenta:
        raise ValueError("No se encontró la cuenta.")
    if cuenta["banderas"].get("no_contactar"):
        raise ValueError("Esta cuenta está marcada como no contactar.")
    if cuenta["estado_cuenta"]["codigo"] == "acuerdo_vigente":
        raise ValueError("Esta cuenta ya tiene un acuerdo vigente.")

    ident = str(identificacion_deudor or cuenta.get("deudor_identificacion") or "").strip()
    if not ident:
        raise ValueError("Seleccione el deudor del acuerdo.")

    if not identificacion_vinculada(
        cur,
        ident=ident,
        obligacion_id=cuenta.get("obligacion_id"),
        radicado=cuenta.get("radicado_interno"),
        inmueble_id=cuenta.get("inmueble_id"),
    ):
        raise ValueError("La identificación no corresponde a un deudor de esta cuenta.")

    total = round(float(valor_acordado or 0), 2)
    if total <= 0:
        raise ValueError("El valor del acuerdo debe ser mayor que cero.")
    if meses_pago:
        fechas = fechas_cuotas_meses(meses_pago, dia_pago)
        if int(numero_cuotas or 0) != len(fechas):
            raise ValueError("El número de cuotas debe coincidir con los meses seleccionados.")
    else:
        fechas = fechas_cuotas_mensuales(mes_inicio, dia_pago, numero_cuotas)
    n = len(fechas)
    primera = fechas[0]

    cur.execute(
        """
        SELECT identificacion, nombre, telefono
        FROM contactos
        WHERE identificacion=%s
           OR REGEXP_REPLACE(COALESCE(identificacion::text,''),'[^0-9]','','g')
              = REGEXP_REPLACE(%s,'[^0-9]','','g')
        LIMIT 1
        """,
        (ident, ident),
    )
    persona = cur.fetchone()
    nombre_real = str((persona or {}).get("nombre") or cuenta.get("deudor_nombre") or ident)
    telefono_real = str((persona or {}).get("telefono") or "")
    ident_real = str((persona or {}).get("identificacion") or ident)
    abogado_id = str(getattr(request.state, "user_id", "") or "") or None
    usuario = nombre_usuario_sesion(request)

    cur.execute(
        """
        INSERT INTO acuerdos_pago
            (inmueble_id, obligacion_id, identificacion_deudor, nombre_deudor, telefono,
             valor_acordado, numero_cuotas, cuota_actual, fecha_compromiso,
             estado, origen, observaciones, abogado_id, frecuencia, honorarios, cuenta_pago)
        VALUES (%s,%s,%s,%s,%s,%s,%s,1,%s,'PENDIENTE','ABOGADO_HUMANO',%s,%s,'MENSUAL',%s,%s)
        RETURNING id
        """,
        (
            cuenta.get("inmueble_id"),
            cuenta.get("obligacion_id"),
            ident_real,
            nombre_real,
            telefono_real,
            total,
            n,
            primera,
            str(observaciones or "").strip(),
            abogado_id,
            _honorarios_o_nulo(honorarios),
            str(cuenta_pago or "").strip() or None,
        ),
    )
    acuerdo_id = int(cur.fetchone()["id"])

    cuota_base = round(total / n, 2)
    acumulado = 0.0
    for numero, fecha_cuota in enumerate(fechas, start=1):
        valor_cuota = cuota_base if numero < n else round(total - acumulado, 2)
        if numero < n:
            acumulado += valor_cuota
        cur.execute(
            """
            INSERT INTO acuerdos_pago_cuotas
                (acuerdo_id, numero_cuota, fecha_vencimiento, valor_cuota, abogado_id)
            VALUES (%s,%s,%s,%s,%s)
            """,
            (acuerdo_id, numero, fecha_cuota, valor_cuota, abogado_id),
        )

    meses = ", ".join(f.strftime("%m-%Y") for f in fechas)
    resumen = (
        f"[ACUERDO DE PAGO #{acuerdo_id}] Acuerdo por ${total:,.0f} "
        f"en {n} cuota(s) mensuales de ${cuota_base:,.0f}. "
        f"Día de pago: {int(dia_pago)}. Meses: {meses}."
    )
    if _table_exists(cur, "gestiones_crm"):
        cur.execute(
            """
            INSERT INTO gestiones_crm
                (radicado_interno, inmueble_id, obligacion_id, identificacion_deudor,
                 tipo_contacto, resumen, promesa_pago_fecha, usuario, estado)
            VALUES (%s,%s,%s,%s,'Acuerdo Manual',%s,NULL,%s,'ACTIVO')
            """,
            (
                cuenta.get("radicado_interno"),
                cuenta.get("inmueble_id"),
                cuenta.get("obligacion_id"),
                ident_real,
                resumen,
                usuario,
            ),
        )
    limpiar_banderas_por_acuerdo(
        cur,
        radicado=cuenta.get("radicado_interno"),
        obligacion_id=cuenta.get("obligacion_id"),
        usuario=usuario,
    )
    return {"acuerdo_id": acuerdo_id, "primera": primera, "cuotas": n, "valor": total}


def listar_auxiliares(cur) -> list[dict]:
    if not _table_exists(cur, "abogados"):
        return []
    if _table_exists(cur, "perfiles"):
        cur.execute(
            """
            SELECT a.id, a.nombre, a.email
            FROM abogados a
            JOIN perfiles p ON p.id=a.perfil_id
            WHERE UPPER(p.codigo)='AUXILIAR_COBRO'
              AND COALESCE(a.activo, TRUE)=TRUE
            ORDER BY a.nombre
            """
        )
    else:
        cur.execute(
            """
            SELECT id, nombre, email
            FROM abogados
            WHERE COALESCE(activo, TRUE)=TRUE
            ORDER BY nombre
            """
        )
    return [dict(r) for r in cur.fetchall()]


def _auxiliar_valido(cur, auxiliar_id: int) -> dict:
    auxiliares = {int(a["id"]): a for a in listar_auxiliares(cur)}
    if int(auxiliar_id) not in auxiliares:
        raise ValueError("Seleccione un encargado de cobro activo.")
    return auxiliares[int(auxiliar_id)]


def asignar_cuentas(
    cur,
    *,
    radicados: list[str],
    auxiliar_id: Optional[int],
    usuario: str,
) -> int:
    if not _table_exists(cur, "crm_cuenta_asignacion"):
        raise ValueError("Falta la tabla de asignación de cartera. Aplique la migración pendiente.")
    ids = []
    for raw in radicados:
        rid = str(raw or "").strip()
        if rid and rid not in ids:
            ids.append(rid)
    if not ids:
        raise ValueError("Seleccione al menos una cuenta.")
    encargado_nombre = None
    if auxiliar_id:
        encargado_nombre = _auxiliar_valido(cur, int(auxiliar_id)).get("nombre")
        for rid in ids:
            cur.execute(
                """
                INSERT INTO crm_cuenta_asignacion
                    (radicado_interno, auxiliar_id, asignado_por, updated_at)
                VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (radicado_interno) DO UPDATE
                   SET auxiliar_id=EXCLUDED.auxiliar_id,
                       asignado_por=EXCLUDED.asignado_por,
                       updated_at=CURRENT_TIMESTAMP
                """,
                (rid, int(auxiliar_id), usuario),
            )
    else:
        cur.execute(
            "DELETE FROM crm_cuenta_asignacion WHERE radicado_interno = ANY(%s)",
            (ids,),
        )
    if _table_exists(cur, "crm_asignacion_auditoria"):
        for rid in ids:
            cur.execute(
                """
                INSERT INTO crm_asignacion_auditoria
                    (radicado_interno, auxiliar_id, encargado_nombre, asignado_por)
                VALUES (%s, %s, %s, %s)
                """,
                (rid, int(auxiliar_id) if auxiliar_id else None, encargado_nombre, usuario),
            )
    return len(ids)


def radicados_de_conjunto(cur, conjunto_id: int) -> list[str]:
    cur.execute(
        _sql_cuentas_base(cur) + " AND i.conjunto_id=%s ORDER BY p.radicado_interno",
        (int(conjunto_id),),
    )
    return [str(r["radicado_interno"]) for r in cur.fetchall()]


def puede_asignar_cartera(perfil_codigo: Any) -> bool:
    codigo = str(perfil_codigo or "").strip().upper()
    return codigo == "ADMIN"
