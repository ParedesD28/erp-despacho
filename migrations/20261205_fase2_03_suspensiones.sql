-- Cierres extra de términos. Nacionales o de un solo juzgado. No se borran: se anulan.

CREATE TABLE IF NOT EXISTS suspensiones_terminos (
    id BIGSERIAL PRIMARY KEY,
    alcance TEXT NOT NULL DEFAULT 'NACIONAL',
    juzgado TEXT,
    fecha_inicial DATE NOT NULL,
    fecha_final DATE NOT NULL,
    motivo TEXT NOT NULL,
    acuerdo TEXT,
    usuario TEXT,
    anulado BOOLEAN NOT NULL DEFAULT FALSE,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_suspension_alcance CHECK (alcance IN ('NACIONAL', 'JUZGADO')),
    CONSTRAINT ck_suspension_fechas CHECK (fecha_final >= fecha_inicial)
);
