-- Apartamento activo o inactivo, con historial. Los que ya existen quedan activos.

ALTER TABLE inmuebles_ph ADD COLUMN IF NOT EXISTS estado TEXT NOT NULL DEFAULT 'ACTIVO';

CREATE TABLE IF NOT EXISTS inmueble_estados (
    id BIGSERIAL PRIMARY KEY,
    inmueble_id INTEGER NOT NULL,
    accion TEXT NOT NULL,
    motivo TEXT,
    usuario TEXT,
    fecha TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_inmueble_estado_accion CHECK (accion IN ('INACTIVAR', 'ACTIVAR'))
);

CREATE INDEX IF NOT EXISTS idx_inmueble_estados_unidad
    ON inmueble_estados (inmueble_id, fecha DESC);
