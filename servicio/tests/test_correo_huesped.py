"""Correos automáticos al huésped: confirmación y recordatorio (alcance V1). Nunca sale un correo real:
el buzón es falso y no hay ninguno configurado en la base."""
import os
import unittest
from datetime import datetime, time, timedelta
from unittest import mock

import psycopg
from fastapi.testclient import TestClient

from servicio import avisos, correo_huesped, mensajes_huesped, migracion, seguridad
from servicio.aplicacion import crear_app
from servicio.configuracion import Configuracion

URL_TEST = os.environ.get(
    "DATABASE_URL_TEST", "postgresql://plataforma:plataforma@127.0.0.1:5432/plataforma_test_correo_huesped")
EMPRESA = "EMP-SINTETICA-001"
HOY = avisos.ahora_hotel().date()


def a_las(hora, dias=0):
    return datetime.combine(HOY + timedelta(days=dias), time(hora), tzinfo=avisos.ZONA_HOTEL)


class BuzonFalso:
    def __init__(self, fallas=0):
        self.enviados, self.fallas = [], fallas

    def enviar(self, asunto, cuerpo, destinos=None, html=None):
        if self.fallas:
            self.fallas -= 1
            raise RuntimeError("smtp caído")
        self.enviados.append((asunto, cuerpo, destinos))


class CorreoHuespedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        migracion.aplicar_migraciones(URL_TEST)
        cls.app = crear_app(configuracion=Configuracion(
            host="127.0.0.1", puerto=0, database_url=URL_TEST, cookie_segura=False,
            origen_front=None, admin_usuario="admin_ch", admin_clave="Clave123!"))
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
                "ajustes, usuarios CASCADE")
            c.execute("INSERT INTO usuarios (id, nombre, clave_hash, rol, empresa_id, activo) VALUES "
                      "('USR-CH-ADMIN', 'admin_ch', %s, 'administrador', %s, true), "
                      "('USR-CH-RECEP', 'recep_ch', %s, 'recepcion', %s, true)", (h, EMPRESA, h, EMPRESA))
            for n in (1, 2):
                c.execute("INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad, estado_operativo, "
                          "estado_preparacion, en_inventario) VALUES (%s, 'EST-1', 'doble', 3, 'disponible', "
                          "'limpia', true)", (f"HAB-CH{n}",))
                c.execute("INSERT INTO excepciones_precio (id, habitacion_id, fecha_desde, fecha_hasta, precio_clp, "
                          "motivo, activa) VALUES (%s, %s, %s, %s, 55000, 'base', true)",
                          (f"EXC-CH{n}", f"HAB-CH{n}", HOY - timedelta(days=2), HOY + timedelta(days=60)))
            c.commit()
        self.admin, self.recep = self._login("admin_ch"), self._login("recep_ch")

    def _login(self, usuario):
        c = TestClient(self.app)
        self.assertEqual(c.post("/sesion", json={"usuario": usuario, "clave": "Clave123!"}).status_code, 200)
        return c

    def _h(self):
        type(self)._n += 1
        return {"Idempotency-Key": f"correo-h-{self._n}-xxxxxxxxxxxx"}

    def _encender(self, **valor):
        r = self.admin.put("/hotel/ajustes/correo_huesped", headers=self._h(), json=valor)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["valor"]

    def _reservar(self, habitacion="HAB-CH1", desde=3, correo="ana@example.com", documento="AB1000001", **extra):
        # El contacto se guarda por documento: dos personas distintas llevan documentos distintos.
        huesped = {"nombre": "Ana Prueba", "documento": documento, "documento_tipo": "pasaporte"}
        if correo:
            huesped["correo"] = correo
        r = self.recep.post("/hotel/reservas", headers=self._h(), json={
            "habitacion_id": habitacion, "inicio": str(HOY + timedelta(days=desde)),
            "fin": str(HOY + timedelta(days=desde + 2)), "personas": 2, "huesped": huesped, **extra})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["reserva_id"]

    def _sql(self, consulta, *parametros):
        with psycopg.connect(URL_TEST) as c:
            cursor = c.execute(consulta, parametros)
            return cursor.fetchall() if cursor.description else None

    def _procesar(self, buzon, ahora=None):
        return correo_huesped.procesar(URL_TEST, EMPRESA, ahora=ahora, buzon=buzon)

    def test_nace_apagado(self):
        self._reservar()
        buzon = BuzonFalso()
        self.assertEqual(self._procesar(buzon), {"enviados": 0, "fallidos": 0})
        self.assertEqual(buzon.enviados, [])

    def test_solo_la_administracion_lo_enciende(self):
        r = self.recep.put("/hotel/ajustes/correo_huesped", headers=self._h(), json={"confirmacion": True})
        self.assertEqual(r.status_code, 403, r.text)
        malo = self.admin.put("/hotel/ajustes/correo_huesped", headers=self._h(), json={"confirmacion": "sí"})
        self.assertGreaterEqual(malo.status_code, 400)

    def test_la_confirmacion_sale_una_sola_vez_y_queda_en_la_ficha(self):
        self._encender(confirmacion=True)
        rid = self._reservar()
        buzon = BuzonFalso()
        self.assertEqual(self._procesar(buzon)["enviados"], 1)
        self.assertEqual(self._procesar(buzon)["enviados"], 0)
        self.assertEqual(len(buzon.enviados), 1)
        _, texto, destinos = buzon.enviados[0]
        self.assertEqual(destinos, ["ana@example.com"])
        self.assertIn("$110.000", texto)
        self.assertIn("\nCancelación gratuita", texto)
        historial = self.recep.get(f"/hotel/reservas/{rid}/mensajes").json()["historial"]
        self.assertEqual((historial[0]["plantilla"], historial[0]["estado"]), ("confirmacion", "enviado"))

    def test_encenderla_no_escribe_a_quien_ya_habia_reservado(self):
        self._reservar()
        self._encender(confirmacion=True)
        buzon = BuzonFalso()
        self._procesar(buzon)
        self.assertEqual(buzon.enviados, [])

    def test_guardar_de_nuevo_no_mueve_la_fecha_de_encendido(self):
        primera = self._encender(confirmacion=True)["confirmacion_desde"]
        self.assertTrue(primera)
        self.assertEqual(self._encender(confirmacion=True, recordatorio=True)["confirmacion_desde"], primera)
        self.assertIsNone(self._encender(confirmacion=False)["confirmacion_desde"])

    def test_no_salen_sin_correo_canceladas_de_agencia_ni_de_la_carga_de_apertura(self):
        self._encender(confirmacion=True)
        self._reservar(desde=3, correo=None, documento="AB2000002")
        cancelada = self._reservar(desde=6)
        self._sql("UPDATE reservas SET estado = 'cancelada' WHERE id = %s", cancelada)
        self._reservar(desde=9, canal="ota", monto_agencia_clp=120_000)
        cargada = self._reservar(desde=12)
        self._sql("UPDATE claves_idempotencia SET clave = 'apertura:rsv:X1' WHERE cuerpo_respuesta->>'reserva_id' = %s",
                  cargada)
        buzon = BuzonFalso()
        self._procesar(buzon)
        self.assertEqual(buzon.enviados, [])

    def test_si_recepcion_ya_lo_envio_a_mano_no_se_repite(self):
        self._encender(confirmacion=True)
        rid = self._reservar()
        with psycopg.connect(URL_TEST) as c:
            mensajes_huesped.enviar_por_correo(c, EMPRESA, rid, "confirmacion", "recep_ch", buzon=BuzonFalso())
            c.commit()
        buzon = BuzonFalso()
        self._procesar(buzon)
        self.assertEqual(buzon.enviados, [])

    def test_un_error_se_reintenta_con_espera_y_no_duplica(self):
        self._encender(confirmacion=True)
        self._reservar()
        buzon, ahora = BuzonFalso(fallas=1), avisos.ahora_hotel()
        self.assertEqual(self._procesar(buzon, ahora)["fallidos"], 1)
        self.assertEqual(self._procesar(buzon, ahora + timedelta(minutes=1)), {"enviados": 0, "fallidos": 0})
        self.assertEqual(self._procesar(buzon, ahora + timedelta(minutes=3))["enviados"], 1)
        self.assertEqual(self._procesar(buzon, ahora + timedelta(hours=3))["enviados"], 0)
        self.assertEqual(len(buzon.enviados), 1)

    def test_agotados_los_intentos_avisa_en_lo_que_necesita_atencion(self):
        self._encender(confirmacion=True)
        rid = self._reservar()
        buzon, ahora = BuzonFalso(fallas=99), avisos.ahora_hotel()
        for vuelta in range(8):
            self._procesar(buzon, ahora + timedelta(hours=3 * vuelta))
        self.assertEqual(self._sql("SELECT estado, intentos FROM correos_automaticos"), [("agotado", 5)])
        historial = self.recep.get(f"/hotel/reservas/{rid}/mensajes").json()["historial"]
        self.assertEqual([h["estado"] for h in historial], ["fallido"])
        with psycopg.connect(URL_TEST) as c:
            self.assertEqual([p["id"] for p in correo_huesped.sin_enviar(c)], [rid])
            mensajes_huesped.enviar_por_correo(c, EMPRESA, rid, "confirmacion", "recep_ch", buzon=BuzonFalso())
            self.assertEqual(correo_huesped.sin_enviar(c), [])

    def test_un_envio_interrumpido_no_se_repite_y_queda_para_revisar(self):
        self._encender(confirmacion=True)
        rid = self._reservar()
        ahora = avisos.ahora_hotel()
        self._sql("INSERT INTO correos_automaticos (plantilla, referencia, empresa_id, reserva_id, estado, "
                  "actualizado_en) VALUES ('confirmacion', %s, %s, %s, 'enviando', %s)",
                  rid, EMPRESA, rid, ahora - timedelta(hours=1))
        buzon = BuzonFalso()
        self._procesar(buzon, ahora)
        self.assertEqual(buzon.enviados, [])
        self.assertEqual(self._sql("SELECT estado FROM correos_automaticos"), [("agotado",)])

    def test_el_recordatorio_sale_el_dia_antes_y_en_horario_de_dia(self):
        self._encender(recordatorio=True)
        self._reservar(desde=3)
        self._reservar(habitacion="HAB-CH2", desde=3, correo="luis@example.com", documento="AB2000002",
                       canal="ota", monto_agencia_clp=90_000)
        buzon = BuzonFalso()
        for ahora in (a_las(12, 1), a_las(8, 2), a_las(22, 2)):
            self._procesar(buzon, ahora)
        self.assertEqual(buzon.enviados, [])
        self._procesar(buzon, a_las(10, 2))
        self._procesar(buzon, a_las(11, 2))
        self.assertEqual(sorted(e[2][0] for e in buzon.enviados), ["ana@example.com", "luis@example.com"])

    def test_quien_reservo_hoy_para_manana_no_recibe_recordatorio(self):
        self._encender(recordatorio=True)
        self._reservar(desde=1)
        buzon = BuzonFalso()
        self._procesar(buzon, a_las(12))
        self.assertEqual(buzon.enviados, [])

    def test_un_grupo_recibe_un_solo_correo_con_todas_sus_habitaciones(self):
        self._encender(confirmacion=True, recordatorio=True)
        r = self.recep.post("/hotel/grupos", headers=self._h(), json={
            "titular": {"nombre": "Ana Prueba", "documento": "12.345.678-5", "documento_tipo": "rut",
                        "correo": "ana@example.com"},
            "habitaciones": [{"habitacion_id": f"HAB-CH{n}", "inicio": str(HOY + timedelta(days=3)),
                              "fin": str(HOY + timedelta(days=5)), "adultos": 2, "titular_aloja": n == 1}
                             for n in (1, 2)]})
        self.assertEqual(r.status_code, 201, r.text)
        buzon = BuzonFalso()
        self._procesar(buzon)
        self._procesar(buzon)
        self.assertEqual(len(buzon.enviados), 1)
        self.assertIn("2 habitaciones", buzon.enviados[0][0])
        self.assertIn("$220.000", buzon.enviados[0][1])
        self._procesar(buzon, a_las(12, 2))
        self.assertEqual(len(buzon.enviados), 2)

    def test_lo_envia_el_mismo_proceso_que_despacha_los_avisos(self):
        self._encender(confirmacion=True)
        self._reservar()
        buzon = BuzonFalso()
        despachador = avisos.Despachador([], URL_TEST, empresa_id=EMPRESA)
        with mock.patch("servicio.correo.buzon_envio_activo", return_value=buzon), \
                mock.patch.object(despachador, "despachar_seguro"):
            despachador.ciclo()
            despachador.ciclo()
        self.assertEqual([e[2] for e in buzon.enviados], [["ana@example.com"]])

    def test_sin_buzon_configurado_no_sale_nada_ni_gasta_intentos(self):
        self._encender(confirmacion=True)
        self._reservar()
        self.assertEqual(self._procesar(None), {"enviados": 0, "fallidos": 0})
        self.assertEqual(self._sql("SELECT count(*) FROM correos_automaticos"), [(0,)])


if __name__ == "__main__":
    unittest.main()
