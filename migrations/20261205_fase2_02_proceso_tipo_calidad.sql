-- Tipo y calidad del expediente. Columnas nuevas, vacías. Lo viejo se queda.

ALTER TABLE procesos ADD COLUMN IF NOT EXISTS tipo_tramite_codigo TEXT;
ALTER TABLE procesos ADD COLUMN IF NOT EXISTS tipo_tramite_motivo TEXT;
ALTER TABLE procesos ADD COLUMN IF NOT EXISTS calidad TEXT;
ALTER TABLE procesos ADD COLUMN IF NOT EXISTS calidad_motivo TEXT;
ALTER TABLE procesos ADD COLUMN IF NOT EXISTS cliente_contacto_id INTEGER;
ALTER TABLE procesos ADD COLUMN IF NOT EXISTS contraparte_contacto_id INTEGER;
ALTER TABLE procesos ADD COLUMN IF NOT EXISTS asesora_deudor BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS idx_procesos_tipo_tramite ON procesos (tipo_tramite_codigo);
CREATE INDEX IF NOT EXISTS idx_procesos_calidad ON procesos (calidad);
CREATE INDEX IF NOT EXISTS idx_procesos_cliente ON procesos (cliente_contacto_id);
