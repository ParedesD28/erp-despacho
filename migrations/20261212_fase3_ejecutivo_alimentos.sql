-- Ejecutivo de alimentos en el catálogo de tipos de trámite.
-- Aditivo e idempotente: si el código ya existe, deja los flags pedidos.

INSERT INTO tipos_tramite (codigo, nombre, plazos_automaticos, aplica_317, activo)
VALUES ('EJECUTIVO_ALIMENTOS', 'Ejecutivo de alimentos', TRUE, TRUE, TRUE)
ON CONFLICT (codigo) DO UPDATE SET
    nombre = EXCLUDED.nombre,
    plazos_automaticos = TRUE,
    aplica_317 = TRUE,
    activo = TRUE;
