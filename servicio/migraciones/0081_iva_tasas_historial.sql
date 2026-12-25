-- 0081: historial de la tasa de IVA. Los reportes de un mes pasado usan la tasa que regía entonces,
-- no la vigente hoy. El disparador registra todo cambio de `ajustes_plataforma.iva_porcentaje` desde
-- el día en que se hace (fecha de Chile); dos cambios el mismo día dejan el último.
--
-- La tasa vigente al migrar se toma como la de siempre: antes de esta tabla no se guardaba historial.
-- Aditiva e idempotente; no toca ventas, pagos ni documentos.
CREATE TABLE IF NOT EXISTS iva_tasas (
    vigente_desde DATE PRIMARY KEY,
    tasa NUMERIC(6, 3) NOT NULL CHECK (tasa >= 0 AND tasa <= 100),
    registrada_en TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

INSERT INTO iva_tasas (vigente_desde, tasa)
SELECT DATE '2000-01-01', COALESCE((SELECT valor FROM ajustes_plataforma WHERE clave = 'iva_porcentaje'), 19)
WHERE NOT EXISTS (SELECT 1 FROM iva_tasas);

CREATE OR REPLACE FUNCTION registrar_tasa_iva() RETURNS trigger AS $$
BEGIN
    INSERT INTO iva_tasas (vigente_desde, tasa)
    VALUES ((clock_timestamp() AT TIME ZONE 'America/Santiago')::date, NEW.valor)
    ON CONFLICT (vigente_desde) DO UPDATE SET tasa = EXCLUDED.tasa, registrada_en = clock_timestamp();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS ajustes_registrar_tasa_iva ON ajustes_plataforma;
CREATE TRIGGER ajustes_registrar_tasa_iva
    AFTER INSERT OR UPDATE OF valor ON ajustes_plataforma
    FOR EACH ROW WHEN (NEW.clave = 'iva_porcentaje')
    EXECUTE FUNCTION registrar_tasa_iva();
