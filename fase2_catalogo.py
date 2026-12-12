"""Catálogo inicial de tipos, etapas y plazos de la fase 2.

La base puede editar días y unidades. Estos valores son el punto de partida
confirmado, y la opción conservadora donde el abogado aún no cerró el punto.
"""
from __future__ import annotations

from typing import Optional

# Lados legales del plazo (a quién le corre el término).
LADO_DEMANDANTE = "DEMANDANTE"
LADO_DEMANDADO = "DEMANDADO"
LADO_JUZGADO = "JUZGADO"
LADO_AMBOS = "AMBOS"

UNIDAD_HABILES = "dias_habiles"
UNIDAD_CALENDARIO = "dias_calendario"
UNIDAD_HORAS = "horas"
UNIDAD_ANIOS = "anios"

CALIDAD_DEMANDANTE = "DEMANDANTE_EJECUTANTE"
CALIDAD_DEMANDADO = "DEMANDADO_EJECUTADO"
CALIDAD_ACCIONANTE = "ACCIONANTE"
CALIDAD_ACCIONADO = "ACCIONADO"
CALIDAD_VINCULADO = "VINCULADO"
CALIDAD_DEUDOR = "DEUDOR"
CALIDAD_ACREEDOR = "ACREEDOR"
CALIDAD_TERCERO = "TERCERO"

LADO_DE_CALIDAD = {
    CALIDAD_DEMANDANTE: LADO_DEMANDANTE,
    CALIDAD_ACCIONANTE: LADO_DEMANDANTE,
    CALIDAD_ACREEDOR: LADO_DEMANDANTE,
    CALIDAD_DEMANDADO: LADO_DEMANDADO,
    CALIDAD_ACCIONADO: LADO_DEMANDADO,
    CALIDAD_VINCULADO: LADO_DEMANDADO,
    CALIDAD_DEUDOR: LADO_DEMANDADO,
    CALIDAD_TERCERO: LADO_DEMANDADO,
}

CALIDADES_COBRO = frozenset({CALIDAD_DEMANDANTE, CALIDAD_ACCIONANTE, CALIDAD_ACREEDOR})
CALIDADES_DEFENSA = frozenset({
    CALIDAD_DEMANDADO,
    CALIDAD_ACCIONADO,
    CALIDAD_VINCULADO,
    CALIDAD_DEUDOR,
    CALIDAD_TERCERO,
})

ETIQUETA_CALIDAD = {
    CALIDAD_DEMANDANTE: "Apoderado del demandante o ejecutante",
    CALIDAD_DEMANDADO: "Apoderado del demandado o ejecutado",
    CALIDAD_ACCIONANTE: "Accionante",
    CALIDAD_ACCIONADO: "Accionado",
    CALIDAD_VINCULADO: "Vinculado",
    CALIDAD_DEUDOR: "Deudor",
    CALIDAD_ACREEDOR: "Acreedor",
    CALIDAD_TERCERO: "Tercero o llamado en garantía",
}

TIPOS = (
    {"codigo": "EJECUTIVO_PH", "nombre": "Ejecutivo de propiedad horizontal", "plazos_automaticos": True, "aplica_317": True, "activo": True},
    {"codigo": "EJECUTIVO_SINGULAR", "nombre": "Ejecutivo singular", "plazos_automaticos": True, "aplica_317": True, "activo": True},
    {"codigo": "EJECUTIVO_ALIMENTOS", "nombre": "Ejecutivo de alimentos", "plazos_automaticos": True, "aplica_317": True, "activo": True},
    {"codigo": "MONITORIO", "nombre": "Monitorio", "plazos_automaticos": True, "aplica_317": True, "activo": True},
    {"codigo": "RESTITUCION", "nombre": "Restitución de inmueble arrendado", "plazos_automaticos": True, "aplica_317": True, "activo": True},
    {"codigo": "INSOLVENCIA_PNNC", "nombre": "Insolvencia de persona natural no comerciante", "plazos_automaticos": False, "aplica_317": True, "activo": True},
    {"codigo": "TUTELA", "nombre": "Acción de tutela", "plazos_automaticos": True, "aplica_317": False, "activo": True},
    {"codigo": "VERBAL", "nombre": "Verbal civil o comercial", "plazos_automaticos": True, "aplica_317": True, "activo": True},
)

