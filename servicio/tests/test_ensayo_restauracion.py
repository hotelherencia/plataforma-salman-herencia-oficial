"""El verificador de restauración cubre todas las tablas y detecta datos rotos (OPS-A01, #608)."""
import os
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg

from servicio import migracion

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test_restauracion")
RAIZ = Path(__file__).resolve().parents[2]


class EnsayoRestauracionTest(unittest.TestCase):
    def setUp(self):
        # Base propia y efímera: la copia «restaurada» se daña a propósito.
        self.nombre = f"zz_restaurada_{uuid.uuid4().hex[:8]}"
        self.url = urlunsplit(urlsplit(URL_TEST)._replace(path=f"/{self.nombre}"))
        with psycopg.connect(URL_TEST, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {self.nombre}")
        self.addCleanup(self._borrar)
        migracion.aplicar_migraciones(self.url)
        with psycopg.connect(self.url) as c:
            c.execute("INSERT INTO usuarios (id, nombre, clave_hash, rol, empresa_id, activo) "
                      "VALUES ('USR-R', 'restaurada', 'x', 'recepcion', 'EMP-R', true)")
            c.execute("INSERT INTO auditoria (id, actor, accion, recurso, resultado) VALUES ('AUD-R', 'x', 'x', 'x', 'x')")
            c.execute("INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad) VALUES ('HAB-R', 'EST-1', 'doble', 2)")
            c.execute("INSERT INTO incidencias (id, habitacion_id, descripcion, creada_por) VALUES ('INC-R', 'HAB-R', 'llave', 'x')")
            c.commit()

    def _borrar(self):
        with psycopg.connect(URL_TEST, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {self.nombre}")

    def _verificar(self):
        return subprocess.run([sys.executable, str(RAIZ / "scripts" / "ensayo_restauracion.py"), self.url],
                              capture_output=True, text=True, encoding="utf-8", timeout=60,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def test_copia_integra_es_operable_y_revisa_todas_las_tablas(self):
        r = self._verificar()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with psycopg.connect(self.url) as c:
            tablas = [f[0] for f in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()]
        self.assertGreater(len(tablas), 80)
        for tabla in tablas:
            self.assertIn(f" {tabla} ", r.stdout)

    def test_falta_una_tabla(self):
        with psycopg.connect(self.url) as c:
            c.execute("DROP TABLE cxc_abonos")
            c.commit()
        r = self._verificar()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("faltan: cxc_abonos", r.stdout)

    def test_registro_huerfano(self):
        with psycopg.connect(self.url) as c:
            c.execute("ALTER TABLE incidencias DROP CONSTRAINT incidencias_habitacion_id_fkey")
            c.execute("DELETE FROM habitaciones WHERE id = 'HAB-R'")
            # Como queda una restauración que cargó los datos sin validarlos.
            c.execute("ALTER TABLE incidencias ADD CONSTRAINT incidencias_habitacion_id_fkey "
                      "FOREIGN KEY (habitacion_id) REFERENCES habitaciones(id) NOT VALID")
            c.commit()
        r = self._verificar()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("incidencias→habitaciones", r.stdout)


if __name__ == "__main__":
    unittest.main()
