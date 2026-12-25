-- 0082 (2026-12-25, alcance V1 aprobado el 2026-12-22). Aditiva e idempotente. La 0081 es del PR #677.
-- 1) Reservas de agencia externa (Booking, Airbnb): el monto que cobró el sitio por toda la estadía y lo
--    que habría costado con la tarifa del hotel, para comparar. NULL en las demás reservas y en las anteriores.
ALTER TABLE reservas ADD COLUMN IF NOT EXISTS monto_agencia_clp INTEGER
    CHECK (monto_agencia_clp IS NULL OR monto_agencia_clp > 0);
ALTER TABLE reservas ADD COLUMN IF NOT EXISTS total_lista_clp INTEGER
    CHECK (total_lista_clp IS NULL OR total_lista_clp > 0);

-- 2) Correos automáticos al huésped: una fila por mensaje. La clave primaria es la que impide enviarlo dos
--    veces: `referencia` es la reserva o, en un grupo, el grupo (con la fecha de Llegada en el recordatorio).
--    No guarda el correo del huésped ni el texto: eso queda, enmascarado, en `mensajes_huesped_envios`.
CREATE TABLE IF NOT EXISTS correos_automaticos (
    plantilla TEXT NOT NULL CHECK (plantilla IN ('confirmacion', 'recordatorio')),
    referencia TEXT NOT NULL,
    empresa_id TEXT NOT NULL,
    reserva_id TEXT NOT NULL REFERENCES reservas(id),
    estado TEXT NOT NULL CHECK (estado IN ('enviando', 'enviado', 'fallido', 'agotado')),
    intentos INTEGER NOT NULL DEFAULT 1 CHECK (intentos > 0),
    ultimo_error TEXT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (plantilla, referencia)
);
CREATE INDEX IF NOT EXISTS idx_correos_automaticos_agotados ON correos_automaticos (empresa_id, reserva_id)
    WHERE estado = 'agotado';
