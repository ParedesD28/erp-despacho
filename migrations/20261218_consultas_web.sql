-- Solicitudes del formulario público "Diagnóstico de cartera" (gestionlegal.co).
-- Tabla nueva. No modifica tablas ni columnas que ya existen.

CREATE TABLE IF NOT EXISTS consultas_web (
    id BIGSERIAL PRIMARY KEY,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tipo TEXT NOT NULL,
    nombre TEXT NOT NULL,
    contacto TEXT NOT NULL,
    deudores TEXT NOT NULL,
    monto TEXT NOT NULL,
    soportes TEXT NOT NULL,
    antiguedad TEXT NOT NULL,
    nota TEXT
);

CREATE INDEX IF NOT EXISTS idx_consultas_web_creado_en
    ON consultas_web (creado_en DESC);
