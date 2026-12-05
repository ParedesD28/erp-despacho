-- Marcas del art. 317. No decretan nada: solo alimentan el aviso.

ALTER TABLE procesos ADD COLUMN IF NOT EXISTS requerimiento_317_fecha DATE;
ALTER TABLE procesos ADD COLUMN IF NOT EXISTS requerimiento_317_cumplido BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE actuaciones_proceso ADD COLUMN IF NOT EXISTS no_impulsa BOOLEAN NOT NULL DEFAULT FALSE;
