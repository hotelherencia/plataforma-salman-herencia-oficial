"""Requisito 4.1 (#530): la ficha de la habitación registra camas, baño y
equipamiento (spec-hotel-operacion-v1 §2.1–2.3 y §2.6). HTTP contra
PostgreSQL real con el mismo aislamiento que test_operacion_mantenedor; datos
100% sintéticos."""
import unittest

from servicio.tests.test_operacion_mantenedor import BaseOperacion, _habitacion, iso

RUTA = "/hotel/habitaciones/HAB-F-1"
FICHA = {"camas": "1 de 2 plazas y 1 de 1 plaza", "bano": "privado", "equipamiento": ["TV cable", "WiFi"]}


class FichaHabitacionTest(BaseOperacion):
    def semilla(self, conexion):
        _habitacion(conexion, "HAB-F-1")

    def ficha(self, cliente=None, ruta=RUTA):
        respuesta = (cliente or self.admin).get(ruta)
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        return {campo: respuesta.json()[campo] for campo in ("camas", "bano", "equipamiento")}

    def guardar(self, cuerpo, ruta=RUTA, **cabeceras):
        return self.admin.put(ruta, json={"tipo": "doble", "capacidad": 2, **cuerpo},
                              headers={**self.clave(), **cabeceras})

    def auditoria(self, recurso="HAB-F-1"):
        return [f[0] for f in self.sql("SELECT resultado FROM auditoria WHERE accion = 'habitacion' "
                                       "AND recurso = %s ORDER BY creado_en, id", (recurso,))]

    def test_una_habitacion_existente_nace_sin_datos_de_ficha(self):
        self.assertEqual(self.ficha(), {"camas": None, "bano": None, "equipamiento": None})

    def test_alta_con_ficha_normaliza_y_audita(self):
        r = self.guardar({"camas": "  2 de 1 plaza ", "bano": "compartido",
                          "equipamiento": [" TV cable", "WiFi", "wifi", "  ", "Calefacción"]},
                         ruta="/hotel/habitaciones/HAB-F-NUEVA", **{"If-None-Match": "*"})
        self.assertEqual(r.status_code, 200, r.text)
        cuerpo = r.json()
        self.assertTrue(cuerpo["creada"])
        esperado = {"camas": "2 de 1 plaza", "bano": "compartido", "equipamiento": ["TV cable", "WiFi", "Calefacción"]}
        self.assertEqual({c: cuerpo[c] for c in esperado}, esperado)
        self.assertEqual(self.ficha(ruta="/hotel/habitaciones/HAB-F-NUEVA"), esperado)
        self.assertEqual(self.auditoria("HAB-F-NUEVA"), [
            "creada tipo=doble capacidad=2 camas=2 de 1 plaza bano=compartido "
            "equipamiento=TV cable, WiFi, Calefacción"
        ])

    def test_alta_sin_ficha_conserva_la_auditoria_de_siempre(self):
        r = self.guardar({}, ruta="/hotel/habitaciones/HAB-F-SOLA", **{"If-None-Match": "*"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["cambios"], {"tipo": [None, "doble"], "capacidad": [None, 2]})
        self.assertEqual(self.auditoria("HAB-F-SOLA"), ["creada tipo=doble capacidad=2"])

    def test_completar_la_ficha_de_una_habitacion_existente(self):
        r = self.guardar(FICHA)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["cambios"], {
            "camas": [None, FICHA["camas"]], "bano": [None, "privado"], "equipamiento": [None, ["TV cable", "WiFi"]],
        })
        self.assertEqual(self.ficha(), FICHA)
        self.assertEqual(self.auditoria(), [
            "editada camas: —→1 de 2 plazas y 1 de 1 plaza; bano: —→privado; equipamiento: —→TV cable, WiFi"
        ])

    def test_campo_ausente_no_cambia_y_null_lo_borra(self):
        self.guardar(FICHA)
        # quien solo envía tipo y capacidad (clientes previos) no pierde la ficha
        r = self.guardar({})
        self.assertEqual(r.json()["cambios"], {})
        self.assertEqual(self.ficha(), FICHA)
        # null, texto vacío y lista vacía borran el dato; lo no enviado se mantiene
        r = self.guardar({"camas": None, "equipamiento": []})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["cambios"], {"camas": [FICHA["camas"], None],
                                               "equipamiento": [["TV cable", "WiFi"], None]})
        self.assertEqual(self.ficha(), {"camas": None, "bano": "privado", "equipamiento": None})
        self.guardar({"camas": "   ", "bano": None})
        self.assertEqual(self.ficha(), {"camas": None, "bano": None, "equipamiento": None})
        self.assertEqual(self.auditoria()[-2], "editada camas: 1 de 2 plazas y 1 de 1 plaza→—; equipamiento: TV cable, WiFi→—")

    def test_editar_la_ficha_no_toca_tipo_capacidad_ni_reservas(self):
        self.reservar("HAB-F-1", iso(5), iso(7))
        antes = self.sql("SELECT tipo, capacidad, estado_operativo FROM habitaciones WHERE id = 'HAB-F-1'")
        reservas = self.sql("SELECT habitacion_id, inicio, fin, estado, tarifa_noche_aceptada_clp FROM reservas")
        self.assertEqual(self.guardar(FICHA).status_code, 200)
        self.assertEqual(self.sql("SELECT tipo, capacidad, estado_operativo FROM habitaciones WHERE id = 'HAB-F-1'"), antes)
        self.assertEqual(self.sql("SELECT habitacion_id, inicio, fin, estado, tarifa_noche_aceptada_clp FROM reservas"),
                         reservas)

    def test_validaciones(self):
        casos = (
            {"bano": "exterior"},
            {"camas": "x" * 121},
            {"equipamiento": ["x" * 41]},
            {"equipamiento": [f"item {n}" for n in range(21)]},
            {"equipamiento": "TV cable"},
        )
        for cuerpo in casos:
            with self.subTest(cuerpo=cuerpo):
                self.assertEqual(self.guardar(cuerpo).status_code, 422)
        self.assertEqual(self.ficha(), {"camas": None, "bano": None, "equipamiento": None})
        # 20 elementos (repetidos aparte) es el tope admitido
        r = self.guardar({"equipamiento": [f"item {n}" for n in range(20)] + ["ITEM 0"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(self.ficha()["equipamiento"]), 20)

    def test_misma_clave_con_otra_ficha_es_conflicto(self):
        clave = {"Idempotency-Key": "ficha-unica"}
        base = {"tipo": "doble", "capacidad": 2}
        self.assertEqual(self.admin.put(RUTA, json={**base, "camas": "1 de 2 plazas"}, headers=clave).status_code, 200)
        # repetir el mismo cuerpo devuelve lo mismo; un cuerpo distinto con la misma clave, 409
        self.assertEqual(self.admin.put(RUTA, json={**base, "camas": "1 de 2 plazas"}, headers=clave).status_code, 200)
        self.assertEqual(self.admin.put(RUTA, json={**base, "camas": None}, headers=clave).status_code, 409)
        self.assertEqual(self.ficha()["camas"], "1 de 2 plazas")

    def test_todos_los_roles_leen_la_ficha_y_solo_la_administracion_la_edita(self):
        self.guardar(FICHA)
        for usuario, clave in (("recepcion1", "clave-recepcion"), ("caja1", "clave-caja")):
            cliente = self.login(usuario, clave)
            with self.subTest(rol=usuario):
                self.assertEqual(cliente.put(RUTA, json={"tipo": "doble", "capacidad": 2, "bano": "compartido"},
                                             headers=self.clave()).status_code, 403)
                self.assertEqual(self.ficha(cliente), FICHA)
        self.assertEqual(self.ficha(), FICHA)

    def test_el_inventario_lista_la_ficha(self):
        self.guardar(FICHA)
        item = next(h for h in self.admin.get("/hotel/habitaciones").json()["habitaciones"]
                    if h["habitacion_id"] == "HAB-F-1")
        self.assertEqual({c: item[c] for c in FICHA}, FICHA)


if __name__ == "__main__":
    unittest.main()
