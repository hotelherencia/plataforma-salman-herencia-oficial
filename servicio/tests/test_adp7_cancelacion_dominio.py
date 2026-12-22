"""ADP-7: cancelar aplica la política congelada en la reserva (decisión 2026-12-21); sin ella, la del
dominio (24 h antes de las 14:00; si no, la primera noche). Sin reversos: la cuenta nace vacía (ADP-4/5), no hay cargo de estadía que revertir."""
import json
import os
import unittest
from datetime import date, timedelta
from unittest import mock

import psycopg
from fastapi.testclient import TestClient

from servicio import politicas, seguridad
from servicio.aplicacion import crear_app
from servicio.configuracion import Configuracion
from servicio.tests.aislamiento import exigir_base_libre
from hotel_inventario.servicio import ServicioHotelInventario

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test"
)
EMPRESA = "EMP-SINTETICA-001"
ADMIN = ("admin", "clave-admin-sintetica")
HOY = date.today()


def iso(n):
    return (HOY + timedelta(days=n)).isoformat()


class CancelacionDominioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = crear_app(configuracion=Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, admin_usuario=ADMIN[0], admin_clave=ADMIN[1]))

    def setUp(self):
        with psycopg.connect(URL_TEST) as c:
            exigir_base_libre(c)
            c.execute(
                "TRUNCATE politicas_hotel, auditoria, tareas_operativas, claves_idempotencia, liquidaciones, efectos_nucleo, "
                "pagos, cargos, reservas, tarifas, sesiones, usuarios, habitaciones RESTART IDENTITY CASCADE")
            seguridad.asegurar_admin_inicial(c, EMPRESA, ADMIN[0], ADMIN[1])
            c.execute("INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad) VALUES ('H1','EST-SINT-001','doble',2)")
            c.execute("INSERT INTO excepciones_precio (id, habitacion_id, fecha_desde, fecha_hasta, precio_clp) "
                      "VALUES ('T1','H1',%s,%s,45000)", (HOY - timedelta(days=30), HOY + timedelta(days=90)))
        self.cli = TestClient(self.app)
        self.cli.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]})
        self.n = 0

    def clave(self):
        self.n += 1
        return {"Idempotency-Key": f"k{self.n}"}

    def reservar(self, a, b):
        r = self.cli.post("/hotel/reservas", json={"habitacion_id": "H1", "inicio": iso(a), "fin": iso(b),
                          "huesped": {"nombre": "H", "documento": "D-1"}}, headers=self.clave())
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["reserva_id"]

    def cancelar(self, rid, cli=None):
        return (cli or self.cli).post(f"/hotel/reservas/{rid}/cancelacion", json={}, headers=self.clave())

    def sql(self, q, *a):
        with psycopg.connect(URL_TEST) as c:
            return c.execute(q, a).fetchall()

    def test_falla_el_dominio_falla_la_cancelacion_y_no_cambia_nada(self):
        rid = self.reservar(5, 7)
        with mock.patch.object(ServicioHotelInventario, "cancelar", side_effect=RuntimeError("dominio")):
            cli = TestClient(self.app, raise_server_exceptions=False)
            cli.post("/sesion", json={"usuario": ADMIN[0], "clave": ADMIN[1]})
            self.assertEqual(self.cancelar(rid, cli).status_code, 500)
        self.assertEqual(self.sql("SELECT estado FROM reservas WHERE id=%s", rid)[0][0], "confirmada")

    def test_con_24_horas_o_mas_no_hay_penalidad_ni_cargos(self):
        rid = self.reservar(5, 7)
        r = self.cancelar(rid)
        self.assertEqual(r.status_code, 200, r.text)
        j = r.json()
        self.assertEqual((j["estado"], j["penalidad_clp"], j["reversos"]), ("cancelada", 0, []))
        self.assertEqual(self.sql("SELECT count(*) FROM cargos WHERE reserva_id=%s", rid)[0][0], 0)
        self.assertEqual(self.sql("SELECT estado FROM reservas WHERE id=%s", rid)[0][0], "cancelada")

    def test_con_menos_de_24_horas_carga_el_total_sin_reversos(self):
        rid = self.reservar(0, 3)
        j = self.cancelar(rid).json()
        self.assertEqual(j["penalidad_clp"], 135000)
        self.assertEqual(j["reversos"], [])
        filas = self.sql("SELECT concepto, monto_clp, tipo FROM cargos WHERE reserva_id=%s", rid)
        self.assertEqual(filas, [("Cancelación fuera de plazo: 100 % de la reserva", 135000, "cargo")])

    def test_reintento_409_y_no_duplica_la_penalidad(self):
        rid = self.reservar(0, 3)
        self.assertEqual(self.cancelar(rid).status_code, 200)
        self.assertEqual(self.cancelar(rid).status_code, 409)
        self.assertEqual(self.sql("SELECT count(*) FROM cargos WHERE reserva_id=%s", rid)[0][0], 1)

    def test_un_cargo_suelto_previo_se_reversa_por_el_dominio_y_la_penalidad_no(self):
        rid = self.reservar(0, 3)
        self.assertEqual(self.cli.post(f"/hotel/reservas/{rid}/cargos", json={"concepto": "minibar", "monto_clp": 8000},
                                       headers=self.clave()).status_code, 201)
        j = self.cancelar(rid).json()
        self.assertEqual(j["penalidad_clp"], 135000)
        self.assertEqual([(r["monto_clp"]) for r in j["reversos"]], [8000])
        filas = self.sql("SELECT tipo, monto_clp FROM cargos WHERE reserva_id=%s ORDER BY tipo, monto_clp", rid)
        self.assertEqual(filas, [("cargo", 8000), ("cargo", 135000), ("reverso", 8000)])  # neto = penalidad
        det = self.cli.get(f"/hotel/reservas/{rid}").json()
        self.assertEqual(det["cuenta"]["cargos_netos_clp"], 135000)

    # Política congelada en la reserva (decisión 2026-12-21)

    def politica(self, rid, **cancelacion):
        """Cambia la política guardada en la reserva, como si se hubiera reservado con ella."""
        with psycopg.connect(URL_TEST) as c:
            c.execute("UPDATE reservas SET politica_snapshot = jsonb_set(politica_snapshot, '{cancelacion}', "
                      "politica_snapshot->'cancelacion' || %s::jsonb) WHERE id = %s", (json.dumps(cancelacion), rid))

    def costo(self, rid):
        return self.cli.get(f"/hotel/reservas/{rid}").json()["cancelacion"]

    def auditoria(self, rid):
        return [f[0] for f in self.sql(
            "SELECT resultado FROM auditoria WHERE accion='cancelacion-penalidad' AND recurso=%s", rid)]

    def test_se_informa_antes_lo_mismo_que_se_cobra(self):
        for cambios, monto in (({}, 135000), ({"penalidad_valor": 50}, 67500),
                               ({"penalidad_tipo": "primera_noche"}, 45000),
                               ({"penalidad_tipo": "monto", "penalidad_valor": 20000}, 20000)):
            with self.subTest(cambios):
                rid = self.reservar(0, 3)
                self.politica(rid, **cambios)
                self.assertEqual(self.costo(rid)["penalidad_clp"], monto)
                self.assertEqual(self.cancelar(rid).json()["penalidad_clp"], monto)
                self.assertIsNone(self.costo(rid))  # ya cancelada
                self.assertEqual(self.auditoria(rid), [f"cobrada {monto}"])

    def test_plazo_de_la_reserva_y_no_24_horas_fijas(self):
        rid = self.reservar(5, 7)
        self.assertEqual(self.costo(rid)["sin_cobro"], "dentro_de_plazo")
        self.assertEqual(self.costo(rid)["sin_cargo_hasta"], f"{iso(4)}T14:00")
        self.politica(rid, horas_antelacion_gratis=240)
        self.assertEqual(self.cancelar(rid).json()["penalidad_clp"], 90000)

    def test_cambiar_la_politica_no_altera_reservas_ya_hechas(self):
        rid = self.reservar(0, 3)
        cuerpo = politicas.inicial()
        cuerpo["cancelacion"].update(penalidad_tipo="primera_noche", penalidad_valor=None)
        with psycopg.connect(URL_TEST) as c:
            politicas.guardar(c, EMPRESA, cuerpo, "prueba")
        try:
            self.assertEqual(self.cancelar(rid).json()["penalidad_clp"], 135000)
            self.assertEqual(self.cancelar(self.reservar(0, 3)).json()["penalidad_clp"], 45000)
        finally:
            with psycopg.connect(URL_TEST) as c:
                c.execute("DELETE FROM politicas_hotel WHERE empresa_id = %s", (EMPRESA,))

    def test_agencia_externa_sin_penalidad(self):
        rid = self.reservar(0, 3)
        with psycopg.connect(URL_TEST) as c:
            c.execute("UPDATE reservas SET canal='ota' WHERE id=%s", (rid,))
        self.assertEqual(self.costo(rid)["sin_cobro"], "agencia_externa")
        j = self.cancelar(rid).json()
        self.assertEqual((j["penalidad_clp"], j["sin_cobro"]), (0, "agencia_externa"))
        self.assertEqual(self.sql("SELECT count(*) FROM cargos WHERE reserva_id=%s", rid)[0][0], 0)

    def test_sin_definir_no_cobra_y_lo_informa(self):
        rid = self.reservar(0, 3)
        self.politica(rid, penalidad_tipo=None)
        self.assertEqual(self.cancelar(rid).json()["sin_cobro"], "sin_definir")

    def test_reserva_antigua_sin_politica_conserva_la_primera_noche(self):
        rid = self.reservar(0, 3)
        with psycopg.connect(URL_TEST) as c:
            c.execute("UPDATE reservas SET politica_snapshot=NULL WHERE id=%s", (rid,))
        self.assertEqual(self.cancelar(rid).json()["penalidad_clp"], 45000)

    def test_perdonar_exige_motivo_y_queda_registrado(self):
        rid = self.reservar(0, 3)
        ruta = f"/hotel/reservas/{rid}/cancelacion"
        for cuerpo in ({"perdonar_penalidad": True}, {"perdonar_penalidad": True, "motivo": "  a "}):
            self.assertEqual(self.cli.post(ruta, json=cuerpo, headers=self.clave()).status_code, 422)
        self.assertEqual(self.sql("SELECT estado FROM reservas WHERE id=%s", rid)[0][0], "confirmada")
        r = self.cli.post(ruta, json={"perdonar_penalidad": True, "motivo": "emergencia médica"}, headers=self.clave())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["penalidad_clp"], r.json()["penalidad_perdonada_clp"]), (0, 135000))
        self.assertEqual(self.sql("SELECT count(*) FROM cargos WHERE reserva_id=%s", rid)[0][0], 0)
        self.assertEqual(self.auditoria(rid), ["perdonada 135000: emergencia médica"])

    def test_recepcion_perdona_y_caja_no_cancela(self):
        with psycopg.connect(URL_TEST) as c:
            for rol in ("recepcion", "caja"):
                c.execute("INSERT INTO usuarios (id, nombre, clave_hash, rol, empresa_id, activo) VALUES (%s,%s,%s,%s,%s,true)",
                          (f"USR-{rol}", f"{rol}_can", seguridad.hashear_clave("Clave123!"), rol, EMPRESA))
        rid = self.reservar(0, 3)
        for rol, codigo in (("caja", 403), ("recepcion", 200)):
            cli = TestClient(self.app)
            cli.post("/sesion", json={"usuario": f"{rol}_can", "clave": "Clave123!"})
            r = cli.post(f"/hotel/reservas/{rid}/cancelacion", headers=self.clave(),
                         json={"perdonar_penalidad": True, "motivo": "emergencia"})
            self.assertEqual(r.status_code, codigo, r.text)

    def test_cancelada_libera_el_cupo(self):
        rid = self.reservar(5, 7)
        self.cancelar(rid)
        self.reservar(5, 7)

    def test_en_estadia_no_se_cancela(self):
        rid = self.reservar(-2, 1)
        self.assertEqual(self.cli.post(f"/hotel/reservas/{rid}/entrada", json={}, headers=self.clave()).status_code, 200)
        self.assertEqual(self.cancelar(rid).status_code, 409)
        self.assertEqual(self.sql("SELECT estado FROM reservas WHERE id=%s", rid)[0][0], "en_estadia")

    def test_ajena_o_inexistente_403(self):
        self.assertEqual(self.cancelar("RSV-NO-EXISTE").status_code, 403)


if __name__ == "__main__":
    unittest.main()
