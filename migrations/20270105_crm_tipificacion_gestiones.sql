-- Tipificación de gestiones del CRM.
-- Aditiva e idempotente. Las gestiones viejas quedan sin tipificar (columnas nulas).
-- No borra ni reescribe resúmenes históricos.

ALTER TABLE gestiones_crm ADD COLUMN IF NOT EXISTS canal TEXT;
ALTER TABLE gestiones_crm ADD COLUMN IF NOT EXISTS resultado_contacto TEXT;
ALTER TABLE gestiones_crm ADD COLUMN IF NOT EXISTS resultado_gestion TEXT;
ALTER TABLE gestiones_crm ADD COLUMN IF NOT EXISTS promesa_valor NUMERIC(18, 2);

CREATE INDEX IF NOT EXISTS idx_gestiones_crm_tipificacion
    ON gestiones_crm (radicado_interno, resultado_gestion, promesa_pago_fecha);
