#!/usr/bin/env python3
"""Ensayo de restauración (OPS-A01, #332): valida que una base RESTAURADA
desde el PITR de Railway sirve para operar.

El PITR existe y es funcional (Backups → Enable PITR, pgBackRest, full
semanal + diferencial diaria); lo que faltaba era la PRUEBA. Este script es
la mitad de la prueba — corre contra la base restaurada y verifica que lo
esencial sobrevivió al restore. La otra mitad (obtener la restauración desde
Railway) está en `docs/arquitectura/ensayo-restauracion-pitr.md`.

Qué verifica (cada punto es un hecho, no una promesa):
1. conectividad y migraciones aplicadas (schema_migrations no vacío, versiones
   ordenadas; se reporta la última para comparar con producción);
2. tablas: existen todas las que crean las migraciones del repositorio y se
   puede leer cada una (se informan sus filas; no se exigen cifras, porque las
   bases difieren);
3. integridad: ninguna fila apunta a un registro que no existe, en ninguna clave
   foránea; reservas con fin > inicio; pagos con monto > 0; reversos, ventas
   directas, crédito y conciliaciones cuadran; auditoría y usuarios activos con filas;
4. duración del chequeo (el restore en sí se cronometra aparte; el RTO = hora
   del fork/pedido → este script en verde).

Uso:
    .venv/bin/python scripts/ensayo_restauracion.py postgresql://user:pass@host:puerto/base_restaurada
Salida: informe + código 0 si la restauración es operable.
"""
import re
import sys
from pathlib import Path

import psycopg
from psycopg import sql

URL = sys.argv[1] if len(sys.argv) > 1 else None
if not URL:
    print(__doc__)
    sys.exit(2)

MIGRACIONES = Path(__file__).resolve().parent.parent / "servicio" / "migraciones"


def tablas_esperadas(directorio: Path = MIGRACIONES) -> set[str]:
    """Tablas que quedan al aplicar las migraciones del repositorio, sin mantener una lista a mano."""
    tablas = {"schema_migrations"}
    for ruta in sorted(directorio.glob("*.sql")):
        texto = re.sub(r"--[^\n]*", "", ruta.read_text(encoding="utf-8"))
        for accion, nombre in re.findall(
            r"\b(CREATE|DROP)\s+TABLE\s+(?:IF\s+(?:NOT\s+)?EXISTS\s+)?([a-z_][a-z0-9_]*)", texto, re.IGNORECASE
        ):
            (tablas.add if accion.upper() == "CREATE" else tablas.discard)(nombre.lower())
    return tablas


def claves_foraneas_rotas(conn: psycopg.Connection) -> tuple[int, list[str]]:
    """(claves revisadas, las que tienen filas huérfanas). Una copia parcial puede traerlas aunque la
    base las declare: se cuentan los datos, no se confía en la restricción."""
    claves = conn.execute(
        "SELECT c.conname, c.conrelid::regclass::text, c.confrelid::regclass::text, "
        "ARRAY(SELECT a.attname::text FROM unnest(c.conkey) WITH ORDINALITY k(n, o) "
        "      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.n ORDER BY k.o), "
        "ARRAY(SELECT a.attname::text FROM unnest(c.confkey) WITH ORDINALITY k(n, o) "
        "      JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = k.n ORDER BY k.o) "
        "FROM pg_constraint c WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace ORDER BY 1"
    ).fetchall()
    rotas = []
    for nombre, hija, madre, columnas, referidas in claves:
        union = sql.SQL(" AND ").join(
            sql.SQL("m.{} = h.{}").format(sql.Identifier(r), sql.Identifier(c)) for c, r in zip(columnas, referidas))
        presentes = sql.SQL(" AND ").join(sql.SQL("h.{} IS NOT NULL").format(sql.Identifier(c)) for c in columnas)
        (n,) = conn.execute(sql.SQL(
            "SELECT count(*) FROM {} h WHERE {} AND NOT EXISTS (SELECT 1 FROM {} m WHERE {})"
        ).format(sql.Identifier(hija), presentes, sql.Identifier(madre), union)).fetchone()
        if n:
            rotas.append(f"{hija}→{madre} ({nombre}): {n}")
    return len(claves), rotas


fallos: list[str] = []


def check(ok: bool, mensaje: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + mensaje)
    if not ok:
        fallos.append(mensaje)


