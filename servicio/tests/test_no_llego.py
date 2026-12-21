"""«No llegó» (no-show, decisión 2026-12-21): cobra la política de no-show congelada en la reserva,
suelta la habitación y queda aparte de las canceladas."""
import json
import unittest

import psycopg
from fastapi.testclient import TestClient

from servicio import migracion, seguridad
from servicio.tests import test_adp7_cancelacion_dominio as base
from servicio.tests.test_adp7_cancelacion_dominio import EMPRESA, URL_TEST, iso


class NoLlegoTest(unittest.TestCase):
    setUpClass = classmethod(base.CancelacionDominioTest.setUpClass.__func__)
    setUp = base.CancelacionDominioTest.setUp
    clave = base.CancelacionDominioTest.clave
    reservar = base.CancelacionDominioTest.reservar
    sql = base.CancelacionDominioTest.sql

    def no_llego(self, rid, cli=None, **cuerpo):
        return (cli or self.cli).post(f"/hotel/reservas/{rid}/no-llego", json=cuerpo, headers=self.clave())

    def detalle(self, rid):
        return self.cli.get(f"/hotel/reservas/{rid}").json()

    def estado(self, rid):
        return self.sql("SELECT estado FROM reservas WHERE id=%s", rid)[0][0]

    def politica(self, rid, bloque, **cambios):
        with psycopg.connect(URL_TEST) as c:
            c.execute("UPDATE reservas SET politica_snapshot = jsonb_set(politica_snapshot, %s, "
                      "politica_snapshot->%s || %s::jsonb) WHERE id = %s", ([bloque], bloque, json.dumps(cambios), rid))

    def test_cobra_lo_informado_y_deja_registro(self):
        rid = self.reservar(-1, 2)
        self.assertEqual(self.detalle(rid)["no_llego"]["penalidad_clp"], 135000)
        r = self.no_llego(rid)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["estado"], r.json()["penalidad_clp"]), ("no_llego", 135000))
        self.assertEqual(self.sql("SELECT concepto, monto_clp FROM cargos WHERE reserva_id=%s", rid),
                         [("No llegó: 100 % de la reserva", 135000)])
        self.assertEqual(self.sql("SELECT accion, resultado FROM auditoria WHERE recurso=%s AND accion LIKE 'no-llego%%' "
                                  "ORDER BY accion", rid),
                         [("no-llego", "no_llego"), ("no-llego-penalidad", "cobrada 135000")])
        d = self.detalle(rid)
        self.assertEqual((d["estado"], d["no_llego"], d["cancelacion"]), ("no_llego", None, None))

    def test_no_se_ofrece_el_mismo_dia_ni_antes(self):
        for desde in (0, 5):
            rid = self.reservar(desde, desde + 2)
            self.assertIsNone(self.detalle(rid)["no_llego"])
            r = self.no_llego(rid)
            self.assertEqual(r.status_code, 409)
            self.assertIn("día siguiente", r.json()["detail"])
            self.assertEqual(self.estado(rid), "confirmada")
            self.cli.post(f"/hotel/reservas/{rid}/cancelacion", json={}, headers=self.clave())

    def test_cada_politica_cobra_lo_suyo(self):
        for ruta, monto in (("no-llego", 135000), ("cancelacion", 67500)):
            rid = self.reservar(-1, 2)
            self.politica(rid, "cancelacion", penalidad_valor=50)
            r = self.cli.post(f"/hotel/reservas/{rid}/{ruta}", json={}, headers=self.clave())
            self.assertEqual(r.json()["penalidad_clp"], monto, ruta)

    def test_agencia_externa_sin_definir_y_sin_politica(self):
        rid = self.reservar(-1, 2)
        with psycopg.connect(URL_TEST) as c:
            c.execute("UPDATE reservas SET canal='ota' WHERE id=%s", (rid,))
        self.assertEqual(self.no_llego(rid).json()["sin_cobro"], "agencia_externa")
        rid = self.reservar(-1, 2)
        self.politica(rid, "no_show", penalidad_tipo=None)
        self.assertEqual(self.no_llego(rid).json()["sin_cobro"], "sin_definir")
        rid = self.reservar(-1, 2)
        with psycopg.connect(URL_TEST) as c:
            c.execute("UPDATE reservas SET politica_snapshot=NULL WHERE id=%s", (rid,))
        self.assertEqual(self.no_llego(rid).json()["penalidad_clp"], 45000)

    def test_libera_la_habitacion_y_no_se_repite(self):
        rid = self.reservar(-1, 2)
        cabecera = self.clave()
        ruta = f"/hotel/reservas/{rid}/no-llego"
        primera = self.cli.post(ruta, json={}, headers=cabecera)
        self.assertEqual(self.cli.post(ruta, json={}, headers=cabecera).json(), primera.json())  # reintento
        self.assertEqual(self.no_llego(rid).status_code, 409)
        self.assertEqual(self.cli.post(f"/hotel/reservas/{rid}/cancelacion", json={}, headers=self.clave()).status_code, 409)
        self.assertEqual(self.cli.post(f"/hotel/reservas/{rid}/entrada", json={}, headers=self.clave()).status_code, 409)
        self.assertEqual(self.sql("SELECT count(*) FROM cargos WHERE reserva_id=%s", rid)[0][0], 1)
        self.reservar(0, 2)

    def test_en_estadia_no_se_marca(self):
        rid = self.reservar(-2, 1)
        self.assertEqual(self.cli.post(f"/hotel/reservas/{rid}/entrada", json={}, headers=self.clave()).status_code, 200)
        self.assertEqual(self.no_llego(rid).status_code, 409)
        self.assertEqual(self.estado(rid), "en_estadia")

    def test_perdon_con_motivo_y_roles(self):
        with psycopg.connect(URL_TEST) as c:
            for rol in ("recepcion", "caja"):
                c.execute("INSERT INTO usuarios (id, nombre, clave_hash, rol, empresa_id, activo) VALUES (%s,%s,%s,%s,%s,true)",
                          (f"USR-{rol}", f"{rol}_nol", seguridad.hashear_clave("Clave123!"), rol, EMPRESA))
        rid = self.reservar(-1, 2)
        self.assertEqual(self.no_llego(rid, perdonar_penalidad=True).status_code, 422)
        for rol, codigo in (("caja", 403), ("recepcion", 200)):
            cli = TestClient(self.app)
            cli.post("/sesion", json={"usuario": f"{rol}_nol", "clave": "Clave123!"})
            r = self.no_llego(rid, cli, perdonar_penalidad=True, motivo="vuelo cancelado")
            self.assertEqual(r.status_code, codigo, r.text)
        self.assertEqual((r.json()["penalidad_clp"], r.json()["penalidad_perdonada_clp"]), (0, 135000))
        self.assertEqual(self.sql("SELECT resultado FROM auditoria WHERE accion='no-llego-penalidad'"),
                         [("perdonada 135000: vuelo cancelado",)])

    def test_panel_y_busqueda_lo_cuentan_aparte_y_no_suma_ocupacion(self):
        rid = self.reservar(-1, 2)
        self.no_llego(rid)
        p = self.cli.get(f"/hotel/indicadores?desde={iso(-1)}&hasta={iso(2)}").json()
        periodo = p["periodo_indicadores"]
        self.assertEqual((periodo["reservas_no_llegaron"]["reservas"], periodo["reservas_no_llegaron"]["noches"]), ([rid], 3))
        self.assertEqual(periodo["reservas_no_llegaron"]["reservas_detalle"], [{"reserva_id": rid, "huesped_nombre": "H"}])
        self.assertEqual([periodo[k]["valor"] for k in ("reservas_canceladas", "noches_ocupadas", "noches_reservadas")], [0, 0, 0])
        self.assertEqual(p["hoy"]["llegadas_vencidas"]["valor"], 0)
        lista = self.cli.get("/hotel/reservas?estado=no_llego").json()["reservas"]
        self.assertEqual([r["reserva_id"] for r in lista], [rid])

    def test_migracion_repetida_conserva_las_reservas(self):
        rid = self.reservar(-1, 2)
        self.no_llego(rid)
        sql = (migracion.DIRECTORIO_MIGRACIONES / "0080_estado_no_llego.sql").read_text(encoding="utf-8")
        with psycopg.connect(URL_TEST) as c:
            c.execute(sql)
            c.execute(sql)
        self.assertEqual(self.estado(rid), "no_llego")
        with psycopg.connect(URL_TEST) as c, self.assertRaises(psycopg.errors.CheckViolation):
            c.execute("UPDATE reservas SET estado='otro' WHERE id=%s", (rid,))


if __name__ == "__main__":
    unittest.main()
