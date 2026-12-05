-- Catálogo editable de tipos, etapas y plazos. No toca expedientes.

CREATE TABLE IF NOT EXISTS tipos_tramite (
    codigo TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    plazos_automaticos BOOLEAN NOT NULL DEFAULT TRUE,
    aplica_317 BOOLEAN NOT NULL DEFAULT TRUE,
    activo BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS tipos_tramite_etapa (
    id BIGSERIAL PRIMARY KEY,
    tipo_codigo TEXT NOT NULL REFERENCES tipos_tramite(codigo),
    orden INTEGER NOT NULL,
    nombre TEXT NOT NULL,
    UNIQUE (tipo_codigo, orden)
);

CREATE TABLE IF NOT EXISTS tipos_tramite_plazo (
    id BIGSERIAL PRIMARY KEY,
    tipo_codigo TEXT NOT NULL REFERENCES tipos_tramite(codigo),
    codigo TEXT NOT NULL,
    nombre TEXT NOT NULL,
    dias INTEGER,
    unidad TEXT NOT NULL DEFAULT 'dias_habiles',
    lado TEXT NOT NULL,
    base_legal TEXT,
    es_alerta BOOLEAN NOT NULL DEFAULT FALSE,
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (tipo_codigo, codigo)
);

INSERT INTO tipos_tramite (codigo, nombre, plazos_automaticos, aplica_317) VALUES
    ('EJECUTIVO_PH', 'Ejecutivo de propiedad horizontal', TRUE, TRUE),
    ('EJECUTIVO_SINGULAR', 'Ejecutivo singular', TRUE, TRUE),
    ('MONITORIO', 'Monitorio', TRUE, TRUE),
    ('RESTITUCION', 'Restitución de inmueble arrendado', TRUE, TRUE),
    ('INSOLVENCIA_PNNC', 'Insolvencia de persona natural no comerciante', FALSE, TRUE),
    ('TUTELA', 'Acción de tutela', TRUE, FALSE),
    ('VERBAL', 'Verbal civil o comercial', TRUE, TRUE)
ON CONFLICT (codigo) DO NOTHING;