# El procedimiento viejo (EJECUTIVO / VERBAL) sale del tipo. Lo que no crea
# obligación de cartera queda en VERBAL: el preflight exige obligación a todo
# lo que no es verbal. Monitorio y los ejecutivos sí crean obligación.
_NATURALEZA_EJECUTIVO = frozenset({
    "EJECUTIVO_PH",
    "EJECUTIVO_SINGULAR",
    "EJECUTIVO_ALIMENTOS",
    "MONITORIO",
})

NOMBRE_CORTO = {
    "EJECUTIVO_PH": "Ejecutivo PH",
    "EJECUTIVO_SINGULAR": "Ejecutivo singular",
    "EJECUTIVO_ALIMENTOS": "Ejecutivo de alimentos",
    "MONITORIO": "Monitorio",
    "RESTITUCION": "Restitución",
    "INSOLVENCIA_PNNC": "Insolvencia",
    "TUTELA": "Tutela",
    "VERBAL": "Verbal",
}

_CALIDADES_PARTE = (CALIDAD_DEMANDANTE, CALIDAD_DEMANDADO, CALIDAD_TERCERO)
_CALIDADES_TUTELA = (CALIDAD_ACCIONANTE, CALIDAD_ACCIONADO, CALIDAD_VINCULADO, CALIDAD_TERCERO)
_CALIDADES_INSOLVENCIA = (CALIDAD_DEUDOR, CALIDAD_ACREEDOR, CALIDAD_TERCERO)

# Unidad en días calendario para los plazos de tutela aún no confirmados:
# el aviso sale antes y no se vence en silencio. Se puede cambiar en la tabla.
_PLAZOS_EJECUTIVO = (
    ("SUBSANAR", "Subsanar inadmisión", 5, UNIDAD_HABILES, LADO_DEMANDANTE, "CGP art. 90", False),
    ("ART_90", "Notificación del mandamiento al demandante", 30, UNIDAD_HABILES, LADO_DEMANDANTE, "CGP art. 90", True),
    ("CAUTELARES", "Medidas cautelares", 15, UNIDAD_HABILES, LADO_DEMANDANTE, "Plazo de la firma", False),
    ("NOTIFICAR", "Notificar el mandamiento al deudor", 30, UNIDAD_HABILES, LADO_DEMANDANTE, "Plazo de la firma", False),
    ("EXCEPCIONES", "Excepciones de mérito", 10, UNIDAD_HABILES, LADO_DEMANDADO, "CGP art. 442", False),
    ("LIQUIDACION", "Liquidación del crédito", 10, UNIDAD_HABILES, LADO_DEMANDANTE, "CGP art. 446", False),
    ("ART_121", "Duración del juzgado", 1, UNIDAD_ANIOS, LADO_JUZGADO, "CGP art. 121", True),
)

PLAZOS = []
for _tipo in ("EJECUTIVO_PH", "EJECUTIVO_SINGULAR", "EJECUTIVO_ALIMENTOS"):
    for fila in _PLAZOS_EJECUTIVO:
        PLAZOS.append({"tipo": _tipo, "codigo": fila[0], "nombre": fila[1], "dias": fila[2], "unidad": fila[3], "lado": fila[4], "base": fila[5], "es_alerta": fila[6]})

