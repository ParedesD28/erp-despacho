-- Correos y teléfonos adicionales. Las columnas viejas se quedan.

CREATE TABLE IF NOT EXISTS contacto_canales (
    id BIGSERIAL PRIMARY KEY,
    contacto_id INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    valor TEXT NOT NULL,
    es_principal BOOLEAN NOT NULL DEFAULT FALSE,
    fuente TEXT,
    fecha_reporte DATE,
    veces_reportado INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT ck_contacto_canal_tipo CHECK (tipo IN ('TELEFONO', 'EMAIL'))
);

CREATE INDEX IF NOT EXISTS idx_contacto_canales_contacto
    ON contacto_canales (contacto_id, tipo);

INSERT INTO contacto_canales (contacto_id, tipo, valor, es_principal, fuente, veces_reportado)
SELECT c.id, 'TELEFONO', BTRIM(c.telefono), TRUE, 'MIGRACION_ERP', 1
FROM contactos c
WHERE c.telefono IS NOT NULL
  AND BTRIM(c.telefono) <> ''
  AND NOT EXISTS (
      SELECT 1 FROM contacto_canales x
      WHERE x.contacto_id = c.id AND x.tipo = 'TELEFONO' AND x.es_principal
  );

INSERT INTO contacto_canales (contacto_id, tipo, valor, es_principal, fuente, veces_reportado)
SELECT c.id, 'EMAIL', BTRIM(c.email), TRUE, 'MIGRACION_ERP', 1
FROM contactos c
WHERE c.email IS NOT NULL
  AND BTRIM(c.email) <> ''
  AND NOT EXISTS (
      SELECT 1 FROM contacto_canales x
      WHERE x.contacto_id = c.id AND x.tipo = 'EMAIL' AND x.es_principal
  );