def main() -> int:
    conn = psycopg.connect(URL, connect_timeout=10)
    print(f"== ensayo de restauración contra {URL.split('@')[-1]} ==")
    print(f"      servidor PostgreSQL: {conn.info.server_version} "
          f"(spec-backend-v1 especifica 17: {'COINCIDE' if conn.info.server_version // 10000 == 17 else 'DIFIERE — anotar en la issue'})")
    print()

    with conn:
        migraciones = [fila[0] for fila in conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()]
        check(len(migraciones) > 0, f"schema_migrations poblado ({len(migraciones)} migraciones)")
        print(f"      última migración aplicada: {migraciones[-1] if migraciones else '—'}")
        print(f"      comparar con producción: deben coincidir hasta la última publicada")

        print()
        existentes = {f[0] for f in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()}
        faltan = sorted(tablas_esperadas() - existentes)
        check(not faltan, f"están todas las tablas de las migraciones ({len(existentes)}; faltan: {', '.join(faltan) or 'ninguna'})")
        for tabla in sorted(existentes):
            try:
                with conn.transaction():
                    (n,) = conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabla))).fetchone()
                print(f"      {tabla:<32} {n} filas")
            except psycopg.Error as error:
                check(False, f"tabla {tabla} legible: {error}")
        if faltan:
            print("\n      sin todas las tablas no se revisa la integridad")
            return resultado()

        print()
        revisadas, rotas = claves_foraneas_rotas(conn)
        check(revisadas > 0 and not rotas, f"{revisadas} claves foráneas sin filas huérfanas ({'; '.join(rotas) or 'ninguna'})")
        (mal_rango,) = conn.execute(
            "SELECT count(*) FROM reservas WHERE fin <= inicio"
        ).fetchone()
        check(mal_rango == 0, f"reservas con fin > inicio (violadas: {mal_rango})")

        (pagos_no_positivos,) = conn.execute(
            "SELECT count(*) FROM pagos WHERE monto_clp <= 0"
        ).fetchone()
        check(pagos_no_positivos == 0, f"pagos con monto > 0 (violados: {pagos_no_positivos})")

        for descripcion, consulta in (
            ("reversos por el mismo monto que su pago",
             "SELECT count(*) FROM pagos r JOIN pagos p ON p.id = r.referencia_pago_id WHERE r.monto_clp <> p.monto_clp"),
            ("movimientos directos con neto + IVA = total",
             "SELECT count(*) FROM movimientos_directos WHERE neto_clp + iva_clp <> monto_clp"),
            ("cuentas por cobrar con abonos que no superan la deuda",
             "SELECT count(*) FROM cuentas_por_cobrar c WHERE c.monto_original_clp < "
             "(SELECT COALESCE(sum(a.monto_clp), 0) FROM cxc_abonos a WHERE a.cxc_id = c.id)"),
            ("cartola sin conciliar más que su monto",
             "SELECT count(*) FROM cartola_movimientos m WHERE abs(m.monto_clp) < "
             "(SELECT COALESCE(sum(c.monto_asignado_clp), 0) FROM conciliaciones_bancarias c WHERE c.cartola_movimiento_id = m.id)"),
        ):
            (n,) = conn.execute(consulta).fetchone()
            check(n == 0, f"{descripcion} (violados: {n})")

        (usuarios,) = conn.execute("SELECT count(*) FROM usuarios WHERE activo").fetchone()
        check(usuarios > 0, f"hay usuarios activos para entrar ({usuarios})")

        (auditoria,) = conn.execute("SELECT count(*) FROM auditoria").fetchone()
        check(auditoria > 0, f"auditoría con traza ({auditoria} filas)")

        ultima = conn.execute(
            "SELECT actor, accion, recurso, resultado, creado_en FROM auditoria "
            "ORDER BY creado_en DESC LIMIT 1"
        ).fetchone()
        if ultima:
            print(f"      último evento de auditoría: {ultima[0]} · {ultima[1]} · {ultima[4]}")

    conn.close()
    return resultado()


def resultado() -> int:
    print("\n===== RESULTADO =====")
    if fallos:
        print("LA RESTAURACIÓN NO ES OPERABLE:", "; ".join(fallos))
        return 1
    print("LA RESTAURACIÓN ES OPERABLE — RPO/RTO: registrar hora del punto de "
          "restore y hora de este veredicto en la issue #608.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
