-- Banderas manuales del CRM por cuenta (radicado).
-- Aditiva e idempotente: no toca gestiones ni acuerdos históricos.

CREATE TABLE IF NOT EXISTS crm_cuenta_banderas (
    radicado_interno TEXT PRIMARY KEY,
    no_contactar BOOLEAN NOT NULL DEFAULT FALSE,
    acuerdo_por_verificar BOOLEAN NOT NULL DEFAULT FALSE,
    actualizado_por TEXT,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_crm_cuenta_banderas_no_contactar
    ON crm_cuenta_banderas (no_contactar)
    WHERE no_contactar = TRUE;

CREATE INDEX IF NOT EXISTS idx_crm_cuenta_banderas_verificar
    ON crm_cuenta_banderas (acuerdo_por_verificar)
    WHERE acuerdo_por_verificar = TRUE;
