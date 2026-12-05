"""Liquidación de un título valor. No usa ni modifica la de cuotas de administración.

Interés solo sobre el capital que sigue debiendo. El abono paga primero
intereses y después capital. La tasa pactada no puede pasar la usura del mes.
"""
from __future__ import annotations

import calendar
from datetime import date
from typing import Iterable, Optional


def _fecha(valor) -> date:
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10])


def tasa_topada(pactada_ea: float, usuras_ea: Iterable[float] = ()) -> float:
    """La menor entre la pactada y las usuras informadas. Sin usura, queda la pactada."""
    pactada = max(float(pactada_ea), 0.0)
    topes = [float(u) for u in usuras_ea if u is not None]
    if not topes:
        return pactada
    return min(pactada, min(topes))


def _mensual(ea: float) -> float:
    return (1.0 + ea) ** (1.0 / 12.0) - 1.0


def liquidar_titulo(
    capital: float,
    fecha_exigibilidad,
    tasa_ea_pactada: float,
    fecha_corte,
    abonos: Optional[list] = None,
    usura_por_mes: Optional[dict] = None,
) -> dict:
    """usura_por_mes: {(año, mes): tasa EA} o {(año, mes): [tasas]} para tomar la menor."""
    saldo = round(float(capital), 2)
    inicio = _fecha(fecha_exigibilidad)
    corte = _fecha(fecha_corte)
    if corte < inicio:
        raise ValueError("La fecha de corte no puede ser anterior a la exigibilidad.")
    pagos = sorted(
        (
            {"fecha": _fecha(a.get("fecha") if isinstance(a, dict) else a[0]),
             "valor": float(a.get("valor") if isinstance(a, dict) else a[1])}
            for a in (abonos or [])
        ),
        key=lambda x: x["fecha"],
    )
    interes_pendiente = 0.0
    interes_causado = 0.0
    cursor = inicio
    filas = []
    while cursor <= corte:
        anio, mes = cursor.year, cursor.month
        ultimo = calendar.monthrange(anio, mes)[1]
        hasta = min(corte, date(anio, mes, ultimo))
        dias = (hasta - cursor).days + 1
        usura = (usura_por_mes or {}).get((anio, mes))
        if usura is None:
            usuras = ()
        elif isinstance(usura, (list, tuple)):
            usuras = usura
        else:
            usuras = (usura,)
        ea = tasa_topada(tasa_ea_pactada, usuras)
        interes = round(saldo * _mensual(ea) * (dias / 30.0), 2) if saldo > 0 else 0.0
        interes_pendiente = round(interes_pendiente + interes, 2)
        interes_causado = round(interes_causado + interes, 2)
        del_mes = [p for p in pagos if cursor <= p["fecha"] <= hasta]
        aplicados = []
        for pago in del_mes:
            resta = round(pago["valor"], 2)
            a_interes = min(resta, interes_pendiente)
            interes_pendiente = round(interes_pendiente - a_interes, 2)
            resta = round(resta - a_interes, 2)
            a_capital = min(resta, saldo)
            saldo = round(saldo - a_capital, 2)
            aplicados.append({
                "fecha": pago["fecha"].isoformat(),
                "valor": pago["valor"],
                "a_intereses": a_interes,
                "a_capital": a_capital,
            })
        filas.append({
            "periodo": f"{anio}-{mes:02d}",
            "desde": cursor.isoformat(),
            "hasta": hasta.isoformat(),
            "dias": dias,
            "tasa_ea": ea,
            "interes_causado": interes,
            "capital": saldo,
            "interes_pendiente": interes_pendiente,
            "abonos": aplicados,
        })
        if mes == 12:
            cursor = date(anio + 1, 1, 1)
        else:
            cursor = date(anio, mes + 1, 1)
    return {
        "capital": saldo,
        "intereses": interes_pendiente,
        "intereses_causados": interes_causado,
        "total": round(saldo + interes_pendiente, 2),
        "filas": filas,
    }
