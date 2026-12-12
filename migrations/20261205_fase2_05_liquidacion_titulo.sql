-- Liquidaciones de títulos. No usa expensas_ph ni el liquidador de cuotas.

CREATE TABLE IF NOT EXISTS liquidaciones_titulo (
    id BIGSERIAL PRIMARY KEY,
    radicado_interno TEXT,
    capital NUMERIC(14,2) NOT NULL,
    fecha_exigibilidad DATE NOT NULL,
    tasa_ea_pactada NUMERIC(10,6) NOT NULL,
    fecha_corte DATE NOT NULL,
    capital_saldo NUMERIC(14,2),
    intereses NUMERIC(14,2),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS liquidaciones_titulo_abono (
    id BIGSERIAL PRIMARY KEY,
    liquidacion_id BIGINT NOT NULL REFERENCES liquidaciones_titulo(id) ON DELETE CASCADE,
    fecha DATE NOT NULL,
    valor NUMERIC(14,2) NOT NULL,
    a_intereses NUMERIC(14,2) NOT NULL DEFAULT 0,
    a_capital NUMERIC(14,2) NOT NULL DEFAULT 0
);
