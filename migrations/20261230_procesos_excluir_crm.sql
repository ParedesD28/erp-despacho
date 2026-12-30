-- Marca procesos que no son cartera de cobro para ocultarlos del CRM.
-- Idempotente: la columna se agrega solo si falta y el UPDATE es acotado.

ALTER TABLE procesos
    ADD COLUMN IF NOT EXISTS excluir_crm BOOLEAN NOT NULL DEFAULT FALSE;

UPDATE procesos
   SET excluir_crm = TRUE
 WHERE radicado_interno IN ('EXP-0006', 'EXP-0089');
