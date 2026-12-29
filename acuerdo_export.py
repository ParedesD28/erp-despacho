"""Exporta un acuerdo de pago a Word y PDF para firma del deudor.

La plantilla Word vive en templates/docs/acuerdo_pago.docx y se puede
reemplazar. Los marcadores exactos están en templates/docs/acuerdo_pago_marcadores.txt.
El PDF se arma con ReportLab usando los mismos datos, sin depender de LibreOffice.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from docxtpl import DocxTemplate
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import fechas_display

ROOT = Path(__file__).resolve().parent
PLANTILLA_DOCX = ROOT / "templates" / "docs" / "acuerdo_pago.docx"

MARCADORES = (
    "deudor",
    "cedula",
    "conjunto",
    "unidad",
    "acreedor",
    "concepto",
    "tipo_obligacion",
    "numero_obligacion",
    "radicado",
    "radicado_interno",
    "radicado_rama",
    "valor_acuerdo",
    "numero_cuotas",
    "dia_pago",
    "fecha_acuerdo",
    "cuotas",  # lista: cuota.numero, cuota.fecha, cuota.valor
    "firma_deudor",
    "firma_acreedor",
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


def contexto_acuerdo(cuenta: dict) -> dict:
    acuerdo = cuenta.get("acuerdo") or {}
    if not acuerdo:
        raise ValueError("Esta cuenta no tiene un acuerdo de pago para exportar.")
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
    radicado_rama = str(cuenta.get("radicado_rama") or "").strip()
    radicado_interno = str(cuenta.get("radicado_interno") or "").strip()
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
        "radicado": radicado_rama or radicado_interno,
        "radicado_interno": radicado_interno,
        "radicado_rama": radicado_rama,
        "valor_acuerdo": _dinero(acuerdo.get("valor_acordado")),
        "numero_cuotas": acuerdo.get("numero_cuotas") or len(cuotas),
        "dia_pago": dia_pago,
        "fecha_acuerdo": _fecha(fecha_acuerdo),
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


def render_pdf(contexto: dict) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title="Acuerdo de pago",
    )
    styles = getSampleStyleSheet()
    titulo = ParagraphStyle("TituloAcuerdo", parent=styles["Heading1"], fontSize=16, spaceAfter=12)
    cuerpo = ParagraphStyle("CuerpoAcuerdo", parent=styles["Normal"], fontSize=11, leading=15, spaceAfter=8)
    story = [
        Paragraph("Acuerdo de pago", titulo),
        Paragraph(
            "Documento para revisión y firma. El texto definitivo del formato "
            "puede reemplazarse en la plantilla Word; este PDF usa los mismos datos.",
            cuerpo,
        ),
        Paragraph(f"<b>Fecha del acuerdo:</b> {contexto.get('fecha_acuerdo') or '—'}", cuerpo),
        Paragraph(f"<b>Deudor:</b> {contexto.get('deudor') or '—'}", cuerpo),
        Paragraph(f"<b>Cédula:</b> {contexto.get('cedula') or '—'}", cuerpo),
        Paragraph(f"<b>Acreedor:</b> {contexto.get('acreedor') or '—'}", cuerpo),
        Paragraph(f"<b>Concepto:</b> {contexto.get('concepto') or '—'}", cuerpo),
        Paragraph(f"<b>Radicado:</b> {contexto.get('radicado') or '—'}", cuerpo),
    ]
    if contexto.get("conjunto"):
        story.append(Paragraph(f"<b>Conjunto:</b> {contexto.get('conjunto')}", cuerpo))
    if contexto.get("unidad"):
        story.append(Paragraph(f"<b>Unidad:</b> {contexto.get('unidad')}", cuerpo))
    story.extend(
        [
        Paragraph(f"<b>Valor del acuerdo:</b> {contexto.get('valor_acuerdo') or '—'}", cuerpo),
        Paragraph(f"<b>Número de cuotas:</b> {contexto.get('numero_cuotas') or '—'}", cuerpo),
        Paragraph(f"<b>Día de pago:</b> {contexto.get('dia_pago') or '—'}", cuerpo),
        Spacer(1, 8),
        Paragraph("<b>Cuotas</b>", cuerpo),
        ]
    )
    data = [["Cuota", "Fecha", "Valor"]]
    for cuota in contexto.get("cuotas") or []:
        data.append([str(cuota.get("numero") or ""), cuota.get("fecha") or "", cuota.get("valor") or ""])
    tabla = Table(data, colWidths=[3 * cm, 5 * cm, 5 * cm])
    tabla.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ALIGN", (2, 1), (2, -1), "RIGHT"),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8fafc")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.extend(
        [
            tabla,
            Spacer(1, 28),
            Paragraph("El deudor se compromete a pagar las cuotas en las fechas indicadas.", cuerpo),
            Spacer(1, 36),
            Paragraph("________________________________", cuerpo),
            Paragraph(f"Firma del deudor: {contexto.get('firma_deudor') or ''}", cuerpo),
            Paragraph(f"C.C. {contexto.get('cedula') or ''}", cuerpo),
            Spacer(1, 28),
            Paragraph("________________________________", cuerpo),
            Paragraph(f"Firma del acreedor: {contexto.get('firma_acreedor') or ''}", cuerpo),
        ]
    )
    doc.build(story)
    buf.seek(0)
    return buf


def nombre_archivo(contexto: dict, extension: str) -> str:
    rid = str(contexto.get("radicado_interno") or "acuerdo").replace("/", "-")
    aid = contexto.get("acuerdo_id") or "x"
    return f"acuerdo_pago_{rid}_{aid}.{extension.lstrip('.')}"
