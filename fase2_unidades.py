"""Estado de un apartamento. Inactivar no toca el proceso."""
from __future__ import annotations


def validar_motivo(motivo: str, *, activar: bool = False) -> str | None:
    if activar:
        return None
    if len(str(motivo or "").strip()) < 5:
        return "Escriba el motivo, aunque sea una frase corta."
    return None


def resultado_inactivacion(*, tiene_proceso_activo: bool) -> dict:
    aviso = ""
    if tiene_proceso_activo:
        aviso = "Este apartamento tiene un proceso activo. El proceso no se apaga."
    return {"cambia_proceso": False, "aviso": aviso}
