-- Caché mensual de liquidación del CRM y columnas de resultado de cuota.
-- Aditiva e idempotente.

CREATE TABLE IF NOT EXISTS crm_nombre_visible (
    contacto_id INTEGER PRIMARY KEY,
    nombre_visible TEXT NOT NULL,
    actualizado_por TEXT,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS crm_liquidacion_mes (
    obligacion_id INTEGER NOT NULL,
    anio INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    saldo NUMERIC(18, 2),
    huella TEXT NOT NULL,
    calculado_en TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (obligacion_id, anio, mes)
);

ALTER TABLE acuerdos_pago_cuotas ADD COLUMN IF NOT EXISTS resultado_por TEXT;
ALTER TABLE acuerdos_pago_cuotas ADD COLUMN IF NOT EXISTS resultado_en TIMESTAMP WITHOUT TIME ZONE;
