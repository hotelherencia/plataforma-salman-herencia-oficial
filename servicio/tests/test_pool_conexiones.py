"""Pool de conexiones de las rutas (`rutas.comun.conexion`).

El arranque real presta conexiones de un pool en vez de abrir una por
petición. Estas pruebas fijan que el comportamiento transaccional no cambia
(commit al terminar bien, rollback al fallar), que las conexiones se
reutilizan, que el pool agotado responde 503 y que el apagado lo cierra.
"""
import os
import threading
import unittest
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

from servicio import aplicacion as aplicacion_modulo
from servicio import seguridad
from servicio.aplicacion import crear_app
from servicio.configuracion import Configuracion, cargar_desde_entorno
from servicio.rutas import comun
from servicio.tests.aislamiento import exigir_base_libre

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test"
)
EMPRESA = "EMP-SINTETICA-001"
ADMIN = ("admin", "clave-admin-sintetica")


class _Peticion:
    """Lo único que `comun.conexion` lee de la petición: `app.state`."""

    def __init__(self, app):
        self.app = app


class PoolDeConexionesTest(unittest.TestCase):
    def setUp(self):
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            conexion.execute("TRUNCATE sesiones, usuarios RESTART IDENTITY CASCADE")
            seguridad.asegurar_admin_inicial(conexion, EMPRESA, ADMIN[0], ADMIN[1])
            conexion.execute("CREATE TABLE IF NOT EXISTS prueba_pool (n int)")
            conexion.execute("TRUNCATE prueba_pool")
            conexion.commit()
        self.config = Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, admin_usuario=ADMIN[0], admin_clave=ADMIN[1], pool_max=2,
        )
        self.app = crear_app(configuracion=self.config)
        self.pool = self.app.state.pool

    def tearDown(self):
        # Cerrar siempre: las conexiones inactivas del pool harían fallar el
        # guard `exigir_base_libre` de las pruebas que vienen después.
        self.pool.close()
        with psycopg.connect(URL_TEST) as conexion:
            conexion.execute("DROP TABLE IF EXISTS prueba_pool")

    def test_sin_pool_max_las_apps_de_prueba_no_abren_pool(self):
        config = Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, admin_usuario=ADMIN[0], admin_clave=ADMIN[1],
        )
        app = crear_app(configuracion=config)
        self.assertIsNone(getattr(app.state, "pool", None))

    def test_muchas_peticiones_reutilizan_las_mismas_conexiones(self):
        cliente = TestClient(self.app)
        self.assertEqual(cliente.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]}).status_code, 200)
        for _ in range(20):
            self.assertEqual(cliente.get("/sesion").status_code, 200)
        estadisticas = self.pool.get_stats()
        self.assertLessEqual(estadisticas["pool_size"], 2)
        self.assertGreaterEqual(estadisticas["requests_num"], 21)

    def test_la_sesion_creada_con_una_conexion_se_ve_desde_otra(self):
        # El login hace commit al devolver la conexión: la sesión existe
        # para cualquier otra conexión, no solo para la que la creó.
        cliente = TestClient(self.app)
        cliente.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]})
        with psycopg.connect(URL_TEST) as conexion:
            (n,) = conexion.execute("SELECT count(*) FROM sesiones").fetchone()
        self.assertEqual(n, 1)

    def test_si_la_ruta_falla_se_hace_rollback(self):
        dependencia = comun.conexion(_Peticion(self.app))
        conexion = next(dependencia)
        conexion.execute("INSERT INTO prueba_pool VALUES (1)")
        with self.assertRaises(RuntimeError):
            dependencia.throw(RuntimeError("la ruta falló"))
        with psycopg.connect(URL_TEST) as otra:
            (n,) = otra.execute("SELECT count(*) FROM prueba_pool").fetchone()
        self.assertEqual(n, 0)

    def test_si_la_ruta_termina_bien_se_hace_commit(self):
        dependencia = comun.conexion(_Peticion(self.app))
        conexion = next(dependencia)
        conexion.execute("INSERT INTO prueba_pool VALUES (1)")
        with self.assertRaises(StopIteration):
            next(dependencia)
        with psycopg.connect(URL_TEST) as otra:
            (n,) = otra.execute("SELECT count(*) FROM prueba_pool").fetchone()
        self.assertEqual(n, 1)

    def test_la_conexion_vuelve_limpia_tras_un_error_sql(self):
        dependencia = comun.conexion(_Peticion(self.app))
        conexion = next(dependencia)
        with self.assertRaises(psycopg.errors.UndefinedTable):
            conexion.execute("SELECT * FROM tabla_que_no_existe")
        with self.assertRaises(psycopg.errors.UndefinedTable):
            dependencia.throw(psycopg.errors.UndefinedTable("tabla_que_no_existe"))
        # La siguiente petición no hereda la transacción abortada.
        siguiente = comun.conexion(_Peticion(self.app))
        self.assertEqual(next(siguiente).execute("SELECT 1").fetchone(), (1,))
        with self.assertRaises(StopIteration):
            next(siguiente)

    def test_pool_agotado_responde_503_y_no_cuelga(self):
        self.pool.close()
        self.pool = aplicacion_modulo._abrir_pool(URL_TEST, maximo=1, timeout=0.5)
        self.app.state.pool = self.pool
        cliente = TestClient(self.app)
        ocupada = comun.conexion(_Peticion(self.app))
        next(ocupada)  # la única conexión queda prestada
        try:
            respuesta = cliente.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]})
            self.assertEqual(respuesta.status_code, 503)
            self.assertIn("ocupada", respuesta.json()["detail"])
        finally:
            with self.assertRaises(StopIteration):
                next(ocupada)

    def test_peticiones_concurrentes_no_pasan_del_maximo(self):
        errores = []

        def usar():
            try:
                dependencia = comun.conexion(_Peticion(self.app))
                next(dependencia).execute("SELECT pg_sleep(0.05)")
                next(dependencia, None)
            except Exception as error:  # noqa: BLE001 - se informa abajo
                errores.append(error)

        hilos = [threading.Thread(target=usar) for _ in range(8)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join()
        self.assertEqual(errores, [])
        self.assertLessEqual(self.pool.get_stats()["pool_size"], 2)

    def test_el_apagado_cierra_el_pool(self):
        with TestClient(self.app):
            self.assertFalse(self.pool.closed)
        self.assertTrue(self.pool.closed)

    def test_se_recupera_si_la_base_corta_las_conexiones(self):
        cliente = TestClient(self.app)
        self.assertEqual(cliente.get("/sesion").status_code, 401)
        with psycopg.connect(URL_TEST, autocommit=True) as c:  # como un reinicio de PostgreSQL
            c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                      "WHERE datname = current_database() AND pid <> pg_backend_pid()")
        for _ in range(3):
            cliente.cookies.set("sid", "inexistente")
            self.assertLess(cliente.get("/sesion").status_code, 500)

    def test_el_apagado_por_error_tambien_cierra_el_pool(self):
        with self.assertRaises(RuntimeError):
            with TestClient(self.app):
                raise RuntimeError("falla ajena")
        self.assertTrue(self.app.state.pool.closed)


class ConfiguracionDelPoolTest(unittest.TestCase):
    def test_el_arranque_real_usa_pool_de_10_por_defecto(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DB_POOL_MAX", None)
            os.environ.pop("VERCEL", None)
            self.assertEqual(cargar_desde_entorno().pool_max, 10)

    def test_DB_POOL_MAX_lo_ajusta_y_0_lo_apaga(self):
        with patch.dict(os.environ, {"DB_POOL_MAX": "4"}):
            os.environ.pop("VERCEL", None)
            self.assertEqual(cargar_desde_entorno().pool_max, 4)
        with patch.dict(os.environ, {"DB_POOL_MAX": "0"}):
            self.assertEqual(cargar_desde_entorno().pool_max, 0)

    def test_en_vercel_no_hay_pool(self):
        with patch.dict(os.environ, {"VERCEL": "1", "DB_POOL_MAX": "10"}):
            self.assertEqual(cargar_desde_entorno().pool_max, 0)


if __name__ == "__main__":
    unittest.main()
