-- Asignación de cuentas CRM a auxiliares de cobro.
-- Aditiva e idempotente: no reasigna ni borra datos existentes.

CREATE TABLE IF NOT EXISTS crm_cuenta_asignacion (
    radicado_interno TEXT PRIMARY KEY,
    auxiliar_id INTEGER NOT NULL,
    asignado_por TEXT,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_crm_cuenta_asignacion_auxiliar
    ON crm_cuenta_asignacion (auxiliar_id);
