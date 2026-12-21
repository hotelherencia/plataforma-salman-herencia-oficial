"""Canal público (V1-ISSUE-22 y V1-ISSUE-24, spec-api-v1 «Canal público»).

Sin sesión: disponibilidad con la misma regla de la oferta interna y
solicitud persistida (recibida/landing) con idempotencia propia, freno por
IP y CORS del origen de la landing solo en /publico/*. Conversión interna
trazable por recepción o administrador. Datos 100 % sintéticos; la regresión
se corre con base dedicada (exigir_base_libre).
"""
import hashlib
import json
import os
import unittest
import uuid
from datetime import date, timedelta

import psycopg
from fastapi.testclient import TestClient

from servicio import seguridad
from servicio.tests.aislamiento import exigir_base_libre
from servicio.aplicacion import crear_app
from servicio.configuracion import Configuracion
from servicio.reservas import ESTABLECIMIENTO_SINTETICO

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test"
)
EMPRESA = "EMP-SINTETICA-001"
OTRA_EMPRESA = "EMP-OTRA-001"
ADMIN = ("admin", "clave-admin-sintetica")
LANDING = "https://landing.test"
HOY = date.today()
MANANA = HOY + timedelta(days=1)
EN_3 = HOY + timedelta(days=3)


class CanalPublicoBaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front="http://localhost:3000", origen_landing=LANDING,
            admin_usuario=ADMIN[0], admin_clave=ADMIN[1],
        )
        cls.app = crear_app(configuracion=cls.config)

    def setUp(self):
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            conexion.execute(
                "TRUNCATE auditoria, claves_idempotencia, liquidaciones, efectos_nucleo, pagos, cargos, "
                "solicitudes, reservas, tarifas, tareas_operativas, sesiones, usuarios, habitaciones, "
                "freno_solicitudes_eventos RESTART IDENTITY CASCADE"
            )
            seguridad.asegurar_admin_inicial(conexion, EMPRESA, ADMIN[0], ADMIN[1])
            from servicio.reservas import sembrar_habitaciones

            sembrar_habitaciones(conexion)
            conexion.execute(
                "INSERT INTO excepciones_precio (id, habitacion_id, fecha_desde, fecha_hasta, precio_clp) "
                "VALUES ('TAR-FIJA', 'HAB-SINT-101', '2026-01-01', '2027-12-31', 50000)"
            )
            conexion.commit()
        self.app.state.freno_logins = seguridad.FrenoDeLogins()
        self.app.state.freno_solicitudes.max_por_minuto = 1000  # el freno se ejercita aparte
        # #348: el tope por cliente se ejercita en test_tope_cliente.py.
        with psycopg.connect(URL_TEST) as conexion:
            conexion.execute("DELETE FROM ajustes")
            conexion.execute(
                "INSERT INTO ajustes (empresa_id, clave, valor, actualizado_por) VALUES "
                "(%s, 'tope_solicitudes_cliente', '{\"activo\": false}', 'pruebas')", (EMPRESA,))
            conexion.commit()
        self.cliente = TestClient(self.app)
        self.assertEqual(self.cliente.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]}).status_code, 200)
        self.anonima = TestClient(self.app)

    def clave(self):
        return f"pub-{uuid.uuid4().hex[:10]}"

    def login(self, nombre, clave):
        cliente = TestClient(self.app)
        respuesta = cliente.post("/sesion", json={"usuario": nombre, "clave": clave})
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        return cliente

    def crear_usuario(self, nombre, rol, clave="clave-usuario-1"):
        respuesta = self.cliente.post(
            "/usuarios", json={"nombre": nombre, "rol": rol, "clave": clave},
            headers={"Idempotency-Key": self.clave()},
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.text)

    def select(self, sql, parametros=()):
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            return conexion.execute(sql, parametros).fetchall()

    def cuerpo_solicitud(self, tipo="doble", inicio=str(MANANA), fin=str(EN_3), personas=2, habitacion=None):
        # #346: la solicitud es por tipo; `habitacion` ejercita la compatibilidad
        # con el front anterior (habitacion_id que se traduce a su tipo).
        destino = {"habitacion_id": habitacion} if habitacion else {"tipo": tipo}
        return {
            **destino, "inicio": inicio, "fin": fin, "personas": personas,
            "huesped_nombre": "Visitante Sintético", "huesped_contacto": "visitante@example.test · Doc: 12.345.678-5",
        }

    def tarifa_102(self):
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            conexion.execute(
                "INSERT INTO excepciones_precio (id, habitacion_id, fecha_desde, fecha_hasta, precio_clp) "
                "VALUES ('TAR-102', 'HAB-SINT-102', '2026-01-01', '2027-12-31', 60000)"
            )
            conexion.commit()

    def crear_solicitud(self, **kwargs):
        clave = kwargs.pop("clave", self.clave())
        respuesta = self.anonima.post(
            "/publico/solicitudes", json=self.cuerpo_solicitud(**kwargs),
            headers={"Idempotency-Key": clave},
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        return respuesta.json()["solicitud_id"]


class DisponibilidadPublicaTest(CanalPublicoBaseTest):
    def test_cp01_disponibilidad_sin_sesion_200_sin_datos_personales(self):
        respuesta = self.anonima.get(
            "/publico/disponibilidad", params={"inicio": str(MANANA), "fin": str(EN_3), "personas": 2}
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        cuerpo = respuesta.json()
        # #346 (criterio 3): el visitante ve tipo y precio, nunca el número.
        self.assertTrue(cuerpo["oferta"])
        self.assertTrue(all("habitacion_id" not in i and i["tipo"] for i in cuerpo["oferta"]))
        self.assertNotIn("HAB-SINT", json.dumps(cuerpo))
        self.assertIn("tarifa_noche_clp", cuerpo["oferta"][0])
        self.assertNotIn("huesped", json.dumps(cuerpo).lower())

    def test_cp01b_rechaza_parametros_ajenos_y_fechas_mal_formadas(self):
        base = {"inicio": str(MANANA), "fin": str(EN_3), "personas": 2}
        ajeno = self.anonima.get("/publico/disponibilidad", params={**base, "correo": "a@b.test"})
        self.assertEqual(ajeno.status_code, 422, ajeno.text)
        mala = self.anonima.get("/publico/disponibilidad", params={**base, "inicio": "09-11-2026"})
        self.assertEqual(mala.status_code, 422, mala.text)

    def test_cp02_disponibilidad_valida_fechas_y_personas(self):
        for params in (
            {"inicio": str(EN_3), "fin": str(MANANA), "personas": 2},      # fin <= inicio
            {"inicio": str(HOY - timedelta(days=2)), "fin": str(MANANA), "personas": 2},  # pasado
            {"inicio": str(MANANA), "fin": str(MANANA + timedelta(days=31)), "personas": 2},  # >30 noches
            {"inicio": str(MANANA), "fin": str(EN_3), "personas": 0},
            {"inicio": str(MANANA), "fin": str(EN_3), "personas": 31},
        ):
            with self.subTest(params=params):
                respuesta = self.anonima.get("/publico/disponibilidad", params=params)
                self.assertIn(respuesta.status_code, (400, 422), respuesta.text)

    def test_cp03_disponibilidad_respeta_misma_regla_de_oferta(self):
        # mantenimiento en el rango excluye la unidad (idéntico a /hotel/oferta; #349)
        params = {"inicio": str(MANANA), "fin": str(EN_3), "personas": 2}
        antes = len(self.anonima.get("/publico/disponibilidad", params=params).json()["oferta"])
        self.assertEqual(self.cliente.post(
            "/hotel/habitaciones/HAB-SINT-101/mantenimiento",
            json={"abierto": True, "desde": str(MANANA), "hasta": str(EN_3)},
            headers={"Idempotency-Key": self.clave()}).status_code, 200)
        respuesta = self.anonima.get(
            "/publico/disponibilidad", params={"inicio": str(MANANA), "fin": str(EN_3), "personas": 2}
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        self.assertEqual(len(respuesta.json()["oferta"]), antes - 1)
        interna = self.cliente.get("/hotel/oferta", params=params).json()["oferta"]
        self.assertNotIn("HAB-SINT-101", {i["habitacion_id"] for i in interna})

    def test_cp04_rutas_internas_siguen_pidiendo_sesion(self):
        respuesta = self.anonima.get(
            "/hotel/oferta", params={"inicio": str(MANANA), "fin": str(EN_3), "personas": 2}
        )
        self.assertEqual(respuesta.status_code, 401)


class CorsPublicoTest(CanalPublicoBaseTest):
    def test_cp10_preflight_landing_sin_credenciales(self):
        respuesta = self.anonima.options("/publico/disponibilidad", headers={
            "Origin": LANDING, "Access-Control-Request-Method": "GET"})
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        self.assertEqual(respuesta.headers.get("access-control-allow-origin"), LANDING)
        self.assertIsNone(respuesta.headers.get("access-control-allow-credentials"))

    def test_cp11_cors_solo_publico_y_solo_origen_landing(self):
        params = {"inicio": str(MANANA), "fin": str(EN_3), "personas": 2}
        con_origen = self.anonima.get("/publico/disponibilidad", params=params, headers={"Origin": LANDING})
        self.assertEqual(con_origen.headers.get("access-control-allow-origin"), LANDING)
        self.assertIsNone(con_origen.headers.get("access-control-allow-credentials"))
        ajeno = self.anonima.get("/publico/disponibilidad", params=params,
                                 headers={"Origin": "https://otro.example"})
        self.assertIsNone(ajeno.headers.get("access-control-allow-origin"))

    def test_cp12_origen_landing_no_entra_a_lo_interno(self):
        params = {"inicio": str(MANANA), "fin": str(EN_3), "personas": 2}
        lectura = self.anonima.get("/hotel/oferta", params=params, headers={"Origin": LANDING})
        self.assertEqual(lectura.status_code, 401)
        mutacion = self.anonima.post(
            "/hotel/reservas",
            json={"habitacion_id": "HAB-SINT-101", "inicio": str(MANANA), "fin": str(EN_3),
                  "huesped": {"nombre": "X"}},
            headers={"Origin": LANDING, "Idempotency-Key": self.clave()})
        self.assertEqual(mutacion.status_code, 403)

    def test_cp13_solicitud_con_origen_landing_permitida(self):
        respuesta = self.anonima.post(
            "/publico/solicitudes", json=self.cuerpo_solicitud(),
            headers={"Idempotency-Key": self.clave(), "Origin": LANDING})
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        self.assertEqual(respuesta.headers.get("access-control-allow-origin"), LANDING)


class SolicitudesPublicasTest(CanalPublicoBaseTest):
    def test_cp20_solicitud_crea_recibida_auditada(self):
        respuesta = self.anonima.post(
            "/publico/solicitudes", json=self.cuerpo_solicitud(),
            headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        cuerpo = respuesta.json()
        self.assertEqual(cuerpo["estado"], "recibida")
        self.assertEqual(cuerpo["origen"], "landing")
        solicitud_id = cuerpo["solicitud_id"]
        fila = self.select("SELECT estado, origen, empresa_id, huesped_nombre FROM solicitudes WHERE id=%s",
                           (solicitud_id,))
        self.assertEqual(fila[0][:4], ("recibida", "landing", EMPRESA, "Visitante Sintético"))
        auditoria = self.select("SELECT actor, accion FROM auditoria WHERE recurso=%s", (solicitud_id,))
        self.assertTrue(any(a[0] == f"publico:{solicitud_id}" for a in auditoria), auditoria)

    def test_cp21_reintento_misma_clave_mismo_cuerpo(self):
        clave = self.clave()
        cuerpo = self.cuerpo_solicitud()
        r1 = self.anonima.post("/publico/solicitudes", json=cuerpo, headers={"Idempotency-Key": clave})
        self.assertEqual(r1.status_code, 201, r1.text)
        r2 = self.anonima.post("/publico/solicitudes", json=cuerpo, headers={"Idempotency-Key": clave})
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertTrue(r2.json()["reintento"])
        self.assertEqual(r1.json()["solicitud_id"], r2.json()["solicitud_id"])
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes")[0][0], 1)

    def test_cp22_misma_clave_otro_cuerpo_409(self):
        clave = self.clave()
        r1 = self.anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                               headers={"Idempotency-Key": clave})
        self.assertEqual(r1.status_code, 201, r1.text)
        r2 = self.anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(fin=str(EN_3 + timedelta(days=1))),
                               headers={"Idempotency-Key": clave})
        self.assertEqual(r2.status_code, 409, r2.text)
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes")[0][0], 1)

    def test_cp23_sin_cupo_409_y_nada_persiste(self):
        respuesta = self.cliente.post(
            "/hotel/reservas",
            json={"habitacion_id": "HAB-SINT-101", "inicio": str(MANANA), "fin": str(EN_3),
                  "huesped": {"nombre": "Ocupante Interno"}},
            headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        respuesta = self.anonima.post(
            "/publico/solicitudes", json=self.cuerpo_solicitud(),
            headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 409, respuesta.text)
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes")[0][0], 0)

    def test_cp24_sin_tarifa_409_legible(self):
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            conexion.execute("UPDATE excepciones_precio SET fecha_hasta=%s WHERE habitacion_id='HAB-SINT-101'",
                             (HOY + timedelta(days=10),))
            conexion.commit()
        respuesta = self.anonima.post(
            "/publico/solicitudes",
            json=self.cuerpo_solicitud(inicio=str(HOY + timedelta(days=12)), fin=str(HOY + timedelta(days=14))),
            headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 409, respuesta.text)
        self.assertIn("sin tarifa vigente", respuesta.json()["detail"])
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes")[0][0], 0)

    def test_cp25_sin_clave_de_idempotencia_422(self):
        respuesta = self.anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud())
        self.assertEqual(respuesta.status_code, 422, respuesta.text)

    def test_cp26_validaciones_de_la_solicitud(self):
        casos = (
            self.cuerpo_solicitud(personas=0),
            self.cuerpo_solicitud(inicio=str(HOY - timedelta(days=1))),
            {**self.cuerpo_solicitud(), "huesped_nombre": " "},
            {**self.cuerpo_solicitud(), "huesped_contacto": ""},
        )
        for cuerpo in casos:
            with self.subTest(cuerpo=cuerpo):
                respuesta = self.anonima.post("/publico/solicitudes", json=cuerpo,
                                              headers={"Idempotency-Key": self.clave()})
                self.assertEqual(respuesta.status_code, 422, respuesta.text)

    def test_cp27_cuerpo_muy_grande_413(self):
        respuesta = self.anonima.post(
            "/publico/solicitudes", json={**self.cuerpo_solicitud(), "nota": "x" * 9000},
            headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 413, respuesta.text)

    def test_cp28_freno_de_abuso_por_ip(self):
        config = Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, origen_landing=LANDING,
            admin_usuario=ADMIN[0], admin_clave=ADMIN[1], publico_max_por_minuto=2,
        )
        app = crear_app(configuracion=config)
        app.state.freno_solicitudes.max_por_minuto = 2
        anonima = TestClient(app)
        estados = [
            anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                         headers={"Idempotency-Key": self.clave()}).status_code
            for _ in range(3)
        ]
        self.assertEqual(estados[:2], [201, 201])
        self.assertEqual(estados[2], 429)
        # OBS-01 (#414): una nueva instancia (reinicio o segunda réplica) hereda el límite en PG
        otra_app = crear_app(configuracion=config)
        otra_app.state.freno_solicitudes.max_por_minuto = 2
        otra_anonima = TestClient(otra_app)
        self.assertEqual(
            otra_anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                              headers={"Idempotency-Key": self.clave()}).status_code,
            429,
        )

    def test_cp28b_documento_obligatorio_en_solicitud_publica(self):
        """El RUT o pasaporte del titular es obligatorio (reemplaza la regla #414, que lo dejaba opcional):
        sin documento o con uno inválido → 422 y nada persiste; RUT y pasaporte válidos se guardan normalizados."""
        base = {**self.cuerpo_solicitud(), "huesped_nombre": "Visitante Documento"}
        for contacto in (
            "unico@example.test · Tel: +56 9 8765 4321",              # sin documento
            "unico@example.test · Tel: +56 9 8765 4321 · Doc: ",      # vacío
            "unico@example.test · Tel: +56 9 8765 4321 · Doc: 12.345.678-4",  # dígito verificador malo
            "unico@example.test · Tel: +56 9 8765 4321 · Doc: A1-2",  # ni RUT ni pasaporte
        ):
            r = self.anonima.post("/publico/solicitudes", json={**base, "huesped_contacto": contacto},
                                  headers={"Idempotency-Key": self.clave()})
            self.assertEqual(r.status_code, 422, f"{contacto}: {r.text}")
            self.assertRegex(r.text, "RUT o pasaporte")
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes"), [(0,)])

        r = self.anonima.post("/publico/solicitudes", json={
            **base, "huesped_contacto": "unico@example.test · Tel: +56 9 8765 4321 · Doc: 123456785"},
            headers={"Idempotency-Key": self.clave()})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["huesped_documento"], "12.345.678-5")

        clave = self.clave()
        cuerpo = {**base, "huesped_contacto": "otro@example.test · Tel: +56 9 8765 4322 · Doc: ab123456"}
        r = self.anonima.post("/publico/solicitudes", json=cuerpo, headers={"Idempotency-Key": clave})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["huesped_documento"], "AB123456")
        # Reintento idempotente con el mismo cuerpo: devuelve la misma solicitud.
        r2 = self.anonima.post("/publico/solicitudes", json=cuerpo, headers={"Idempotency-Key": clave})
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual(r2.json()["solicitud_id"], r.json()["solicitud_id"])

    def test_cp29_reintento_con_misma_clave_no_reexige_captcha(self):
        """fix-forms: /reservar reintenta con la misma Idempotency-Key tras un
        corte. Si la solicitud ya quedó guardada, el reintento devuelve la
        original (200) aunque el token ya esté gastado; una clave nueva sin
        captcha válido sigue en 403."""
        from servicio.recaptcha import CaptchaRechazado

        config = Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, origen_landing=LANDING,
            admin_usuario=ADMIN[0], admin_clave=ADMIN[1],
            recaptcha_secret_key="secreto-de-prueba",
        )
        app = crear_app(configuracion=config)
        app.state.freno_solicitudes.max_por_minuto = 100
        usados = set()

        def un_solo_uso(token, secreto, accion, ip):
            if token in usados or not token or accion != "reserva":
                raise CaptchaRechazado()
            usados.add(token)

        app.state.verificar_recaptcha = un_solo_uso
        anonima = TestClient(app)
        clave = self.clave()
        r1 = anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                          headers={"Idempotency-Key": clave, "X-Recaptcha-Token": "tok-r1"})
        self.assertEqual(r1.status_code, 201, r1.text)
        r2 = anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                          headers={"Idempotency-Key": clave, "X-Recaptcha-Token": "tok-r1"})
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual(r2.json()["solicitud_id"], r1.json()["solicitud_id"])
        r3 = anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                          headers={"Idempotency-Key": self.clave(), "X-Recaptcha-Token": "tok-r1"})
        self.assertEqual(r3.status_code, 403, r3.text)


