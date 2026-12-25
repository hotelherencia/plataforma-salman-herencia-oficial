"""Agencia externa (Booking, Airbnb): la reserva queda con el monto que cobró el sitio (alcance V1)."""
import os
import unittest
from datetime import date, time, timedelta

import psycopg
from fastapi.testclient import TestClient

from servicio import migracion, seguridad
from servicio.aplicacion import crear_app
from servicio.configuracion import Configuracion
from servicio.tests.reloj import a_las

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test_agencia")
HOY = date.today()


class MontoAgenciaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        migracion.aplicar_migraciones(URL_TEST)
        cls.app = crear_app(configuracion=Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, admin_usuario="admin_ag", admin_clave="Clave123!"))
        cls.cm = TestClient(cls.app)
        cls.cm.__enter__()
        cls._n = 0

    @classmethod
    def tearDownClass(cls):
        cls.cm.__exit__(None, None, None)

    def setUp(self):
        h = seguridad.hashear_clave("Clave123!")
        with psycopg.connect(URL_TEST) as c:
            c.execute(
                "TRUNCATE correos_automaticos, mensajes_huesped_envios, reserva_huespedes, huespedes, clientes, "
                "reasignaciones, liquidaciones, pagos, cargos, reserva_noches, reservas, reservas_grupo, solicitudes, "
                "tarifas, excepciones_precio, habitaciones, politicas_hotel, claves_idempotencia, auditoria, sesiones, "
                "usuarios CASCADE")
            c.execute("INSERT INTO usuarios (id, nombre, clave_hash, rol, empresa_id, activo) VALUES "
                      "('USR-AG-RECEP', 'recep_ag', %s, 'recepcion', 'EMP-SINTETICA-001', true)", (h,))
            for n in (1, 2):
                c.execute("INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad, estado_operativo, "
                          "estado_preparacion, en_inventario) VALUES (%s, 'EST-1', 'doble', 3, 'disponible', "
                          "'limpia', true)", (f"HAB-AG{n}",))
                c.execute("INSERT INTO excepciones_precio (id, habitacion_id, fecha_desde, fecha_hasta, precio_clp, "
                          "motivo, activa) VALUES (%s, %s, %s, %s, 55000, 'base', true)",
                          (f"EXC-AG{n}", f"HAB-AG{n}", HOY, HOY + timedelta(days=60)))
            c.commit()
        self.recep = TestClient(self.app)
        self.assertEqual(
            self.recep.post("/sesion", json={"usuario": "recep_ag", "clave": "Clave123!"}).status_code, 200)

    def _h(self):
        type(self)._n += 1
        return {"Idempotency-Key": f"agencia-{self._n}-xxxxxxxxxxxx"}

    def _cuerpo(self, desde=3, noches=2, personas=2, **extra):
        return {"habitacion_id": "HAB-AG1", "inicio": str(HOY + timedelta(days=desde)),
                "fin": str(HOY + timedelta(days=desde + noches)), "canal": "ota", "personas": personas,
                "huesped": {"nombre": "Ana Prueba", "documento": "12.345.678-5", "documento_tipo": "rut"}, **extra}

    def _reservar(self, estado=201, **extra):
        r = self.recep.post("/hotel/reservas", headers=self._h(), json=self._cuerpo(**extra))
        self.assertEqual(r.status_code, estado, r.text)
        return r.json()

    def test_la_reserva_queda_con_el_monto_del_sitio_y_guarda_la_tarifa_del_hotel(self):
        creada = self._reservar(monto_agencia_clp=120_000)
        self.assertEqual((creada["total_lista_clp"], creada["diferencia_agencia_clp"]), (110_000, 10_000))
        ficha = self.recep.get(f"/hotel/reservas/{creada['reserva_id']}").json()
        self.assertEqual(ficha["total_aceptado_clp"], 120_000)
        self.assertEqual((ficha["monto_agencia_clp"], ficha["total_lista_clp"]), (120_000, 110_000))
        self.assertIsNone(ficha.get("diferencia_convenio_clp"))
        with psycopg.connect(URL_TEST) as c:
            detalle = c.execute("SELECT actor, resultado FROM auditoria WHERE accion = 'reserva-monto-agencia'").fetchone()
        self.assertEqual(detalle[0], "recep_ag")
        self.assertIn("120000", detalle[1])

    def test_el_reparto_por_noche_no_pierde_pesos(self):
        rid = self._reservar(noches=3, monto_agencia_clp=100_000)["reserva_id"]
        with psycopg.connect(URL_TEST) as c:
            noches = [f[0] for f in c.execute(
                "SELECT precio_clp FROM reserva_noches WHERE reserva_id = %s ORDER BY noche", (rid,))]
        self.assertEqual(noches, [33_334, 33_333, 33_333])

    @a_las(HOY, time(23, 0))
    def test_la_cuenta_al_llegar_suma_exactamente_el_monto_del_sitio(self):
        rid = self._reservar(desde=0, noches=3, personas=1, monto_agencia_clp=100_000)["reserva_id"]
        r = self.recep.post(f"/hotel/reservas/{rid}/entrada", headers=self._h(), json={})
        self.assertLess(r.status_code, 300, r.text)
        with psycopg.connect(URL_TEST) as c:
            total = c.execute("SELECT SUM(CASE WHEN tipo = 'reverso' THEN -monto_clp ELSE monto_clp END) "
                              "FROM cargos WHERE reserva_id = %s", (rid,)).fetchone()[0]
        self.assertEqual(total, 100_000)

    def test_el_monto_es_obligatorio_en_agencia_y_no_va_en_los_demas_canales(self):
        self._reservar(estado=422)
        self._reservar(estado=422, canal="recepcion", monto_agencia_clp=120_000)
        self._reservar(estado=422, monto_agencia_clp=0)
        self._reservar(estado=422, monto_agencia_clp=120_000, personas=1, upgrade_a_single=True)

    def test_las_reservas_de_siempre_no_cambian(self):
        rid = self._reservar(canal="recepcion")["reserva_id"]
        ficha = self.recep.get(f"/hotel/reservas/{rid}").json()
        self.assertEqual(ficha["total_aceptado_clp"], 110_000)
        self.assertIsNone(ficha["monto_agencia_clp"])
        self.assertIsNone(ficha["total_lista_clp"])

    def test_un_grupo_lleva_un_monto_por_habitacion(self):
        def cuerpo(*montos):
            return {"titular": {"nombre": "Ana Prueba", "documento": "12.345.678-5", "documento_tipo": "rut"},
                    "canal": "ota", "habitaciones": [
                        {"habitacion_id": f"HAB-AG{i}", "inicio": str(HOY + timedelta(days=3)),
                         "fin": str(HOY + timedelta(days=5)), "adultos": 2, "titular_aloja": i == 1,
                         **({"monto_agencia_clp": m} if m else {})} for i, m in enumerate(montos, 1)]}
        falta = self.recep.post("/hotel/grupos", headers=self._h(), json=cuerpo(120_000, None))
        self.assertEqual(falta.status_code, 422, falta.text)
        r = self.recep.post("/hotel/grupos", headers=self._h(), json=cuerpo(120_000, 90_000))
        self.assertEqual(r.status_code, 201, r.text)
        grupo = self.recep.get(f"/hotel/grupos/{r.json()['grupo_id']}").json()
        self.assertEqual([h["monto_agencia_clp"] for h in grupo["reservas"]], [120_000, 90_000])
        self.assertEqual(grupo["resumen"]["total_aceptado_clp"], 210_000)

        # Otra habitación del mismo grupo también exige su monto.
        otra = {"habitacion_id": "HAB-AG1", "inicio": str(HOY + timedelta(days=8)),
                "fin": str(HOY + timedelta(days=9)), "adultos": 1}
        ruta = f"/hotel/grupos/{r.json()['grupo_id']}/reservas"
        sin_monto = self.recep.post(ruta, headers=self._h(), json=otra)
        self.assertEqual(sin_monto.status_code, 409, sin_monto.text)
        self.assertIn("monto que cobró el sitio", sin_monto.json()["detail"])
        con_monto = self.recep.post(ruta, headers=self._h(), json={**otra, "monto_agencia_clp": 50_000})
        self.assertLess(con_monto.status_code, 300, con_monto.text)


if __name__ == "__main__":
    unittest.main()
