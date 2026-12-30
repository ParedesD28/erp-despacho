"""Exporta un posible acuerdo a Word y PDF con la plantilla aprobada.

La plantilla Word vive en templates/docs/acuerdo_pago.docx y se puede
reemplazar. Los marcadores exactos están en templates/docs/acuerdo_pago_marcadores.txt.
El PDF se obtiene convirtiendo ese mismo Word con LibreOffice.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from docxtpl import DocxTemplate

import fechas_display

ROOT = Path(__file__).resolve().parent
_PDF_LOCK = threading.Lock()
PLANTILLA_DOCX = ROOT / "templates" / "docs" / "acuerdo_pago.docx"
LINEA_VACIA = "________"
_INSTALL_LOCK = threading.Lock()
CIUDAD_DEFAULT = "Pereira"
APODERADO_CEDULA_DEFAULT = "1.004.681.583"

MARCADORES = (
    "deudor",
    "cedula",
    "conjunto",
    "unidad",
    "radicado",
    "valor_acuerdo",
    "numero_cuotas",
    "dia_pago",
    "fecha_acuerdo",
    "ciudad",
    "conjunto_nit",
    "deudor_telefono",
    "deudor_correo",
    "apoderado_cedula",
    "valor_acuerdo_letras",
    "honorarios",
    "cuenta_pago",
    "cuotas",
)

_UNIDADES = (
    "CERO", "UN", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE",
    "DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE", "QUINCE", "DIECISÉIS", "DIECISIETE",
    "DIECIOCHO", "DIECINUEVE", "VEINTE", "VEINTIUNO", "VEINTIDÓS", "VEINTITRÉS",
    "VEINTICUATRO", "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO", "VEINTINUEVE",
)
_DECENAS = ("", "", "VEINTE", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA")
_CENTENAS = (
    "", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS",
    "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS",
)


def _fecha(valor: Any) -> str:
    return fechas_display.formatear_fecha(valor) or ""


def _dinero(valor: Any) -> str:
    try:
        numero = float(valor or 0)
    except (TypeError, ValueError):
        numero = 0.0
    entero = f"{numero:,.0f}".replace(",", ".")
    return f"$ {entero}"


def _linea(valor: Any) -> str:
    texto = str(valor or "").strip()
    return texto or LINEA_VACIA


def _centenas(n: int) -> str:
    if n == 0:
        return ""
    if n == 100:
        return "CIEN"
    if n < 30:
        return _UNIDADES[n]
    if n < 100:
        decena, unidad = divmod(n, 10)
        if unidad == 0:
            return _DECENAS[decena]
        return f"{_DECENAS[decena]} Y {_UNIDADES[unidad]}"
    centena, resto = divmod(n, 100)
    cabeza = _CENTENAS[centena]
    cola = _centenas(resto)
    return f"{cabeza} {cola}".strip()


def _miles(n: int) -> str:
    if n < 1000:
        return _centenas(n)
    miles, resto = divmod(n, 1000)
    if miles == 1:
        cabeza = "MIL"
    else:
        cabeza = f"{_centenas(miles)} MIL"
    cola = _centenas(resto)
    return f"{cabeza} {cola}".strip()


def numero_a_letras(valor: Any) -> str:
    """Convierte un monto entero a letras y agrega PESOS M/CTE."""
    try:
        numero = int(round(float(valor or 0)))
    except (TypeError, ValueError):
        numero = 0
    if numero < 0:
        numero = abs(numero)
    if numero == 0:
        palabras = "CERO"
    else:
        millones, resto = divmod(numero, 1_000_000)
        partes = []
        if millones:
            if millones == 1:
                partes.append("UN MILLÓN")
            else:
                partes.append(f"{_miles(millones)} MILLONES")
        if resto or not partes:
            partes.append(_miles(resto) if resto else "")
        palabras = " ".join(p for p in partes if p)
        if palabras.startswith("UN MIL "):
            palabras = "MIL " + palabras[7:]
        elif palabras == "UN MIL":
            palabras = "MIL"
    return f"{palabras} PESOS M/CTE"


def apoderado_cedula() -> str:
    return str(os.getenv("APODERADO_CEDULA") or APODERADO_CEDULA_DEFAULT).strip() or APODERADO_CEDULA_DEFAULT


def ciudad_acuerdo() -> str:
    return str(os.getenv("ACUERDO_CIUDAD") or CIUDAD_DEFAULT).strip() or CIUDAD_DEFAULT


def radicado_judicial(valor: Any) -> str:
    digitos = re.sub(r"\D", "", str(valor or ""))
    if len(digitos) == 23:
        return digitos
    return LINEA_VACIA


def _canal_principal(cuenta: dict, tipo: str) -> str:
    deudor_id = cuenta.get("deudor_contacto_id")
    propietarios = cuenta.get("propietarios") or []
    elegidos = []
    for prop in propietarios:
        if deudor_id and prop.get("id") and int(prop["id"]) != int(deudor_id):
            continue
        elegidos.append(prop)
    if not elegidos and propietarios:
        elegidos = [propietarios[0]]
    for prop in elegidos:
        for canal in prop.get("canales") or []:
            if str(canal.get("tipo") or "").upper() == tipo and canal.get("es_principal"):
                valor = str(canal.get("valor") or "").strip()
                if valor:
                    return valor
        for canal in prop.get("canales") or []:
            if str(canal.get("tipo") or "").upper() == tipo:
                valor = str(canal.get("valor") or "").strip()
                if valor:
                    return valor
        campo = "telefono" if tipo == "TELEFONO" else "email"
        valor = str(prop.get(campo) or "").strip()
        if valor:
            return valor
    return ""


def contexto_acuerdo(cuenta: dict) -> dict:
    acuerdo = cuenta.get("acuerdo") or {}
    if not acuerdo:
        raise ValueError("Esta cuenta no tiene un posible acuerdo para exportar.")
    cuotas = []
    dias = []
    for cuota in cuenta.get("cuotas") or []:
        if cuota.get("anulado"):
            continue
        fecha = cuota.get("fecha_vencimiento")
        if isinstance(fecha, datetime):
            fecha = fecha.date()
        if isinstance(fecha, date):
            dias.append(fecha.day)
        cuotas.append(
            {
                "numero": cuota.get("numero_cuota"),
                "fecha": _fecha(cuota.get("fecha_vencimiento")),
                "valor": _dinero(cuota.get("valor_cuota")),
            }
        )
    dia_pago = dias[0] if dias else ""
    fecha_acuerdo = acuerdo.get("created_at") or acuerdo.get("fecha_compromiso") or date.today()
    if isinstance(fecha_acuerdo, datetime):
        fecha_acuerdo = fecha_acuerdo.date()
    honorarios = acuerdo.get("honorarios")
    honorarios_txt = LINEA_VACIA
    if honorarios not in (None, ""):
        try:
            honorarios_txt = _dinero(honorarios)
        except Exception:
            honorarios_txt = _linea(honorarios)
    return {
        "deudor": cuenta.get("deudor_nombre") or acuerdo.get("nombre_deudor") or "",
        "cedula": str(cuenta.get("deudor_identificacion") or acuerdo.get("identificacion_deudor") or "").split("|")[0].strip(),
        "conjunto": cuenta.get("conjunto_nombre") or "",
        "unidad": cuenta.get("torre_apto") or "",
        "acreedor": cuenta.get("acreedor_nombre") or "",
        "tipo_obligacion": cuenta.get("tipo_obligacion_nombre") or "",
        "numero_obligacion": cuenta.get("numero_obligacion") or "",
        "concepto": " · ".join(
            x for x in (
                str(cuenta.get("tipo_obligacion_nombre") or "").strip(),
                str(cuenta.get("numero_obligacion") or "").strip(),
            ) if x
        ),
        "radicado": radicado_judicial(cuenta.get("radicado_rama")),
        "radicado_interno": str(cuenta.get("radicado_interno") or "").strip(),
        "radicado_rama": str(cuenta.get("radicado_rama") or "").strip(),
        "valor_acuerdo": _dinero(acuerdo.get("valor_acordado")),
        "valor_acuerdo_letras": numero_a_letras(acuerdo.get("valor_acordado")),
        "numero_cuotas": acuerdo.get("numero_cuotas") or len(cuotas),
        "dia_pago": dia_pago,
        "fecha_acuerdo": _fecha(fecha_acuerdo),
        "ciudad": ciudad_acuerdo(),
        "conjunto_nit": _linea(cuenta.get("conjunto_nit")),
        "deudor_telefono": _linea(_canal_principal(cuenta, "TELEFONO") or acuerdo.get("telefono")),
        "deudor_correo": _linea(_canal_principal(cuenta, "EMAIL")),
        "apoderado_cedula": apoderado_cedula(),
        "honorarios": honorarios_txt,
        "cuenta_pago": _linea(acuerdo.get("cuenta_pago")),
        "cuotas": cuotas,
        "firma_deudor": cuenta.get("deudor_nombre") or "",
        "firma_acreedor": "El acreedor / apoderado",
        "acuerdo_id": acuerdo.get("id"),
    }


def render_docx(contexto: dict, plantilla: Optional[Path] = None) -> io.BytesIO:
    path = plantilla or PLANTILLA_DOCX
    if not path.is_file():
        raise FileNotFoundError(f"No está la plantilla del acuerdo: {path}")
    tpl = DocxTemplate(str(path))
    tpl.render(contexto)
    buf = io.BytesIO()
    tpl.save(buf)
    buf.seek(0)
    return buf


def _candidatos_soffice() -> list[Path]:
    candidatos: list[Path] = []
    env = str(os.getenv("SOFFICE_BIN") or "").strip()
    if env:
        candidatos.append(Path(env))
    candidatos.extend(
        [
            ROOT / ".libreoffice" / "opt" / "libreoffice25.8" / "program" / "soffice",
            Path("/tmp/libreoffice-portable/opt/libreoffice25.8/program/soffice"),
        ]
    )
    return candidatos


def _soffice() -> str:
    for candidato in _candidatos_soffice():
        if candidato.is_file() and os.access(candidato, os.X_OK):
            return str(candidato)
    for nombre in ("soffice", "libreoffice"):
        ruta = shutil.which(nombre)
        if ruta:
            return ruta
    asegurar_libreoffice_portable()
    for candidato in _candidatos_soffice():
        if candidato.is_file() and os.access(candidato, os.X_OK):
            return str(candidato)
    raise RuntimeError(
        "No está LibreOffice para convertir el acuerdo a PDF. "
        "Instale LibreOffice en el servidor."
    )


def asegurar_libreoffice_portable() -> None:
    """Descarga LibreOffice portable si el servidor no lo trae instalado."""
    with _INSTALL_LOCK:
        if any(p.is_file() and os.access(p, os.X_OK) for p in _candidatos_soffice()):
            return
        if shutil.which("soffice") or shutil.which("libreoffice"):
            return
        script = ROOT / "scripts" / "instalar_libreoffice_portable.sh"
        if not script.is_file():
            return
        # En Render el disco del proyecto puede ser de solo lectura al ejecutar.
        # /tmp sí se puede escribir. El script usa un candado para no instalar dos veces.
        destinos = [Path("/tmp/libreoffice-portable"), ROOT / ".libreoffice"]
        ultimo = ""
        for destino in destinos:
            env = os.environ.copy()
            env["LIBREOFFICE_PORTABLE_DIR"] = str(destino)
            proc = subprocess.run(
                ["bash", str(script)],
                capture_output=True,
                text=True,
                timeout=300,
                env=env,
            )
            salida = (proc.stdout or "").strip()
            if salida:
                print(salida, flush=True)
            if proc.returncode == 0:
                return
            ultimo = (proc.stderr or proc.stdout or "").strip()
        if ultimo:
            print(f"[ACUERDO] No se pudo instalar LibreOffice portable: {ultimo}", flush=True)


def render_pdf(contexto: dict) -> io.BytesIO:
    # Una conversión a la vez: LibreOffice y la app comparten los 512 MB del plan gratuito.
    with _PDF_LOCK:
        return _render_pdf_bloqueado(contexto)


def _render_pdf_bloqueado(contexto: dict) -> io.BytesIO:
    docx_buf = render_docx(contexto)
    soffice = _soffice()
    with tempfile.TemporaryDirectory(prefix="acuerdo-pdf-") as tmp:
        origen = Path(tmp) / "acuerdo.docx"
        origen.write_bytes(docx_buf.getvalue())
        perfil = Path(tmp) / "perfil"
        perfil.mkdir()
        cmd = [
            soffice,
            "--headless",
            "--nologo",
            "--nofirststartwizard",
            "--norestore",
            f"-env:UserInstallation=file://{perfil}",
            "--convert-to",
            "pdf",
            "--outdir",
            tmp,
            str(origen),
        ]
        env = os.environ.copy()
        env["SAL_USE_VCLPLUGIN"] = "svp"
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
        pdf_path = Path(tmp) / "acuerdo.pdf"
        if proc.returncode != 0 or not pdf_path.is_file():
            detalle = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"No fue posible convertir el acuerdo a PDF. {detalle}".strip())
        buf = io.BytesIO(pdf_path.read_bytes())
        buf.seek(0)
        return buf


def nombre_archivo(contexto: dict, extension: str) -> str:
    rid = str(contexto.get("radicado_interno") or "acuerdo").replace("/", "-")
    aid = contexto.get("acuerdo_id") or "x"
    return f"acuerdo_de_pago_{rid}_{aid}.{extension.lstrip('.')}"
