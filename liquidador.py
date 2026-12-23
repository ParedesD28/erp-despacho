"""Motor central de liquidación de crédito para Propiedad Horizontal."""
from datetime import date
import calendar
import os
import pandas as pd
from psycopg2.extras import RealDictCursor
import db
import tasas


_ORDEN_CONCEPTOS = (
    "Expensa Ordinaria",
    "Cuota Extraordinaria",
    "Gastos",
    "Abono",
)


def _ordenar_conceptos(conceptos_mes):
    """Orden estable: conceptos conocidos primero, luego el resto por nombre."""
    vistos = []
    for nombre in _ORDEN_CONCEPTOS:
        if nombre in conceptos_mes:
            vistos.append((nombre, float(conceptos_mes[nombre])))
    extras = sorted(
        (nombre, float(valor))
        for nombre, valor in conceptos_mes.items()
        if nombre not in _ORDEN_CONCEPTOS
    )
    return vistos + extras


def fecha_vencimiento_fin_mes(anio: int, mes: int) -> date:
    """Último día calendario del mes/año del concepto (regla de vencimiento de cuotas).

    Ejemplo: cuota de enero → 31 ene; febrero → 28/29 según año bisiesto.
    """
    anio_i = int(anio)
    mes_i = int(mes)
    if not 1 <= mes_i <= 12:
        raise ValueError(f"Mes inválido para fecha de vencimiento: {mes}")
    return date(anio_i, mes_i, calendar.monthrange(anio_i, mes_i)[1])


def dedupe_expensas():
    """Elimina cuotas mensuales duplicadas de expensas_ph preservando la más reciente."""
    conn = db.get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("""
                    DELETE FROM expensas_ph
                    WHERE id IN (
                        SELECT id
                        FROM (
                            SELECT id,
                                   ROW_NUMBER() OVER (
                                       PARTITION BY inmueble_id, obligation_id, periodo_anio, periodo_mes, concepto
                                       ORDER BY id DESC
                                   ) as rn
                            FROM expensas_ph
                        ) t
                        WHERE t.rn > 1
                    )
                """)
                count = cur.rowcount
                if isinstance(count, int) and count > 0:
                    print(f"[LIQUIDADOR] expensas_ph saneada: {count} filas duplicadas eliminadas", flush=True)
    except Exception as exc:
        print(f"[LIQUIDADOR][ALERTA] Error saneando expensas_ph: {exc!r}", flush=True)
    finally:
        conn.release()


# 2026-10-28: autocausación apagada en TODOS los conjuntos (decisión global).
# Las cuotas de expensas_ph solo entran por certificado/estado de cuenta,
# por el cargador de facturación mensual o por edición manual
# (POST /liquidador/actualizar). No hay flag por conjunto.
AUTOCAUSACION_HABILITADA = False


