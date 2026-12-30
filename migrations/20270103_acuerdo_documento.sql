-- Campos opcionales del formato aprobado del posible acuerdo.
-- Aditiva e idempotente.

ALTER TABLE acuerdos_pago ADD COLUMN IF NOT EXISTS honorarios NUMERIC(14, 2);
ALTER TABLE acuerdos_pago ADD COLUMN IF NOT EXISTS cuenta_pago TEXT;
