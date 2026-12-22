import unittest
from datetime import date, datetime, time, timedelta

from hotel_inventario.dominio import EstadoReserva, Huesped, PoliticaCancelacion, TipoCargo
from hotel_inventario.empresa import EMPRESA_FIJA
from hotel_inventario.servicio import (
    AGENCIA_EXTERNA,
    DENTRO_DE_PLAZO,
    HORA_LLEGADA,
    SIN_COSTO,
    SIN_DEFINIR,
    NoLlegadaPrematura,
    ReservaNoCancelable,
    hotel_sintetico,
    penalidad_de_cancelacion,
    penalidad_de_no_llegada,
)

EMPRESA = EMPRESA_FIJA.id
INICIO = date(2026, 11, 10)
FIN = date(2026, 11, 12)
HUESPED = Huesped(nombre="Huésped Sintético Uno", documento="DOC-SINT-0001")
LLEGADA = datetime.combine(INICIO, HORA_LLEGADA)
TARIFA_PRIMERA_NOCHE = 50_000  # tarifa de HAB-SINT-101 en hotel_sintetico()


def reservar_101(servicio):
    resultado = servicio.reservar(EMPRESA, "HAB-SINT-101", INICIO, FIN, HUESPED)
    assert resultado.confirmada, resultado.motivo
    return resultado.reserva.id


