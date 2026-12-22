"""C01 (22-12-2026): alcance aprobado de la V1.

- Las funciones aplazadas (compras y proveedores, mantención preventiva, contabilidad avanzada,
  asistente con IA) no operan: sus rutas responden 404 «función aplazada» y GET /sesion las informa.
  Lo que sigue en la V1 (productos y stock, crédito a empresas, reportes tributarios, caja) no cambia.
- La V1 no admite cama adicional: se rechaza al reservar y al consultar, y la política la deja apagada.
"""
import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

from servicio import alcance, politicas, seguridad
from servicio.aplicacion import crear_app
from servicio.configuracion import Configuracion, cargar_desde_entorno
from servicio.tests.aislamiento import exigir_base_libre

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test"
)
EMPRESA = "EMP-SINTETICA-001"
ADMIN = ("admin", "clave-admin-sintetica")
TODAS = frozenset(alcance.FUNCIONES_APLAZADAS)


def iso(dias: int) -> str:
    return (date.today() + timedelta(days=dias)).isoformat()


def configuracion(aplazadas=TODAS) -> Configuracion:
    return Configuracion(
        host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
        origen_front=None, admin_usuario=ADMIN[0], admin_clave=ADMIN[1], funciones_aplazadas=aplazadas,
    )


class AlcanceUnidadTest(unittest.TestCase):
    def test_sin_variable_se_aplazan_las_cuatro(self):
        self.assertEqual(alcance.aplazadas_desde_entorno(None), TODAS)
        self.assertEqual(alcance.aplazadas_desde_entorno(""), TODAS)
        self.assertEqual(TODAS, {"compras", "mantencion", "contabilidad_avanzada", "asistente_ia"})

    def test_reactivar_una_o_todas(self):
        self.assertEqual(alcance.aplazadas_desde_entorno("compras, asistente_ia"), {"mantencion", "contabilidad_avanzada"})
        self.assertEqual(alcance.aplazadas_desde_entorno("todas"), frozenset())

    def test_nombre_desconocido_no_arranca(self):
        with self.assertRaises(ValueError):
            alcance.aplazadas_desde_entorno("compra")

    def test_el_arranque_real_aplaza_por_defecto(self):
        with patch.dict(os.environ, {"DATABASE_URL": URL_TEST}, clear=False):
            os.environ.pop("FUNCIONES_REACTIVADAS", None)
            self.assertEqual(cargar_desde_entorno().funciones_aplazadas, TODAS)
        with patch.dict(os.environ, {"FUNCIONES_REACTIVADAS": "todas"}):
            self.assertEqual(cargar_desde_entorno().funciones_aplazadas, frozenset())

    def test_rutas_aplazadas_y_rutas_que_siguen(self):
        aplazada = {
            "/hotel/productos/documentos/DOC-1/confirmacion": "compras",
            "/hotel/productos/cuentas-por-pagar": "compras",
            "/hotel/activos": "mantencion",
            "/hotel/mantenciones/PLAN-1/realizada": "mantencion",
            "/hotel/contabilidad/cierre-mensual": "contabilidad_avanzada",
            "/hotel/contabilidad/cartolas/vista-previa": "contabilidad_avanzada",
            "/hotel/agente/consultas": "asistente_ia",
            "/publico/asistente": "asistente_ia",
        }
        for ruta, funcion in aplazada.items():
            self.assertEqual(alcance.funcion_de_ruta(ruta, TODAS), funcion, ruta)
        for ruta in (
            "/hotel/productos", "/hotel/productos/importacion", "/core/stock/reposicion",
            "/hotel/contabilidad/tributario", "/hotel/contabilidad/cuentas-por-cobrar",
            "/hotel/contabilidad/cuadratura-diaria", "/hotel/contabilidad/movimientos",
            "/hotel/caja/cierres", "/hotel/activosx", "/hotel/reservas",
        ):
            self.assertIsNone(alcance.funcion_de_ruta(ruta, TODAS), ruta)
        self.assertIsNone(alcance.funcion_de_ruta("/hotel/activos", frozenset()))

    def test_cada_prefijo_corresponde_a_rutas_reales(self):
        # Un prefijo mal escrito dejaría la función encendida sin que nadie lo note.
        rutas = list(crear_app(configuracion=configuracion(frozenset())).openapi()["paths"])
        for funcion, (_, prefijos) in alcance.FUNCIONES_APLAZADAS.items():
            for prefijo in prefijos:
                self.assertTrue(any(r == prefijo or r.startswith(prefijo + "/") for r in rutas), f"{funcion}: {prefijo}")

    def test_politica_sin_cama_adicional_aunque_el_cuerpo_la_pida(self):
        cuerpo = politicas.inicial()
        cuerpo["ninos_cama"]["cama_adicional_permitida"] = True
        cuerpo["ninos_cama"]["recargo_cama_adicional"] = {"modo": "monto_clp", "valor": 15000, "por": "noche"}
        normal = politicas.validar_cuerpo(cuerpo)
        self.assertIs(normal["ninos_cama"]["cama_adicional_permitida"], False)
        self.assertIsNone(normal["ninos_cama"]["recargo_cama_adicional"])


class AlcanceHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        crear_app(configuracion=configuracion())  # aplica las migraciones en una base recién creada

    def setUp(self):
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            seguridad.asegurar_admin_inicial(conexion, EMPRESA, ADMIN[0], ADMIN[1])
        self._n = 0

    def tearDown(self):
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)

    def cliente(self, aplazadas=TODAS) -> TestClient:
        cliente = TestClient(crear_app(configuracion=configuracion(aplazadas)))
        r = cliente.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]})
        self.assertEqual(r.status_code, 200, r.text)
        return cliente

    def clave(self):
        self._n += 1
        return {"Idempotency-Key": f"alc-{self._n}-xxxxxxxx"}

    def test_las_aplazadas_no_operan_y_la_sesion_las_informa(self):
        c = self.cliente()
        self.assertEqual(c.get("/sesion").json()["funciones_aplazadas"], sorted(TODAS))
        for metodo, ruta in (
            ("get", "/hotel/activos"),
            ("get", "/hotel/mantenciones"),
            ("get", "/hotel/productos/documentos"),
            ("get", "/hotel/contabilidad/cierre-mensual?anio=2026&mes=12"),
            ("get", "/hotel/contabilidad/cartolas?periodo=2026-12"),
            ("get", "/hotel/agente/consultas"),
        ):
            r = getattr(c, metodo)(ruta)
            self.assertEqual(r.status_code, 404, ruta)
            self.assertIn("función aplazada en la V1", r.json()["detail"])
            self.assertIn(r.json()["funcion"], TODAS)
        r = c.post("/hotel/activos", json={"habitacion_id": "HAB-01", "nombre": "Termo", "categoria": "otro"}, headers=self.clave())
        self.assertEqual(r.status_code, 404)
        r = TestClient(c.app).post("/publico/asistente", json={"pregunta": "¿A qué hora es el desayuno?"})
        self.assertEqual(r.status_code, 404)

    def test_lo_que_sigue_en_la_v1_responde(self):
        c = self.cliente()
        for ruta in (
            "/hotel/productos",
            "/hotel/contabilidad/tributario?anio=2026&mes=12",
            "/hotel/contabilidad/cuentas-por-cobrar",
            f"/hotel/contabilidad/cuadratura-diaria?fecha={iso(0)}",
        ):
            self.assertEqual(c.get(ruta).status_code, 200, ruta)

    def test_el_aviso_de_aplazada_lleva_cabeceras_cors(self):
        # Sin ellas el navegador muestra un error de CORS en vez del aviso.
        config = configuracion()
        config = Configuracion(**{**config.__dict__, "origen_front": "http://127.0.0.1:3000"})
        r = TestClient(crear_app(configuracion=config)).get("/hotel/mantenciones", headers={"Origin": "http://127.0.0.1:3000"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://127.0.0.1:3000")

    def test_reactivadas_vuelven_a_operar(self):
        c = self.cliente(frozenset())
        self.assertEqual(c.get("/sesion").json()["funciones_aplazadas"], [])
        self.assertEqual(c.get("/hotel/activos").status_code, 200)

    def test_cama_adicional_rechazada_al_reservar_y_consultar(self):
        c = self.cliente()
        cuerpo = {"habitacion_id": "HAB-01", "inicio": iso(5), "fin": iso(6), "huesped": {"nombre": "Sintético"},
                  "cama_adicional": True}
        r = c.post("/hotel/reservas", json=cuerpo, headers=self.clave())
        self.assertEqual(r.status_code, 422)
        self.assertIn("cama adicional", r.text)
        for ruta in (f"/hotel/oferta?inicio={iso(5)}&fin={iso(6)}&personas=2&cama_adicional=true",
                     f"/publico/disponibilidad?inicio={iso(5)}&fin={iso(6)}&personas=2&cama_adicional=true"):
            r = c.get(ruta)
            self.assertEqual(r.status_code, 422, ruta)
            self.assertIn("cama adicional", r.json()["detail"])
        r = c.post("/hotel/politicas/simulacion", json={"inicio": iso(5), "fin": iso(6), "cama_adicional": True})
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
