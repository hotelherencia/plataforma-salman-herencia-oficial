"""Migración 0079: «Matrimonial + 1» pasa a $65.000, sin tocar la capacidad ni lo ya reservado."""
import os
import unittest

import psycopg

from servicio import migracion

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test"
)
SQL = (migracion.DIRECTORIO_MIGRACIONES / "0079_precio_matrimonial_mas_uno.sql").read_text(encoding="utf-8")


class Migracion0079Test(unittest.TestCase):
    """Todo corre en una transacción que se revierte: no deja datos para otras pruebas."""

    def setUp(self):
        migracion.aplicar_migraciones(URL_TEST)
        self.con = psycopg.connect(URL_TEST)
        self.addCleanup(self.con.close)
        self.addCleanup(self.con.rollback)
        for hid, tipo, propio in (("HAB-M79-A", "matrimonial_mas_1", None),
                                  ("HAB-M79-B", "matrimonial_mas_1", 70000), ("HAB-M79-C", "triple", None)):
            self.con.execute(
                "INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad, precio_propio_clp) "
                "VALUES (%s, 'EST-SINT-001', %s, 3, %s)", (hid, tipo, propio))
        self.precio_base(55000)
        self.con.execute(
            "INSERT INTO reservas (id, empresa_id, habitacion_id, inicio, fin, huesped_nombre, "
            "tarifa_noche_aceptada_clp, estado) VALUES "
            "('RSV-M79', 'EMP-SINTETICA-001', 'HAB-M79-A', '2027-03-01', '2027-03-02', 'Prueba', 55000, 'confirmada')")
        self.con.execute(
            "INSERT INTO reserva_noches (reserva_id, noche, precio_clp, origen) "
            "VALUES ('RSV-M79', '2027-03-01', 55000, 'tipo')")

    def precio_base(self, precio):
        self.con.execute("UPDATE tipos_habitacion SET capacidad_base = 3, precio_base_clp = %s "
                         "WHERE id = 'matrimonial_mas_1'", (precio,))

    def uno(self, sql):
        return self.con.execute(sql).fetchone()

    def test_cambia_solo_el_precio_y_repetida_no_hace_nada(self):
        self.con.execute(SQL)
        self.assertEqual(
            self.con.execute("SELECT id, capacidad, precio_propio_clp FROM habitaciones "
                             "WHERE id LIKE 'HAB-M79-%' ORDER BY id").fetchall(),
            [("HAB-M79-A", 3, None), ("HAB-M79-B", 3, 70000), ("HAB-M79-C", 3, None)])
        tipo = "SELECT capacidad_base, precio_base_clp, actualizado_en FROM tipos_habitacion WHERE id = 'matrimonial_mas_1'"
        antes = self.uno(tipo)
        self.assertEqual(antes[:2], (3, 65000))
        self.assertEqual(self.uno("SELECT tarifa_noche_aceptada_clp FROM reservas WHERE id = 'RSV-M79'"), (55000,))
        self.assertEqual(self.uno("SELECT precio_clp FROM reserva_noches WHERE reserva_id = 'RSV-M79'"), (55000,))
        auditorias = "SELECT count(*) FROM auditoria WHERE actor = 'migracion_0079'"
        registradas = self.uno(auditorias)
        self.con.execute(SQL)
        self.assertEqual(self.uno(tipo), antes)
        self.assertEqual(self.uno(auditorias), registradas)

    def test_tipo_sin_precio_sigue_sin_precio(self):
        self.precio_base(None)
        self.con.execute(SQL)
        self.assertEqual(
            self.uno("SELECT capacidad_base, precio_base_clp FROM tipos_habitacion WHERE id = 'matrimonial_mas_1'"),
            (3, None))


if __name__ == "__main__":
    unittest.main()
