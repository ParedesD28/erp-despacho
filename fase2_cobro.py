"""Candado de cobro. Se aplica en el servidor, no solo en la pantalla.

Un proceso de defensa no entra a cartera, cartas, CRM, SMS ni WhatsApp.
Si la persona es nuestro cliente en un caso de defensa, no se le cobra
en ningún proceso, y se avisa un posible conflicto de intereses.
"""
from __future__ import annotations

from fase2_catalogo import CALIDADES_DEFENSA, es_defensa

_LISTA = "(" + ",".join(f"'{c}'" for c in sorted(CALIDADES_DEFENSA)) + ")"


def clausula_proceso_es_cobro(alias: str) -> str:
    """Verdadero cuando el proceso no es de defensa. Sin fila, se trata como cobro."""
    return (
        f"(COALESCE({alias}.asesora_deudor, FALSE) = FALSE "
        f"AND COALESCE({alias}.calidad, '') NOT IN {_LISTA})"
    )


def sql_excluir_proceso_defensa(alias_proceso: str) -> str:
    return clausula_proceso_es_cobro(alias_proceso)


def sql_contacto_es_cliente_defensa(contacto_sql: str) -> str:
    return f"""EXISTS (
        SELECT 1 FROM procesos pdef
        WHERE pdef.cliente_contacto_id = {contacto_sql}
          AND NOT {clausula_proceso_es_cobro("pdef")}
    )"""


def sql_contacto_no_es_cliente_defensa(contacto_sql: str) -> str:
    return f"NOT {sql_contacto_es_cliente_defensa(contacto_sql)}"


def decidir_envio(
    *,
    proceso_defensa: bool = False,
    contacto_es_cliente_de_defensa: bool = False,
    contacto_es_deudor_en_cobro: bool = False,
) -> dict:
    conflicto = bool(contacto_es_cliente_de_defensa and contacto_es_deudor_en_cobro)
    if proceso_defensa or contacto_es_cliente_de_defensa:
        if conflicto:
            mensaje = (
                "Posible conflicto de intereses. "
                "No se envía cobro a este cliente en ninguno de sus procesos."
            )
        else:
            mensaje = "Este número es de un cliente nuestro. No se envía cobro."
        return {"permitido": False, "conflicto": conflicto, "mensaje": mensaje}
    return {"permitido": False, "conflicto": False, "mensaje": ""} if proceso_defensa else {
        "permitido": True,
        "conflicto": False,
        "mensaje": "",
    }


def mensaje_si_proceso_defensa(calidad, asesora_deudor: bool = False) -> str | None:
    if es_defensa(calidad, asesora_deudor=asesora_deudor):
        return "Este expediente es de defensa. No se registra ni se envía cobro."
    return None