PLAZOS.extend([
    {"tipo": "MONITORIO", "codigo": "REQUERIMIENTO", "nombre": "Pagar o explicar", "dias": 10, "unidad": UNIDAD_HABILES, "lado": LADO_DEMANDADO, "base": "CGP art. 421", "es_alerta": False},
    {"tipo": "MONITORIO", "codigo": "PRUEBAS", "nombre": "Pedir pruebas tras la oposición", "dias": 5, "unidad": UNIDAD_HABILES, "lado": LADO_DEMANDANTE, "base": "CGP art. 421", "es_alerta": False},
    {"tipo": "RESTITUCION", "codigo": "TRASLADO", "nombre": "Traslado para oponerse", "dias": 20, "unidad": UNIDAD_HABILES, "lado": LADO_DEMANDADO, "base": "CGP art. 369", "es_alerta": False},
    {"tipo": "RESTITUCION", "codigo": "TRASLADO_SUMARIO", "nombre": "Traslado si es verbal sumario", "dias": 10, "unidad": UNIDAD_HABILES, "lado": LADO_DEMANDADO, "base": "CGP art. 391", "es_alerta": False},
    {"tipo": "RESTITUCION", "codigo": "CANONES", "nombre": "Consignar cánones del mes", "dias": 1, "unidad": UNIDAD_CALENDARIO, "lado": LADO_DEMANDADO, "base": "CGP art. 384", "es_alerta": True},
    {"tipo": "VERBAL", "codigo": "SUBSANAR", "nombre": "Subsanar inadmisión", "dias": 5, "unidad": UNIDAD_HABILES, "lado": LADO_DEMANDANTE, "base": "CGP art. 90", "es_alerta": False},
    {"tipo": "VERBAL", "codigo": "CONTESTACION", "nombre": "Contestación", "dias": 20, "unidad": UNIDAD_HABILES, "lado": LADO_DEMANDADO, "base": "CGP art. 369", "es_alerta": False},
    {"tipo": "VERBAL", "codigo": "CONTESTACION_SUMARIO", "nombre": "Contestación en verbal sumario", "dias": 10, "unidad": UNIDAD_HABILES, "lado": LADO_DEMANDADO, "base": "CGP art. 391", "es_alerta": False},
    {"tipo": "VERBAL", "codigo": "RECURSO", "nombre": "Reposición o apelación", "dias": 3, "unidad": UNIDAD_HABILES, "lado": LADO_AMBOS, "base": "CGP arts. 318 y 322", "es_alerta": False},
    {"tipo": "VERBAL", "codigo": "ART_121", "nombre": "Duración del juzgado", "dias": 1, "unidad": UNIDAD_ANIOS, "lado": LADO_JUZGADO, "base": "CGP art. 121", "es_alerta": True},
    {"tipo": "TUTELA", "codigo": "FALLO", "nombre": "Fallo de primera", "dias": 10, "unidad": UNIDAD_HABILES, "lado": LADO_JUZGADO, "base": "Decreto 2591 art. 29", "es_alerta": True},
    {"tipo": "TUTELA", "codigo": "IMPUGNACION", "nombre": "Impugnación", "dias": 3, "unidad": UNIDAD_HABILES, "lado": LADO_AMBOS, "base": "Decreto 2591 art. 31", "es_alerta": False},
    {"tipo": "TUTELA", "codigo": "ENVIO", "nombre": "Envío al superior", "dias": 2, "unidad": UNIDAD_CALENDARIO, "lado": LADO_JUZGADO, "base": "Decreto 2591 art. 32", "es_alerta": True},
    {"tipo": "TUTELA", "codigo": "SEGUNDA", "nombre": "Fallo de segunda", "dias": 20, "unidad": UNIDAD_CALENDARIO, "lado": LADO_JUZGADO, "base": "Decreto 2591 art. 32", "es_alerta": True},
    {"tipo": "TUTELA", "codigo": "CUMPLIMIENTO", "nombre": "Cumplimiento", "dias": 48, "unidad": UNIDAD_HORAS, "lado": LADO_DEMANDADO, "base": "Decreto 2591 art. 29", "es_alerta": True},
    {"tipo": "INSOLVENCIA_PNNC", "codigo": "CESACION", "nombre": "Chequeo de cesación de pagos", "dias": None, "unidad": UNIDAD_CALENDARIO, "lado": LADO_DEMANDANTE, "base": "CGP art. 538", "es_alerta": True},
])

# Mínima cuantía del monitorio: 40 SMMLV. El peso del salario se guarda por año.
SMMLV_MONITORIO = 40

ETAPAS = {
    "EJECUTIVO_PH": (
        "Presentación de la demanda",
        "Inadmisión",
        "Mandamiento de pago",
        "Medidas cautelares",
        "Notificación",
        "Excepciones",
        "Decisión",
        "Liquidación del crédito",
        "Terminación",
    ),
    "MONITORIO": ("Demanda", "Requerimiento de pago", "Oposición o sentencia", "Audiencia", "Terminación"),
    "RESTITUCION": ("Demanda", "Inadmisión", "Admisión", "Traslado", "Consignaciones", "Sentencia"),
    "INSOLVENCIA_PNNC": ("Solicitud", "Cesación de pagos", "Negociación", "Acuerdo o liquidación", "Terminación"),
    "TUTELA": ("Presentación", "Fallo", "Impugnación", "Segunda instancia", "Cumplimiento", "Desacato"),
    "VERBAL": ("Demanda", "Inadmisión", "Admisión", "Contestación", "Audiencias", "Sentencia", "Recursos", "Terminación"),
}
ETAPAS["EJECUTIVO_SINGULAR"] = ETAPAS["EJECUTIVO_PH"]
ETAPAS["EJECUTIVO_ALIMENTOS"] = ETAPAS["EJECUTIVO_PH"]

_TIPOS_POR_CODIGO = {t["codigo"]: t for t in TIPOS}