class CancelacionTest(unittest.TestCase):
    def test_cancelar_exactamente_24_horas_antes_no_genera_cargo(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        resultado = servicio.cancelar(EMPRESA, reserva_id, LLEGADA - timedelta(hours=24))
        self.assertIsNone(resultado.cargo)
        self.assertEqual(servicio.cuenta(EMPRESA, reserva_id), ())

    def test_cancelar_mas_de_24_horas_antes_no_genera_cargo(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        resultado = servicio.cancelar(EMPRESA, reserva_id, LLEGADA - timedelta(days=5))
        self.assertIsNone(resultado.cargo)
        self.assertEqual(servicio.saldo_clp(EMPRESA, reserva_id), 0)

    def test_cancelar_menos_de_24_horas_antes_carga_la_primera_noche(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        resultado = servicio.cancelar(EMPRESA, reserva_id, LLEGADA - timedelta(hours=23, minutes=59))
        self.assertIsNotNone(resultado.cargo)
        self.assertIs(resultado.cargo.tipo, TipoCargo.CARGO)
        self.assertEqual(resultado.cargo.monto_clp, TARIFA_PRIMERA_NOCHE)
        self.assertEqual(servicio.saldo_clp(EMPRESA, reserva_id), TARIFA_PRIMERA_NOCHE)

    def test_la_reserva_cancelada_libera_la_unidad(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        servicio.cancelar(EMPRESA, reserva_id, LLEGADA - timedelta(days=5))
        disponibles = {u.id for u in servicio.consultar_disponibilidad(EMPRESA, INICIO, FIN, 1)}
        self.assertIn("HAB-SINT-101", disponibles)

    def test_no_se_puede_cancelar_dos_veces(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        servicio.cancelar(EMPRESA, reserva_id, LLEGADA - timedelta(days=5))
        with self.assertRaises(ReservaNoCancelable):
            servicio.cancelar(EMPRESA, reserva_id, LLEGADA - timedelta(days=5))


class PoliticaCancelacionTest(unittest.TestCase):
    """La penalidad sale de la política congelada en la reserva (decisión 2026-12-21)."""

    TARDE = LLEGADA - timedelta(hours=1)

    @staticmethod
    def politica(**cambios):
        base = {"horas_sin_cargo": 24, "penalidad_tipo": "porcentaje", "penalidad_valor": 100, "total_clp": 165000}
        return PoliticaCancelacion(**{**base, **cambios})

    def costo(self, ahora=None, **cambios):
        return penalidad_de_cancelacion(INICIO, ahora or self.TARDE, 55000, self.politica(**cambios))

    def test_porcentaje_sobre_el_total(self):
        p = self.costo()
        self.assertEqual((p.monto_clp, p.concepto), (165000, "Cancelación fuera de plazo: 100 % de la reserva"))
        self.assertEqual(self.costo(penalidad_valor=50).monto_clp, 82500)
        self.assertEqual(self.costo(penalidad_valor=33, total_clp=100001).monto_clp, 33000)

    def test_primera_noche_y_monto_fijo(self):
        self.assertEqual(self.costo(penalidad_tipo="primera_noche", penalidad_valor=None).monto_clp, 55000)
        self.assertEqual(self.costo(penalidad_tipo="monto", penalidad_valor=20000).monto_clp, 20000)

    def test_nunca_supera_el_total(self):
        self.assertEqual(self.costo(penalidad_valor=150).monto_clp, 165000)
        self.assertEqual(self.costo(penalidad_tipo="monto", penalidad_valor=900000).monto_clp, 165000)

    def test_plazo_configurado_y_limite_exacto(self):
        limite = LLEGADA - timedelta(hours=48)
        justo = self.costo(limite, horas_sin_cargo=48)
        self.assertEqual((justo.monto_clp, justo.sin_cobro, justo.sin_cargo_hasta), (0, DENTRO_DE_PLAZO, limite))
        self.assertEqual(self.costo(limite + timedelta(minutes=1), horas_sin_cargo=48).monto_clp, 165000)

    def test_el_plazo_se_cuenta_hasta_la_hora_de_llegada_de_la_reserva(self):
        a_las_16 = datetime.combine(INICIO, time(16, 0))
        self.assertEqual(self.costo(a_las_16 - timedelta(hours=24), hora_llegada=time(16, 0)).monto_clp, 0)
        self.assertEqual(self.costo(a_las_16 - timedelta(hours=24)).monto_clp, 165000)

    def test_sin_definir_no_cobra(self):
        for cambios in ({"penalidad_tipo": None}, {"horas_sin_cargo": None}, {"penalidad_valor": None}):
            p = self.costo(**cambios)
            self.assertEqual((p.monto_clp, p.sin_cobro), (0, SIN_DEFINIR), cambios)
        self.assertEqual(self.costo(penalidad_valor=0).sin_cobro, SIN_COSTO)

    def test_agencia_externa_no_cobra(self):
        p = self.costo(exenta=True)
        self.assertEqual((p.monto_clp, p.sin_cobro), (0, AGENCIA_EXTERNA))

    def test_cancelar_asienta_la_politica_y_perdonar_no_asienta_nada(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        r = servicio.cancelar(EMPRESA, reserva_id, self.TARDE, politica=self.politica())
        self.assertEqual(r.cargo.monto_clp, 165000)
        self.assertEqual(servicio.saldo_clp(EMPRESA, reserva_id), 165000)

        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        r = servicio.cancelar(EMPRESA, reserva_id, self.TARDE, politica=self.politica(), perdonar=True)
        self.assertEqual((r.cargo, r.penalidad.monto_clp), (None, 165000))
        self.assertEqual(servicio.cuenta(EMPRESA, reserva_id), ())

class NoLlegoTest(unittest.TestCase):
    """No-show (decisión 2026-12-21): desde el día siguiente, con su propia política."""

    DIA_SIGUIENTE = datetime.combine(INICIO + timedelta(days=1), time(0, 1))

    @staticmethod
    def politica(**cambios):
        base = {"horas_sin_cargo": None, "penalidad_tipo": "porcentaje", "penalidad_valor": 100, "total_clp": 165000}
        return PoliticaCancelacion(**{**base, **cambios})

    def test_solo_desde_el_dia_siguiente(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        with self.assertRaises(NoLlegadaPrematura):
            servicio.marcar_no_llego(EMPRESA, reserva_id, datetime.combine(INICIO, time(23, 59)))
        r = servicio.marcar_no_llego(EMPRESA, reserva_id, self.DIA_SIGUIENTE, politica=self.politica())
        self.assertIs(r.reserva.estado, EstadoReserva.NO_LLEGO)
        self.assertEqual((r.cargo.concepto, r.cargo.monto_clp), ("No llegó: 100 % de la reserva", 165000))
        self.assertIn("HAB-SINT-101", {u.id for u in servicio.consultar_disponibilidad(EMPRESA, INICIO, FIN, 1)})
        for operacion in (servicio.marcar_no_llego, servicio.cancelar):
            with self.assertRaises(ReservaNoCancelable):
                operacion(EMPRESA, reserva_id, self.DIA_SIGUIENTE)

    def test_montos(self):
        casos = (({}, 165000), ({"penalidad_valor": 50}, 82500), ({"penalidad_valor": 200}, 165000),
                 ({"penalidad_tipo": "primera_noche", "penalidad_valor": None}, 55000),
                 ({"penalidad_tipo": "monto", "penalidad_valor": 20000}, 20000))
        for cambios, monto in casos:
            self.assertEqual(penalidad_de_no_llegada(55000, self.politica(**cambios)).monto_clp, monto, cambios)
        self.assertEqual(penalidad_de_no_llegada(55000).monto_clp, 55000)
        for cambios, motivo in (({"exenta": True}, AGENCIA_EXTERNA), ({"penalidad_tipo": None}, SIN_DEFINIR),
                                ({"penalidad_valor": None}, SIN_DEFINIR), ({"penalidad_valor": 0}, SIN_COSTO)):
            p = penalidad_de_no_llegada(55000, self.politica(**cambios))
            self.assertEqual((p.monto_clp, p.sin_cobro), (0, motivo), cambios)

    def test_perdonar_no_asienta_cargo(self):
        servicio = hotel_sintetico()
        reserva_id = reservar_101(servicio)
        r = servicio.marcar_no_llego(EMPRESA, reserva_id, self.DIA_SIGUIENTE, politica=self.politica(), perdonar=True)
        self.assertEqual((r.cargo, r.penalidad.monto_clp, servicio.cuenta(EMPRESA, reserva_id)), (None, 165000, ()))


if __name__ == "__main__":
    unittest.main()