def motor_calculo_judicial(
    inmueble_id,
    tipo_tasa,
    tasa_fija,
    honorarios_pct,
    gastos_globales,
    fecha_corte,
    *,
    autocausar: bool = False,
    obligacion_id: int | None = None,
):
    """Calcula la liquidación de crédito de expensas comunes conforme al régimen legal colombiano."""
    inmueble_id = int(inmueble_id)
    obligacion_id = int(obligacion_id) if obligacion_id is not None else None
    fecha_corte = (
        date.fromisoformat(str(fecha_corte))
        if not isinstance(fecha_corte, date)
        else fecha_corte
    )

    if autocausar and AUTOCAUSACION_HABILITADA:
        # Auto-causación: si existe última cuota ordinaria, genera las cuotas faltantes hasta fecha_corte
        conn = db.get_connection()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT periodo_anio, periodo_mes, valor_capital
                        FROM expensas_ph
                        WHERE inmueble_id = %s
                          AND (%s IS NULL OR obligation_id = %s)
                          AND concepto = 'Expensa Ordinaria'
                        ORDER BY periodo_anio DESC, periodo_mes DESC
                        LIMIT 1
                    """, (inmueble_id, obligacion_id, obligacion_id))
                    ultima = cur.fetchone()
                    if ultima:
                        u_anio = ultima["periodo_anio"] if isinstance(ultima, dict) else ultima[0]
                        u_mes = ultima["periodo_mes"] if isinstance(ultima, dict) else ultima[1]
                        u_valor = ultima["valor_capital"] if isinstance(ultima, dict) else ultima[2]

                        if u_mes == 12:
                            sig_anio, sig_mes = u_anio + 1, 1
                        else:
                            sig_anio, sig_mes = u_anio, u_mes + 1
                        periodo_siguiente = date(sig_anio, sig_mes, 1)
                        corte_mes = date(fecha_corte.year, fecha_corte.month, 1)

                        while periodo_siguiente <= corte_mes:
                            cur.execute("""
                                SELECT 1
                                FROM expensas_ph
                                WHERE inmueble_id=%s
                                  AND (%s IS NULL OR obligation_id = %s)
                                  AND concepto='Expensa Ordinaria'
                                  AND periodo_anio=%s AND periodo_mes=%s
                                LIMIT 1
                            """, (inmueble_id, obligacion_id, obligacion_id, sig_anio, sig_mes))
                            if not cur.fetchone():
                                f_venc = fecha_vencimiento_fin_mes(sig_anio, sig_mes)
                                cur.execute("""
                                    INSERT INTO expensas_ph
                                        (inmueble_id, obligation_id, concepto, periodo_mes, periodo_anio,
                                         valor_capital, fecha_vencimiento, estado)
                                    VALUES (%s, %s, 'Expensa Ordinaria', %s, %s, %s, %s, 'En Mora')
                                """, (
                                    inmueble_id,
                                    obligacion_id,
                                    sig_mes,
                                    sig_anio,
                                    u_valor,
                                    f_venc.strftime("%Y-%m-%d"),
                                ))
                            if sig_mes == 12:
                                sig_anio, sig_mes = sig_anio + 1, 1
                            else:
                                sig_mes += 1
                            periodo_siguiente = date(sig_anio, sig_mes, 1)
        except Exception as exc:
            print(f"[LIQUIDADOR][ALERTA] Error en auto-causacion: {exc!r}", flush=True)
        finally:
            conn.release()


    conn = db.get_connection()
    try:
        df_deuda = pd.read_sql_query(
            """
            SELECT concepto, periodo_mes, periodo_anio, valor_capital
            FROM expensas_ph
            WHERE inmueble_id = %s
              AND (%s IS NULL OR obligation_id = %s)
            """,
            conn,
            params=(inmueble_id, obligacion_id, obligacion_id),
        )
        with conn.cursor() as cur:
            cur.execute("""
                SELECT conjunto_residencial, torre_apto, nombre, identificacion
                FROM inmuebles_ph i
                JOIN contactos c ON i.contacto_id = c.id
                WHERE i.id = %s
            """, (inmueble_id,))
            inm_info = cur.fetchone()
            if isinstance(inm_info, dict):
                inm_info = (
                    inm_info.get("conjunto_residencial"),
                    inm_info.get("torre_apto"),
                    inm_info.get("nombre"),
                    inm_info.get("identificacion"),
                )
    finally:
        conn.release()

    if df_deuda.empty:
        return [], {}, inm_info

    # Conserva el nombre de cada concepto por mes. El unstack de abajo
    # solo alimenta los totales ORD/EXTRA/GASTOS/ABONOS del cálculo.
    conceptos_por_periodo = {}
    for rec in df_deuda.itertuples(index=False):
        clave = (int(rec.periodo_anio), int(rec.periodo_mes))
        nombre = str(rec.concepto or "").strip() or "Sin nombre"
        conceptos_por_periodo.setdefault(clave, {})
        conceptos_por_periodo[clave][nombre] = (
            conceptos_por_periodo[clave].get(nombre, 0.0) + float(rec.valor_capital or 0)
        )

    df_agrupado = (
        df_deuda.groupby(["periodo_anio", "periodo_mes", "concepto"])["valor_capital"]
        .sum()
        .unstack(fill_value=0)
        .reset_index()
    )
    for col in ["Expensa Ordinaria", "Cuota Extraordinaria", "Gastos", "Abono"]:
        if col not in df_agrupado.columns:
            df_agrupado[col] = 0.0
    df_agrupado = df_agrupado.sort_values(by=["periodo_anio", "periodo_mes"])

    resultados = []
    # Saldos pendientes: sí se afectan por los abonos.
    cap_acumulado = 0.0
    int_acumulado = 0.0
    # Acumulados históricos: NO se reducen por abonos. La base de honorarios
    # corresponde a la sumatoria histórica de cuotas + intereses causados.
    # Los gastos globales/periódicos quedan fuera de esta base.
    capital_historico = 0.0
    intereses_historicos = 0.0
    primer_anio = int(df_agrupado["periodo_anio"].min())
    primer_mes = int(
        df_agrupado[df_agrupado["periodo_anio"] == primer_anio]["periodo_mes"].min()
    )
    fecha_actual_loop = date(primer_anio, primer_mes, 1)

    es_fija = "Fija" in str(tipo_tasa)
    if es_fija:
        tasa_ea = max(float(tasa_fija), 0.0) / 100.0
        tasa_mensual_fija = ((1.0 + tasa_ea) ** (1.0 / 12.0)) - 1.0

    while fecha_actual_loop <= fecha_corte:
        y, m = fecha_actual_loop.year, fecha_actual_loop.month
        _, last_day = calendar.monthrange(y, m)
        dias = (
            fecha_corte.day
            if (y == fecha_corte.year and m == fecha_corte.month)
            else last_day
        )
        desde = date(y, m, 1)
        hasta = (
            fecha_corte
            if (y == fecha_corte.year and m == fecha_corte.month)
            else date(y, m, last_day)
        )

        fila = df_agrupado[
            (df_agrupado["periodo_anio"] == y) &
            (df_agrupado["periodo_mes"] == m)
        ]
        ord_val = float(fila["Expensa Ordinaria"].values[0]) if not fila.empty else 0.0
        ext_val = float(fila["Cuota Extraordinaria"].values[0]) if not fila.empty else 0.0
        gas_val = float(fila["Gastos"].values[0]) if not fila.empty else 0.0
        abo_val = float(fila["Abono"].values[0]) if not fila.empty else 0.0

        cap_mes = ord_val + ext_val + gas_val
        capital_historico += ord_val + ext_val
        cap_acumulado += cap_mes

        if es_fija:
            tasa_ea_periodo = tasa_ea
            tasa_mensual = tasa_mensual_fija
        else:
            try:
                tasa_ea_periodo = float(tasas.obtener_tasa_bd_o_api(y, m))
            except Exception as exc:
                raise RuntimeError(
                    f"No fue posible obtener una tasa validada para {y}-{m:02d}."
                ) from exc
            tasa_mensual = ((1.0 + tasa_ea_periodo) ** (1.0 / 12.0)) - 1.0

        str_tasa_ea = f"{tasa_ea_periodo * 100:.2f}%"
        str_tasa_mes = f"{tasa_mensual * 100:.4f}%"
        str_tasa_combinada = f"EA: {str_tasa_ea} (Mes: {str_tasa_mes})"

        interes_mes = (
            cap_acumulado * tasa_mensual * (dias / 30.0)
            if cap_acumulado > 0 else 0.0
        )
        # El interés causado del período se acumula históricamente para
        # honorarios, pero el saldo de intereses sí puede disminuir por pagos.
        intereses_historicos += interes_mes
        int_acumulado += interes_mes

        if abo_val > 0:
            if abo_val <= int_acumulado:
                int_acumulado -= abo_val
            else:
                sobrante = abo_val - int_acumulado
                int_acumulado = 0.0
                cap_acumulado -= sobrante

        conceptos_mes = [
            {"nombre": nombre, "valor": valor}
            for nombre, valor in _ordenar_conceptos(conceptos_por_periodo.get((y, m), {}))
            if abs(valor) > 0
        ]

        resultados.append({
            "periodo": f"{y}-{m:02d}",
            "desde": desde.strftime("%Y-%m-%d"),
            "hasta": hasta.strftime("%Y-%m-%d"),
            "tasa_str": str_tasa_combinada,
            "tasa_ea": str_tasa_ea,
            "tasa_mes": str_tasa_mes,
            "ordinarias": ord_val,
            "extraordinarias": ext_val,
            "gastos": gas_val,
            "abonos": abo_val,
            "conceptos": conceptos_mes,
            "capital_liquidable": cap_acumulado,
            "dias": dias,
            "intereses": interes_mes,
            "int_acumulado": int_acumulado,
            "cap_int": cap_acumulado + int_acumulado,
            "tasa_personalizada": es_fija,
        })

        if m == 12:
            fecha_actual_loop = date(y + 1, 1, 1)
        else:
            fecha_actual_loop = date(y, m + 1, 1)

    # El saldo de la deuda sí refleja pagos, pero los honorarios se calculan
    # sobre la sumatoria histórica de cuotas (ordinarias + extraordinarias)
    # + intereses causados, sin reducir esa base por los abonos registrados.
    total_capital = cap_acumulado
    total_intereses = int_acumulado
    base_honorarios = capital_historico + intereses_historicos
    total_honorarios = base_honorarios * (float(honorarios_pct) / 100.0)
    gran_total = total_capital + total_intereses + total_honorarios + float(gastos_globales)
    resumen = {
        "capital": total_capital,
        "intereses": total_intereses,
        "capital_historico": capital_historico,
        "intereses_historicos": intereses_historicos,
        "base_honorarios": base_honorarios,
        "honorarios_pct": honorarios_pct,
        "honorarios": total_honorarios,
        "gastos": float(gastos_globales),
        "gran_total": gran_total,
    }
    return resultados, resumen, inm_info