def plazos_de(tipo: str) -> list[dict]:
    return [p for p in PLAZOS if p["tipo"] == tipo]


def plazo(tipo: str, codigo: str) -> Optional[dict]:
    for fila in PLAZOS:
        if fila["tipo"] == tipo and fila["codigo"] == codigo:
            return fila
    return None


def es_defensa(calidad: Optional[str], *, asesora_deudor: bool = False) -> bool:
    if asesora_deudor:
        return True
    return str(calidad or "") in CALIDADES_DEFENSA


def es_cobro(calidad: Optional[str], *, asesora_deudor: bool = False) -> bool:
    return not es_defensa(calidad, asesora_deudor=asesora_deudor)


def duenio_plazo(lado: str, calidad: Optional[str]) -> dict:
    """Cruza el lado legal con la calidad. Vacío inseguro → Abogado con aviso."""
    lado_n = str(lado or "").upper()
    if lado_n == LADO_JUZGADO:
        return {"duenio": "Juzgado", "nos_toca": False, "incierto": False, "alerta": ""}
    if not calidad or calidad not in LADO_DE_CALIDAD:
        return {
            "duenio": "Abogado",
            "nos_toca": True,
            "incierto": True,
            "alerta": "Término no determinado: queda a cargo del Abogado",
        }
    nuestro = LADO_DE_CALIDAD[calidad]
    if lado_n == LADO_AMBOS or lado_n == nuestro:
        return {"duenio": "Abogado", "nos_toca": True, "incierto": False, "alerta": ""}
    return {"duenio": "Contraparte", "nos_toca": False, "incierto": False, "alerta": ""}


def nombre_tipo(codigo: Optional[str]) -> str:
    fila = _TIPOS_POR_CODIGO.get(str(codigo or "").strip().upper())
    return fila["nombre"] if fila else ""


def naturaleza_de_tipo(codigo: Optional[str]) -> Optional[str]:
    """EJECUTIVO o VERBAL. None si el código no está en el catálogo."""
    codigo_n = str(codigo or "").strip().upper()
    if codigo_n not in _TIPOS_POR_CODIGO:
        return None
    if codigo_n in _NATURALEZA_EJECUTIVO:
        return "EJECUTIVO"
    return "VERBAL"


def calidades_de(codigo: Optional[str]) -> tuple[str, ...]:
    codigo_n = str(codigo or "").strip().upper()
    if codigo_n == "TUTELA":
        return _CALIDADES_TUTELA
    if codigo_n == "INSOLVENCIA_PNNC":
        return _CALIDADES_INSOLVENCIA
    if codigo_n in _TIPOS_POR_CODIGO:
        return _CALIDADES_PARTE
    return tuple(ETIQUETA_CALIDAD)


def opciones_tramite() -> list[dict]:
    """Catálogo para los formularios: tipo, procedimiento derivado y calidades."""
    salida = []
    for tipo in TIPOS:
        if tipo.get("activo", True) is False:
            continue
        codigo = tipo["codigo"]
        salida.append({
            "codigo": codigo,
            "nombre": tipo["nombre"],
            "nombre_corto": NOMBRE_CORTO.get(codigo, tipo["nombre"]),
            "naturaleza": naturaleza_de_tipo(codigo),
            "plazos_automaticos": bool(tipo.get("plazos_automaticos", True)),
            "aplica_317": bool(tipo.get("aplica_317", True)),
            "calidades": [
                {"codigo": c, "etiqueta": ETIQUETA_CALIDAD[c]}
                for c in calidades_de(codigo)
            ],
        })
    return salida


def contexto_tramite() -> dict:
    opciones = opciones_tramite()
    return {
        "tipos_tramite": opciones,
        "calidades_por_tipo": {o["codigo"]: o["calidades"] for o in opciones},
        "etiquetas_calidad": ETIQUETA_CALIDAD,
    }


def sugerir_tipo_inicial(proceso: Optional[dict], obligacion: Optional[dict] = None) -> str:
    """Lo ya guardado, o la señal clara (cuotas, título, verbal). Si no hay señal, vacío."""
    actual = str((proceso or {}).get("tipo_tramite_codigo") or "").strip().upper()
    if actual in _TIPOS_POR_CODIGO:
        return actual
    obl = str((obligacion or {}).get("tipo_obligacion_codigo") or "").strip().upper()
    naturaleza = str((proceso or {}).get("naturaleza") or "").strip().upper()
    if obl == "CUOTAS_ADMINISTRACION":
        return "EJECUTIVO_PH"
    if obl in {"PAGARE", "LETRA_CAMBIO"}:
        return "EJECUTIVO_SINGULAR"
    if naturaleza == "VERBAL":
        return "VERBAL"
    return ""


