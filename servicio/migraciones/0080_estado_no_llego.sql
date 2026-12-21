-- 0080: estado «no_llego» de la reserva (no-show, decisión del hotel 2026-12-21): el huésped no se
-- presentó y recepción lo registró. Antes solo se podía cerrar como «cancelada».
--
-- No toca reservas existentes. El no solape (`reservas_sin_solape`) solo mira «confirmada» y
-- «en_estadia», así que una reserva marcada suelta la habitación igual que una cancelada. Idempotente.
ALTER TABLE reservas DROP CONSTRAINT IF EXISTS reservas_estado_valido;
ALTER TABLE reservas ADD CONSTRAINT reservas_estado_valido
    CHECK (estado IN ('confirmada', 'en_estadia', 'finalizada', 'cancelada', 'no_llego'));
