-- Ciudad y tipo de soporte del diagnóstico de cartera.
-- La tabla consultas_web todavía no está en producción: estas columnas
-- se agregan también en bases que ya aplicaron 20261218_consultas_web.

ALTER TABLE consultas_web
    ADD COLUMN IF NOT EXISTS ciudad TEXT,
    ADD COLUMN IF NOT EXISTS via_soportes TEXT;
