-- CRM: bitácora de asignación, marcas de contacto, nombre visible y pago de cuotas.
-- Aditiva e idempotente. No modifica datos de public fuera de este esquema.

CREATE TABLE IF NOT EXISTS crm_asignacion_auditoria (
    id SERIAL PRIMARY KEY,
    radicado_interno TEXT NOT NULL,
    auxiliar_id INTEGER,
    encargado_nombre TEXT,
    asignado_por TEXT NOT NULL,
    asignado_en TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_crm_asignacion_auditoria_fecha
    ON crm_asignacion_auditoria (asignado_en DESC);

CREATE TABLE IF NOT EXISTS crm_contacto_marcas (
    contacto_id INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    valor TEXT NOT NULL,
    estado TEXT NOT NULL,
    marcado_por TEXT,
    marcado_en TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (contacto_id, tipo, valor)
);

CREATE TABLE IF NOT EXISTS crm_nombre_visible (
    contacto_id INTEGER PRIMARY KEY,
    nombre_visible TEXT NOT NULL,
    actualizado_por TEXT,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE acuerdos_pago_cuotas ADD COLUMN IF NOT EXISTS cumplida_en TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE acuerdos_pago_cuotas ADD COLUMN IF NOT EXISTS cumplida_por TEXT;

CREATE INDEX IF NOT EXISTS idx_gestiones_crm_radicado_fecha
    ON gestiones_crm (radicado_interno, fecha DESC);

CREATE INDEX IF NOT EXISTS idx_acuerdos_pago_obligacion
    ON acuerdos_pago (obligacion_id);

CREATE INDEX IF NOT EXISTS idx_acuerdos_pago_cuotas_acuerdo
    ON acuerdos_pago_cuotas (acuerdo_id, numero_cuota);
