"""Dueño del reloj en el listado, cuando el término actual no se puede saber.

No cambia el conteo de días hábiles ni el catálogo de plazos. Si un proceso
jurídico no tiene actuación, o la actuación no dice quién tiene el término,
queda a cargo del Abogado y se marca para que se vea la duda.

Prejurídico no lleva reloj judicial.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

import plazos_procesales as pp

ALERTA_TERMINO_INCIERTO = "Término no determinado: queda a cargo del Abogado"


def responsable_conocido(valor) -> bool:
    return str(valor or "").strip() in pp.RESPONSABLES


def campos_reloj_vacio() -> dict[str, Any]:
    return {
        "reloj_responsable": "",
        "reloj_duenio": "",
        "reloj_fecha": "",
        "reloj_dias": "",
        "reloj_semaforo": "",
        "reloj_vence": "",
        "reloj_incierto": False,
        "reloj_alerta": "",
    }


def campos_reloj_abogado_incierto() -> dict[str, Any]:
    return {
        "reloj_responsable": pp.RESPONSABLE_PARTE,
        "reloj_duenio": pp.etiqueta_reloj(pp.RESPONSABLE_PARTE),
        "reloj_fecha": "",
        "reloj_dias": "",
        "reloj_semaforo": "alerta",
        "reloj_vence": "",
        "reloj_incierto": True,
        "reloj_alerta": ALERTA_TERMINO_INCIERTO,
    }


def reloj_sin_termino() -> dict[str, Any]:
    """Reloj de la ficha cuando no hay tramo abierto que se pueda leer."""
    return {
        "duenio": pp.etiqueta_reloj(pp.RESPONSABLE_PARTE),
        "responsable": pp.RESPONSABLE_PARTE,
        "dias": None,
        "semaforo": None,
        "desde": None,
        "totales": {},
        "nos_toca": True,
        "incierto": True,
        "alerta": ALERTA_TERMINO_INCIERTO,
    }


def _como_fecha(valor) -> Optional[date]:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return None


def _responsable_vacio(valor) -> bool:
    return not str(valor or "").strip()


def inferir_plazo_si_falta_responsable(actuacion: Optional[dict]):
    """Mismo mapeo que la ficha, cuando el lote dejó `responsable` en blanco.

    No escribe. Si el texto no alcanza para un plazo, devuelve None y el
    listado conserva el aviso rojo.
    """
    if not actuacion or not _responsable_vacio(actuacion.get("responsable")):
        return None
    tiene_termino = bool(
        actuacion.get("inicio_termino")
        or actuacion.get("fin_termino")
        or actuacion.get("fin_termino_esperado")
    )
    return pp.mapear_actuacion_a_plazo(
        actuacion.get("tipo_actuacion") or actuacion.get("tipo"),
        actuacion.get("descripcion"),
        etapa=actuacion.get("etapa_asociada") or actuacion.get("etapa"),
        tiene_termino=tiene_termino,
    )


def resolver_reloj_listado(
    *,
    tipo_cartera: object,
    actuacion: Optional[dict],
    hoy: date,
    dias_habiles,
    semaforo,
) -> dict[str, Any]:
    """Arma las columnas del listado.

    ``dias_habiles`` y ``semaforo`` son las funciones que ya usa el ERP.
    Si fallan, el dueño conocido se conserva y los días quedan en blanco.

    Un responsable vacío no es, por sí solo, término incierto: si el tipo,
    la descripción o la etapa permiten el mismo cálculo de la ficha, se usa
    ese dueño. El aviso rojo queda solo cuando no hay actuación o no se
    puede clasificar.
    """
    if str(tipo_cartera or "JURIDICO").strip().upper() != "JURIDICO":
        return campos_reloj_vacio()
    if not actuacion:
        return campos_reloj_abogado_incierto()
    if not responsable_conocido(actuacion.get("responsable")):
        if not _responsable_vacio(actuacion.get("responsable")):
            return campos_reloj_abogado_incierto()
        plazo = inferir_plazo_si_falta_responsable(actuacion)
        if plazo is None or not responsable_conocido(plazo.responsable):
            return campos_reloj_abogado_incierto()
        actuacion = {**actuacion, "responsable": plazo.responsable}

    responsable = str(actuacion.get("responsable")).strip()
    fecha = _como_fecha(actuacion.get("fecha_actuacion"))
    campos = campos_reloj_vacio()
    campos["reloj_responsable"] = responsable
    campos["reloj_duenio"] = pp.etiqueta_reloj(responsable)
    campos["reloj_fecha"] = fecha.isoformat() if fecha else ""
    try:
        if fecha:
            dias = dias_habiles(fecha, hoy)
            campos["reloj_dias"] = dias
            campos["reloj_semaforo"] = semaforo(responsable, dias)
    except Exception:
        campos["reloj_dias"] = ""
        campos["reloj_semaforo"] = ""
    fin = _como_fecha(actuacion.get("fin_termino_esperado")) or _como_fecha(
        actuacion.get("fin_termino")
    )
    if responsable == pp.RESPONSABLE_PARTE and fin:
        campos["reloj_vence"] = fin.isoformat()
    return campos
