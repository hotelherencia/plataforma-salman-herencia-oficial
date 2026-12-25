"""Llegada antes de la hora (decisión 2026-12-21, #466) y documento de la solicitud web en la reserva."""
import json
import os
import unittest
from datetime import date, time, timedelta

import psycopg
from fastapi.testclient import TestClient

from servicio import seguridad
from servicio.aplicacion import crear_app
from servicio.configuracion import Configuracion
from servicio.tests.aislamiento import exigir_base_libre
from servicio.tests.reloj import a_las

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test")
EMPRESA = "EMP-SINTETICA-001"
ADMIN = ("admin", "clave-admin-sintetica")
HOY = date.today()
MANANA = HOY + timedelta(days=1)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = crear_app(configuracion=Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, admin_usuario=ADMIN[0], admin_clave=ADMIN[1], publico_max_por_minuto=1000))

    def setUp(self):
        with psycopg.connect(URL_TEST) as c:
            exigir_base_libre(c)
            c.execute("TRUNCATE auditoria, tareas_operativas, claves_idempotencia, liquidaciones, efectos_nucleo, "
                      "pagos, cargos, reserva_huespedes, huespedes, clientes, solicitudes, freno_solicitudes_eventos, "
                      "reservas, tarifas, sesiones, usuarios, habitaciones, politicas_hotel RESTART IDENTITY CASCADE")
            seguridad.asegurar_admin_inicial(c, EMPRESA, ADMIN[0], ADMIN[1])
            for hid in ("H1", "H2"):
                c.execute("INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad) VALUES (%s,'EST-SINT-001','doble',2)", (hid,))
                c.execute("INSERT INTO excepciones_precio (id, habitacion_id, fecha_desde, fecha_hasta, precio_clp) "
                          "VALUES (%s,%s,%s,%s,55000)", (f"T-{hid}", hid, HOY - timedelta(days=9), HOY + timedelta(days=60)))
        self.cli = TestClient(self.app)
        self.cli.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]})
        self.n = 0

    def post(self, ruta, cuerpo=None):
        self.n += 1
        return self.cli.post(ruta, json=cuerpo or {}, headers={"Idempotency-Key": f"ant-{self.n}-xxxxxxxx"})

    def sql(self, q, *a):
        with psycopg.connect(URL_TEST) as c:
            return c.execute(q, a).fetchall()


class LlegadaAnticipadaTest(Base):
    def reservar(self, hab="H1", inicio=HOY, fin=MANANA, **extra):
        r = self.post("/hotel/reservas", {"habitacion_id": hab, "inicio": str(inicio), "fin": str(fin),
                                          "huesped": {"nombre": "Huésped", "documento": "D-1"}, **extra})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["reserva_id"]

    def entrada(self, rid, **cuerpo):
        return self.post(f"/hotel/reservas/{rid}/entrada", cuerpo)

    def costo(self, rid):
        return self.cli.get(f"/hotel/reservas/{rid}").json()["llegada_anticipada"]

    def cargos(self, rid):
        return self.sql("SELECT concepto, monto_clp FROM cargos WHERE reserva_id = %s ORDER BY monto_clp", rid)

    @a_las(HOY, time(11, 20))
    def test_cobra_por_hora_iniciada_y_se_informa_antes(self):
        rid = self.reservar()
        self.assertEqual((self.costo(rid)["horas"], self.costo(rid)["monto_clp"]), (3, 30000))
        sin_decidir = self.entrada(rid)  # nadie decidió: se rechaza como siempre y no cobra
        self.assertEqual(sin_decidir.status_code, 409)
        self.assertIn("aún no es hora de llegada", sin_decidir.json()["detail"])
        self.assertEqual(self.cargos(rid), [])
        r = self.entrada(rid, llegada_anticipada="cobrar")
        self.assertEqual((r.status_code, r.json().get("anticipada_clp")), (200, 30000), r.text)
        self.assertEqual(self.cargos(rid), [("Llegada anticipada (3 h)", 30000), ("Noche", 55000)])
        self.assertEqual(self.sql("SELECT resultado FROM auditoria WHERE accion = 'entrada-anticipada'"), [("cobrada 30000 (3 h)",)])
        self.assertIsNone(self.costo(rid))

    @a_las(HOY, time(13, 30))
    def test_perdonar_exige_motivo_y_queda_auditado(self):
        rid = self.reservar()
        self.assertEqual(self.entrada(rid, llegada_anticipada="perdonar", motivo="  ").status_code, 422)
        r = self.entrada(rid, llegada_anticipada="perdonar", motivo="cortesía")
        self.assertEqual((r.status_code, r.json()["anticipada_perdonada_clp"]), (200, 10000), r.text)
        self.assertEqual(self.cargos(rid), [("Noche", 55000)])
        self.assertEqual(self.sql("SELECT resultado FROM auditoria WHERE accion = 'entrada-anticipada'"), [("perdonada 10000: cortesía",)])

    @a_las(HOY, time(14, 0))
    def test_a_la_hora_no_se_cobra_aunque_se_pida(self):
        rid = self.reservar()
        self.assertIsNone(self.costo(rid))
        self.assertEqual(self.entrada(rid, llegada_anticipada="cobrar").status_code, 200)
        self.assertEqual(self.cargos(rid), [("Noche", 55000)])

    @a_las(HOY, time(11, 0))
    def test_no_adelanta_el_dia(self):
        rid = self.reservar(inicio=MANANA, fin=MANANA + timedelta(days=1))
        self.assertIsNone(self.costo(rid))
        self.assertEqual(self.entrada(rid, llegada_anticipada="cobrar").status_code, 409)

    @a_las(HOY, time(11, 0))
    def test_habitacion_sucia_u_ocupada_no_admite_anticipacion(self):
        rid = self.reservar()
        self.sql("UPDATE habitaciones SET estado_preparacion = 'sucia' WHERE id = 'H1' RETURNING id")
        self.assertEqual(self.entrada(rid, llegada_anticipada="cobrar").status_code, 409)
        self.sql("UPDATE habitaciones SET estado_preparacion = 'limpia' WHERE id = 'H1' RETURNING id")
        previo = self.reservar(hab="H2")
        self.sql("UPDATE reservas SET habitacion_id = 'H1', inicio = %s, fin = %s, estado = 'en_estadia' WHERE id = %s RETURNING id",
                 HOY - timedelta(days=1), HOY, previo)
        r = self.entrada(rid, llegada_anticipada="cobrar")
        self.assertEqual(r.status_code, 409)
        self.assertIn("sigue ocupada", r.json()["detail"])
        self.assertEqual(self.cargos(rid), [])

    @a_las(HOY, time(11, 0))
    def test_descuenta_lo_cobrado_al_reservar(self):
        rid = self.reservar(hora_llegada="12:00")
        previos = self.sql("SELECT COALESCE(sum(monto_clp), 0) FROM cargos WHERE reserva_id = %s", rid)[0][0]
        self.assertEqual(previos, 20000)
        self.assertEqual((self.costo(rid)["incluido_clp"], self.costo(rid)["monto_clp"]), (20000, 10000))
        self.assertEqual(self.entrada(rid, llegada_anticipada="cobrar").json()["anticipada_clp"], 10000)
        self.assertEqual(sum(m for _, m in self.cargos(rid)), 55000 + 30000)

    @a_las(HOY, time(11, 0))
    def test_usa_la_politica_congelada_y_respeta_si_no_se_permite(self):
        rid = self.reservar()
        (snap,), = self.sql("SELECT politica_snapshot FROM reservas WHERE id = %s", rid)
        for cambio, esperado in ((None, 409), ("quitar", 200)):
            if cambio is None:
                nuevo = {**snap, "llegada_anticipada": {**snap["llegada_anticipada"], "permitida": False}}
            else:  # reserva anterior a este dato: usa la regla vigente
                nuevo = {k: v for k, v in snap.items() if k != "llegada_anticipada"}
            self.sql("UPDATE reservas SET politica_snapshot = %s WHERE id = %s RETURNING id", json.dumps(nuevo), rid)
            self.assertEqual(self.entrada(rid, llegada_anticipada="cobrar").status_code, esperado)
        self.assertEqual(self.cargos(rid)[0], ("Llegada anticipada (3 h)", 30000))


