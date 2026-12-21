-- 0079: «Matrimonial + 1» (HAB-08 y HAB-16) cuesta $65.000 por noche, igual que la Triple
-- (definiciones de Administración 2026-11-21, ratificado 2026-12-21). La capacidad no cambia.
--
-- Solo hacia adelante e idempotente. No toca precios propios, excepciones por fecha ni reservas
-- existentes (su precio está congelado en reserva_noches). Un tipo sin precio base (NULL) sigue sin
-- precio: lo completa el arranque con la referencial vigente (servicio/inventario_documental.py).
DO $$
DECLARE
    anterior INTEGER;
    resumen TEXT;
BEGIN
    SELECT precio_base_clp INTO anterior FROM tipos_habitacion WHERE id = 'matrimonial_mas_1' FOR UPDATE;
    IF anterior IS NOT NULL AND anterior <> 65000 THEN
        UPDATE tipos_habitacion SET precio_base_clp = 65000, actualizado_en = clock_timestamp()
        WHERE id = 'matrimonial_mas_1';
        resumen := format('matrimonial_mas_1: precio base %s -> 65000', anterior);
        INSERT INTO auditoria (id, actor, accion, recurso, resultado)
        VALUES ('AUD-M79-' || substr(md5(resumen || clock_timestamp()::text), 1, 12),
                'migracion_0079', 'tipos.precio', 'matrimonial_mas_1', resumen);
    END IF;
END $$;
