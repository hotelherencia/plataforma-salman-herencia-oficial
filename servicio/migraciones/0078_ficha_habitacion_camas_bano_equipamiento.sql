-- 0078: ficha completa de la habitación (requisito 4.1, issue #530): camas, baño y equipamiento.
-- Columnas opcionales: NULL = aún no registrado. Las habitaciones existentes nacen sin dato y la
-- administración del hotel los completa desde la ficha. Aditiva e idempotente.
ALTER TABLE habitaciones ADD COLUMN IF NOT EXISTS camas TEXT
    CHECK (camas IS NULL OR length(camas) BETWEEN 1 AND 120);
ALTER TABLE habitaciones ADD COLUMN IF NOT EXISTS bano TEXT
    CHECK (bano IS NULL OR bano IN ('privado', 'compartido'));
ALTER TABLE habitaciones ADD COLUMN IF NOT EXISTS equipamiento TEXT[]
    CHECK (equipamiento IS NULL OR cardinality(equipamiento) BETWEEN 1 AND 20);