class DocumentoDeLaSolicitudTest(Base):
    def convertir(self, nombre="Ana Pérez", doc="12.345.678-5", correo="ana@example.test"):
        r = self.post("/publico/solicitudes", {
            "tipo": "doble", "inicio": str(HOY), "fin": str(MANANA), "personas": 1,
            "huesped_nombre": nombre, "huesped_contacto": f"{correo} · Tel: +56 9 1234 5678 · Doc: {doc}"})
        self.assertEqual(r.status_code, 201, r.text)
        r = self.post(f"/hotel/solicitudes/{r.json()['solicitud_id']}/conversion")
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["reserva_id"]

    def documento(self, rid):
        return self.sql("SELECT huesped_documento, huesped_documento_tipo FROM reservas WHERE id = %s", rid)[0]

    def test_el_documento_pasa_a_la_reserva_y_no_se_vuelve_a_pedir(self):
        rid = self.convertir()
        self.assertEqual(self.documento(rid), ("12.345.678-5", "rut"))
        with a_las(HOY):
            r = self.post(f"/hotel/reservas/{rid}/entrada")
        self.assertEqual(r.status_code, 200, r.text)

    def test_pasaporte(self):
        self.assertEqual(self.documento(self.convertir(doc="ab123456")), ("AB123456", "pasaporte"))

    def test_documento_de_otra_persona_no_se_enlaza_ni_cambia_su_contacto(self):
        self.sql("INSERT INTO huespedes (id, empresa_id, nombre, documento_tipo, documento, correo) VALUES "
                 "('HSP-X', %s, 'Otra Persona', 'rut', '12.345.678-5', 'otra@example.test') RETURNING id", EMPRESA)
        rid = self.convertir(nombre="Impostor", correo="impostor@example.test")
        self.assertEqual(self.documento(rid), (None, None))
        self.assertEqual(self.sql("SELECT correo FROM huespedes WHERE id = 'HSP-X'"), [("otra@example.test",)])
        with a_las(HOY):
            self.assertEqual(self.post(f"/hotel/reservas/{rid}/entrada").status_code, 409)  # recepción lo pide

    def test_rut_de_un_cliente_con_otro_nombre_no_bloquea_la_conversion(self):
        self.sql("INSERT INTO clientes (id, tipo, rut, nombre, nombre_clave, creado_por) VALUES "
                 "('CLI-X', 'empresa', '123456785', 'Empresa X', 'empresa x', 'x') RETURNING id")
        self.assertEqual(self.documento(self.convertir()), (None, None))

    def test_mismo_huesped_reutiliza_su_ficha(self):
        self.sql("INSERT INTO huespedes (id, empresa_id, nombre, documento_tipo, documento) VALUES "
                 "('HSP-A', %s, 'ANA PEREZ', 'rut', '12.345.678-5') RETURNING id", EMPRESA)
        rid = self.convertir()
        self.assertEqual(self.sql("SELECT huesped_id FROM reserva_huespedes WHERE reserva_id = %s", rid), [("HSP-A",)])


if __name__ == "__main__":
    unittest.main()