class BandejaSolicitudesTest(CanalPublicoBaseTest):
    def test_bn30_bandeja_conversion_trazable(self):
        solicitud_id = self.crear_solicitud()
        self.crear_usuario("recepcion1", "recepcion")
        recepcion = self.login("recepcion1", "clave-usuario-1")
        bandeja = recepcion.get("/hotel/solicitudes")
        self.assertEqual(bandeja.status_code, 200, bandeja.text)
        self.assertIn(solicitud_id, {s["solicitud_id"] for s in bandeja.json()["solicitudes"]})
        conversion = recepcion.post(
            f"/hotel/solicitudes/{solicitud_id}/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(conversion.status_code, 201, conversion.text)
        cuerpo = conversion.json()
        self.assertEqual(cuerpo["estado"], "convertida")
        reserva_id = cuerpo["reserva_id"]
        fila = self.select("SELECT estado, reserva_id FROM solicitudes WHERE id=%s", (solicitud_id,))[0]
        self.assertEqual(fila, ("convertida", reserva_id))
        detalle = recepcion.get(f"/hotel/reservas/{reserva_id}")
        self.assertEqual(detalle.status_code, 200, detalle.text)
        self.assertEqual(detalle.json()["estado"], "confirmada")
        auditoria = self.select("SELECT accion FROM auditoria WHERE recurso=%s", (solicitud_id,))
        self.assertTrue(any("conversion" in a[0] for a in auditoria), auditoria)
        # doble conversión → 409
        otra = recepcion.post(
            f"/hotel/solicitudes/{solicitud_id}/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(otra.status_code, 409, otra.text)

    def test_bn31_conversion_aplica_la_misma_carrera_por_la_ultima_unidad(self):
        solicitud_id = self.crear_solicitud()
        # otro huésped interno toma el rango antes de la conversión
        self.assertEqual(self.cliente.post(
            "/hotel/reservas",
            json={"habitacion_id": "HAB-SINT-101", "inicio": str(MANANA), "fin": str(EN_3),
                  "huesped": {"nombre": "Ocupante Rápido"}},
            headers={"Idempotency-Key": self.clave()}).status_code, 201)
        conversion = self.cliente.post(
            f"/hotel/solicitudes/{solicitud_id}/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(conversion.status_code, 409, conversion.text)
        self.assertEqual(
            self.select("SELECT estado FROM solicitudes WHERE id=%s", (solicitud_id,))[0][0], "recibida")

    def test_bn32_bandeja_y_conversion_son_de_recepcion_o_administrador(self):
        solicitud_id = self.crear_solicitud()
        self.crear_usuario("caja1", "caja")
        caja = self.login("caja1", "clave-usuario-1")
        self.assertEqual(caja.get("/hotel/solicitudes").status_code, 403)
        self.assertEqual(caja.post(
            f"/hotel/solicitudes/{solicitud_id}/conversion",
            headers={"Idempotency-Key": self.clave()}).status_code, 403)

    def test_bn33_bandeja_filtra_por_estado(self):
        self.tarifa_102()
        una = self.crear_solicitud()
        dos = self.crear_solicitud()
        self.assertEqual(self.cliente.post(
            f"/hotel/solicitudes/{una}/conversion", headers={"Idempotency-Key": self.clave()}).status_code, 201)
        recibidas = self.cliente.get("/hotel/solicitudes", params={"estado": "recibida"})
        self.assertEqual({s["solicitud_id"] for s in recibidas.json()["solicitudes"]}, {dos})
        convertidas = self.cliente.get("/hotel/solicitudes", params={"estado": "convertida"})
        self.assertEqual({s["solicitud_id"] for s in convertidas.json()["solicitudes"]}, {una})

    def test_bn34_rechazo_marca_motivo_y_bloquea_conversion(self):
        solicitud_id = self.crear_solicitud()
        rechazo = self.cliente.post(
            f"/hotel/solicitudes/{solicitud_id}/rechazo", json={"motivo": "sin cupo real"},
            headers={"Idempotency-Key": self.clave()})
        self.assertEqual(rechazo.status_code, 200, rechazo.text)
        fila = self.select("SELECT estado, rechazo_motivo FROM solicitudes WHERE id=%s", (solicitud_id,))[0]
        self.assertEqual(fila, ("rechazada", "sin cupo real"))
        conversion = self.cliente.post(
            f"/hotel/solicitudes/{solicitud_id}/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(conversion.status_code, 409, conversion.text)

    def test_bn35_solicitud_ajena_o_inexistente_403(self):
        respuesta = self.cliente.post(
            "/hotel/solicitudes/SOL-NO-EXISTE/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 403, respuesta.text)


class SolicitudPorTipoTest(CanalPublicoBaseTest):
    """#346 / #347: el visitante pide un tipo; el hotel asigna la unidad."""

    def test_pt01_solicitud_guarda_tipo_y_no_expone_numero(self):
        respuesta = self.anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                                      headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        cuerpo = respuesta.json()
        self.assertNotIn("habitacion_id", cuerpo)
        self.assertNotIn("HAB-SINT", json.dumps(cuerpo))
        self.assertEqual(cuerpo["tipo"], "doble")
        fila = self.select("SELECT tipo, habitacion_id FROM solicitudes WHERE id=%s", (cuerpo["solicitud_id"],))
        self.assertEqual(fila[0], ("doble", None))

    def test_pt02_compatibilidad_habitacion_id_se_traduce_a_tipo(self):
        respuesta = self.anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(habitacion="HAB-SINT-101"),
                                      headers={"Idempotency-Key": self.clave()})
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        self.assertNotIn("habitacion_id", respuesta.json())
        fila = self.select("SELECT tipo, habitacion_id FROM solicitudes")
        self.assertEqual(fila[0], ("doble", None))

    def test_pt03_tipo_y_unidad_a_la_vez_o_ninguno_422(self):
        ambos = {**self.cuerpo_solicitud(), "habitacion_id": "HAB-SINT-101"}
        ninguno = {k: v for k, v in self.cuerpo_solicitud().items() if k != "tipo"}
        for cuerpo in (ambos, ninguno):
            with self.subTest(cuerpo=sorted(cuerpo)):
                r = self.anonima.post("/publico/solicitudes", json=cuerpo, headers={"Idempotency-Key": self.clave()})
                self.assertEqual(r.status_code, 422, r.text)

    def test_pt04_tipo_inexistente_409_sin_persistir(self):
        r = self.anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(tipo="suite-inexistente"),
                              headers={"Idempotency-Key": self.clave()})
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes")[0][0], 0)

    def test_pt05_regresion_347_segunda_solicitud_del_mismo_tipo_se_convierte_en_otra_unidad(self):
        # Dos unidades libres del tipo: antes ambas solicitudes apuntaban a
        # HAB-SINT-101 y la segunda conversión daba un falso «sin cupo».
        self.tarifa_102()
        una = self.crear_solicitud()
        dos = self.crear_solicitud()
        r1 = self.cliente.post(f"/hotel/solicitudes/{una}/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(r1.status_code, 201, r1.text)
        r2 = self.cliente.post(f"/hotel/solicitudes/{dos}/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(r2.status_code, 201, r2.text)
        unidades = {r1.json()["habitacion_id"], r2.json()["habitacion_id"]}
        self.assertEqual(unidades, {"HAB-SINT-101", "HAB-SINT-102"})
        asignadas = self.select("SELECT habitacion_id FROM solicitudes WHERE id = ANY(%s) ORDER BY id", ([una, dos],))
        self.assertEqual({a[0] for a in asignadas}, unidades)

    def test_pt06_tercera_solicitud_sin_unidades_libres_409_y_queda_recibida(self):
        self.tarifa_102()
        ids = [self.crear_solicitud() for _ in range(2)]
        for sid in ids:
            self.assertEqual(self.cliente.post(f"/hotel/solicitudes/{sid}/conversion",
                                               headers={"Idempotency-Key": self.clave()}).status_code, 201)
        # sin unidades con tarifa libres, el canal público ya no acepta el tipo
        r = self.anonima.post("/publico/solicitudes", json=self.cuerpo_solicitud(),
                              headers={"Idempotency-Key": self.clave()})
        self.assertEqual(r.status_code, 409, r.text)

    def test_pt07_solicitud_anterior_con_unidad_la_prefiere_al_convertir(self):
        self.tarifa_102()
        sid = self.crear_solicitud()
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            conexion.execute("UPDATE solicitudes SET habitacion_id = 'HAB-SINT-102' WHERE id = %s", (sid,))
            conexion.commit()
        r = self.cliente.post(f"/hotel/solicitudes/{sid}/conversion", headers={"Idempotency-Key": self.clave()})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["habitacion_id"], "HAB-SINT-102")


class EscalonamientoPorHuespedesTest(CanalPublicoBaseTest):
    """A 1 y 2 huéspedes el canal público ofrece primero la pieza menor:
    1 → Single, si no Doble, Matrimonial, Matrimonial + 1 y Triple (una a la vez);
    2 → Doble y Matrimonial, si no Matrimonial + 1 y luego Triple.
    Con 3 o más no se filtra, y recepción (/hotel/oferta) ve todas las piezas."""

    TIPOS = (("single", 1), ("doble", 2), ("matrimonial", 2), ("matrimonial_mas_1", 3), ("triple", 3))

    def setUp(self):
        super().setUp()
        with psycopg.connect(URL_TEST) as conexion:
            exigir_base_libre(conexion)
            # Solo las piezas de esta prueba, una por tipo y con tarifa.
            conexion.execute("DELETE FROM excepciones_precio")
            conexion.execute("DELETE FROM habitaciones")
            for tipo, capacidad in self.TIPOS:
                conexion.execute(
                    "INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad) "
                    "VALUES (%s, %s, %s, %s)",
                    (self.unidad(tipo), ESTABLECIMIENTO_SINTETICO, tipo, capacidad),
                )
                conexion.execute(
                    "INSERT INTO excepciones_precio (id, habitacion_id, fecha_desde, fecha_hasta, precio_clp) "
                    "VALUES (%s, %s, '2026-01-01', '2027-12-31', 50000)",
                    (f"TAR-{tipo}", self.unidad(tipo)),
                )
            conexion.commit()

    @staticmethod
    def unidad(tipo):
        return f"HAB-ESC-{tipo.upper()}"

    def sin_cupo(self, *tipos):
        """Saca de la venta las piezas de esos tipos (fuera de servicio)."""
        for tipo in tipos:
            r = self.cliente.post(
                f"/hotel/habitaciones/{self.unidad(tipo)}/mantenimiento",
                json={"abierto": True, "desde": str(MANANA), "hasta": str(EN_3)},
                headers={"Idempotency-Key": self.clave()},
            )
            self.assertEqual(r.status_code, 200, r.text)

    def tipos_publicos(self, personas):
        r = self.anonima.get(
            "/publico/disponibilidad", params={"inicio": str(MANANA), "fin": str(EN_3), "personas": personas}
        )
        self.assertEqual(r.status_code, 200, r.text)
        return sorted({item["tipo"] for item in r.json()["oferta"]})

    def test_esc01_una_persona_ve_solo_single_y_luego_cada_tipo_en_orden(self):
        self.assertEqual(self.tipos_publicos(1), ["single"])
        orden = ["single", "doble", "matrimonial", "matrimonial_mas_1", "triple"]
        for i, tipo in enumerate(orden[:-1]):
            self.sin_cupo(tipo)
            self.assertEqual(self.tipos_publicos(1), [orden[i + 1]], f"sin {orden[:i + 1]}")
        self.sin_cupo("triple")
        self.assertEqual(self.tipos_publicos(1), [])

    def test_esc02_dos_personas_ven_doble_y_matrimonial_y_luego_las_de_tres(self):
        self.assertEqual(self.tipos_publicos(2), ["doble", "matrimonial"])
        self.sin_cupo("doble")
        self.assertEqual(self.tipos_publicos(2), ["matrimonial"])
        self.sin_cupo("matrimonial")
        self.assertEqual(self.tipos_publicos(2), ["matrimonial_mas_1"])
        self.sin_cupo("matrimonial_mas_1")
        self.assertEqual(self.tipos_publicos(2), ["triple"])

    def test_esc03_tres_personas_sin_filtro_y_recepcion_ve_todo(self):
        self.assertEqual(self.tipos_publicos(3), ["matrimonial_mas_1", "triple"])
        interna = self.cliente.get(
            "/hotel/oferta", params={"inicio": str(MANANA), "fin": str(EN_3), "personas": 1}
        )
        self.assertEqual(interna.status_code, 200, interna.text)
        self.assertEqual(
            sorted({i["tipo"] for i in interna.json()["oferta"]}),
            ["doble", "matrimonial", "matrimonial_mas_1", "single", "triple"],
        )

    def test_esc06_cuatro_personas_no_caben_en_una_habitacion(self):
        """Con 4 o más no se ofrece ninguna: el front explica el tope y recepción arma varias habitaciones."""
        r = self.anonima.get(
            "/publico/disponibilidad", params={"inicio": str(MANANA), "fin": str(EN_3), "personas": 4}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["oferta"], r.json()["capacidad_maxima_habitacion"]), ([], 3))
        r = self.anonima.post(
            "/publico/solicitudes", json=self.cuerpo_solicitud(tipo="matrimonial_mas_1", personas=4),
            headers={"Idempotency-Key": self.clave()},
        )
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes"), [(0,)])

    def test_esc04_solicitud_de_tipo_no_ofrecido_409_y_nada_persiste(self):
        r = self.anonima.post(
            "/publico/solicitudes", json=self.cuerpo_solicitud(tipo="triple", personas=1),
            headers={"Idempotency-Key": self.clave()},
        )
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("Single", r.text)
        self.assertNotIn("HAB-", r.text)
        self.assertEqual(self.select("SELECT count(*) FROM solicitudes"), [(0,)])
        # El tipo ofrecido sí se acepta.
        self.crear_solicitud(tipo="single", personas=1)

    def test_esc05_reintento_idempotente_vale_aunque_cambie_el_escalon(self):
        # Sin Single, a 1 persona se le ofrece la Doble y la solicitud se crea.
        self.sin_cupo("single")
        clave = self.clave()
        sid = self.crear_solicitud(tipo="doble", personas=1, clave=clave)
        # Vuelve a haber Single (fin del mantenimiento): el reintento devuelve la original.
        with psycopg.connect(URL_TEST) as conexion:
            conexion.execute("UPDATE habitaciones SET mantenimiento = false WHERE id = %s", (self.unidad("single"),))
            conexion.commit()
        self.assertEqual(self.tipos_publicos(1), ["single"])
        r = self.anonima.post(
            "/publico/solicitudes", json=self.cuerpo_solicitud(tipo="doble", personas=1),
            headers={"Idempotency-Key": clave},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["solicitud_id"], sid)