def sugerir_calidad_inicial(proceso: Optional[dict], tipo: str) -> str:
    actual = str((proceso or {}).get("calidad") or "").strip().upper()
    permitidas = calidades_de(tipo) if tipo else ()
    if actual in permitidas:
        return actual
    if CALIDAD_DEMANDANTE in permitidas:
        return CALIDAD_DEMANDANTE
    if permitidas:
        return permitidas[0]
    return actual


def preparar_clasificacion(
    *,
    tipo_tramite_codigo: str = "",
    calidad: str = "",
    naturaleza: str = "",
    tipo_obligacion_codigo: str = "",
    exigir_tramite: bool = False,
) -> dict:
    """Una sola clasificación. El tipo manda sobre naturaleza.

    Sin tipo y sin exigirlo, se conserva la naturaleza vieja (radicaciones
    que todavía no envían el catálogo).
    """
    tipo = str(tipo_tramite_codigo or "").strip().upper()
    calidad_n = str(calidad or "").strip().upper()
    naturaleza_in = str(naturaleza or "").strip().upper()
    obl = str(tipo_obligacion_codigo or "").strip().upper()

    if not tipo:
        if exigir_tramite or calidad_n:
            raise ValueError("Elige el tipo de trámite.")
        if naturaleza_in not in {"EJECUTIVO", "VERBAL"}:
            raise ValueError("La naturaleza debe ser EJECUTIVO o VERBAL")
        return {
            "tipo_tramite_codigo": "",
            "calidad": "",
            "naturaleza": naturaleza_in,
            "tipo_tramite_motivo": "",
            "calidad_motivo": "",
        }

    derivada = naturaleza_de_tipo(tipo)
    if derivada is None:
        raise ValueError("Ese tipo de trámite no está en el catálogo.")
    if not calidad_n:
        raise ValueError("Elige la calidad en la que actuamos.")
    if calidad_n not in calidades_de(tipo):
        raise ValueError("Esa calidad no corresponde a este tipo de trámite.")
    if tipo == "EJECUTIVO_PH" and obl and obl != "CUOTAS_ADMINISTRACION":
        raise ValueError(
            "El ejecutivo de propiedad horizontal se registra con cuotas de administración."
        )
    if obl == "CUOTAS_ADMINISTRACION" and tipo != "EJECUTIVO_PH" and derivada == "EJECUTIVO":
        raise ValueError(
            "Las cuotas de administración corresponden al ejecutivo de propiedad horizontal."
        )
    return {
        "tipo_tramite_codigo": tipo,
        "calidad": calidad_n,
        "naturaleza": derivada,
        "tipo_tramite_motivo": f"Elegido en el expediente: {nombre_tipo(tipo)}.",
        "calidad_motivo": f"Calidad elegida: {ETIQUETA_CALIDAD.get(calidad_n, calidad_n)}.",
    }


def marco_alerta(codigo: str, calidad: Optional[str]) -> dict:
    """Riesgo, oportunidad o solo aviso. El art. 121 a favor del demandado no es tarea."""
    info = duenio_plazo(
        LADO_DEMANDANTE if codigo in {"ART_90", "ART_317_1", "ART_317_2"} else LADO_JUZGADO,
        calidad,
    )
    if codigo == "ART_121":
        if LADO_DE_CALIDAD.get(calidad or "") == LADO_DEMANDADO:
            return {"texto": "El juzgado va largo. Solo aviso: la demora nos favorece.", "es_tarea": False, "tono": "aviso"}
        return {"texto": "Oportunidad: el juzgado superó el año del art. 121. Se puede pedir.", "es_tarea": True, "tono": "oportunidad"}
    if codigo in {"ART_317_1", "ART_317_2", "ART_90"}:
        if info["nos_toca"]:
            return {"texto": "Riesgo: este término es nuestro.", "es_tarea": True, "tono": "riesgo"}
        if codigo == "ART_90":
            return {"texto": "No es nuestra carga.", "es_tarea": False, "tono": "aviso"}
        return {"texto": "Oportunidad: el término es de la contraparte. Se puede pedir.", "es_tarea": True, "tono": "oportunidad"}
    return {"texto": "", "es_tarea": info["nos_toca"], "tono": "tarea" if info["nos_toca"] else "vigilancia"}
