-- Probabilidad de pago del CRM.
-- Aditiva e idempotente. No toca expensas_ph ni ninguna tabla que lean el liquidador,
-- el saldo del CRM, las cartas, los SMS o la facturación.
--
-- historial_pagos_predictivo: historial de facturación y pagos SOLO para el predictivo.
--   La alimentan la carga inicial (scripts/cargar_historial_predictivo.py) y, desde ahora,
--   cada lote de facturación mensual (todas las unidades del PDF, incluidas las que están al día).
--   Solo la lee crm_probabilidad_service.
-- crm_probabilidad_pago: puntaje mensual por cuenta, calculado junto con la liquidación del mes.

CREATE TABLE IF NOT EXISTS historial_pagos_predictivo (
    id BIGSERIAL PRIMARY KEY,
    conjunto_id INTEGER NOT NULL,
    unidad TEXT NOT NULL,
    ref_pago TEXT,
    inmueble_id INTEGER,
    obligacion_id INTEGER,
    periodo_anio INTEGER NOT NULL,
    periodo_mes INTEGER NOT NULL CHECK (periodo_mes BETWEEN 1 AND 12),
    fecha DATE,
    concepto TEXT,
    documento TEXT,
    -- Orden de la línea dentro del archivo: un mismo recibo reparte el pago en varias líneas iguales.
    linea INTEGER NOT NULL DEFAULT 0,
    valor_facturado NUMERIC(18, 2),
    valor_pagado NUMERIC(18, 2),
    saldo_anterior NUMERIC(18, 2),
    -- Mes al que corresponde valor_pagado. En las facturas, «Abono último Mes» es el pago del mes anterior.
    pago_anio INTEGER,
    pago_mes INTEGER,
    fuente TEXT NOT NULL CHECK (fuente IN ('estado_cuenta', 'factura')),
    -- Fecha de corte del estado de cuenta del que sale la fila (solo fuente estado_cuenta).
    corte_estado DATE,
    archivo_origen TEXT NOT NULL,
    lote_facturacion_id BIGINT,
    cargado_en TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_historial_pagos_predictivo
    ON historial_pagos_predictivo (
        fuente, conjunto_id, unidad, periodo_anio, periodo_mes,
        COALESCE(fecha, DATE '1900-01-01'), COALESCE(documento, ''), COALESCE(concepto, ''), linea
    );
CREATE INDEX IF NOT EXISTS idx_historial_pagos_predictivo_obligacion
    ON historial_pagos_predictivo (obligacion_id);
CREATE INDEX IF NOT EXISTS idx_historial_pagos_predictivo_unidad
    ON historial_pagos_predictivo (conjunto_id, unidad);

CREATE TABLE IF NOT EXISTS crm_probabilidad_pago (
    obligacion_id INTEGER NOT NULL,
    anio INTEGER NOT NULL,
    mes INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    puntaje INTEGER,
    nivel TEXT NOT NULL,
    razones JSONB,
    componentes JSONB,
    fuente_historial TEXT,
    calculado_en TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (obligacion_id, anio, mes)
);
