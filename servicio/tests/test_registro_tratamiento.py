"""Requisito 3.2: existe un registro de tratamiento con las diez categorías y
cada una tiene responsable y plazo (SEC-002, PR01 a PR10, FR-006).

Además ata el registro al código, para que no quede desactualizado en silencio:
- «quién puede verlo» = los roles que las rutas aplican hoy;
- cada tabla de las migraciones está clasificada una sola vez;
- el documento generado coincide con el registro.
Sin base de datos.
"""
import re
import unittest
from pathlib import Path

from servicio import registro_tratamiento as rt
from servicio import roles

RAIZ = Path(__file__).resolve().parents[2]
NOMBRES = {
    "PR01": "Identidad del huésped",
    "PR02": "Contacto y conversaciones",
    "PR03": "Restricciones alimentarias",
    "PR04": "Datos del personal",
    "PR05": "Pagos y facturas",
    "PR06": "Consentimientos",
    "PR07": "Registros de acceso",
    "PR08": "Fotos de tareas",
    "PR09": "Credenciales de integración",
    "PR10": "Datos publicitarios",
}


def tablas_de_las_migraciones() -> set[str]:
    creadas, borradas = set(), set()
    for ruta in sorted((RAIZ / "servicio" / "migraciones").glob("*.sql")):
        sql = ruta.read_text(encoding="utf-8")
        creadas |= set(re.findall(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)", sql, re.I))
        borradas |= set(re.findall(r"DROP TABLE (?:IF EXISTS )?(\w+)", sql, re.I))
        for viejo, nuevo in re.findall(r"ALTER TABLE (?:IF EXISTS )?(\w+) RENAME TO (\w+)", sql, re.I):
            borradas.add(viejo)
            creadas.add(nuevo)
    return creadas - borradas


class DiezCategoriasTest(unittest.TestCase):
    def test_las_diez_con_responsable_y_plazo(self):
        self.assertEqual({c.id: c.nombre for c in rt.CATEGORIAS}, NOMBRES)
        self.assertEqual([c.id for c in rt.CATEGORIAS], sorted(NOMBRES))
        for c in rt.CATEGORIAS:
            with self.subTest(categoria=c.id):
                self.assertIn(c.responsable, roles.ROLES_VALIDOS)
                for campo in ("datos", "finalidad", "quien_ve_detalle", "encargados", "plazo",
                              "fundamento_plazo", "borrado_hoy", "como_se_borra"):
                    self.assertTrue(getattr(c, campo).strip(), campo)

    def test_quien_ve_son_roles_reales(self):
        for c in rt.CATEGORIAS:
            with self.subTest(categoria=c.id):
                self.assertLessEqual(set(c.quien_ve), set(roles.ROLES_VALIDOS))
                self.assertEqual(len(c.quien_ve), len(set(c.quien_ve)))

    def test_nada_queda_aprobado_sin_decision_del_propietario(self):
        # El registro es propuesta hasta que el propietario firme (D16). Quien
        # marque una categoría como aprobada debe dejar fecha y quién.
        for c in rt.CATEGORIAS:
            if c.aprobado is not None:
                self.assertRegex(c.aprobado, r"^\d{4}-\d{2}-\d{2} · .+")


class CoincideConElCodigoTest(unittest.TestCase):
    """Si cambia quién accede a un dato, la prueba obliga a actualizar el registro."""

    DUENO = {roles.DUENO}  # lee todo lo que lee la administración del hotel

    def _ve(self, id_):
        return set(rt.categoria(id_).quien_ve)

    def test_identidad_del_huesped(self):
        from servicio.rutas import grupos, hotel
        self.assertEqual(self._ve("PR01"), set(hotel.ROLES_DOCUMENTO_HUESPED) | self.DUENO)
        self.assertEqual(set(grupos.ROLES_DOCUMENTO_HUESPED), set(hotel.ROLES_DOCUMENTO_HUESPED))

    def test_contacto_y_conversaciones(self):
        from servicio import agente, canal_publico, leads
        from servicio.rutas import mensajes
        for conjunto in (canal_publico.ROLES_GESTION, agente.ROLES_GESTION, leads.ROLES_GESTION,
                         mensajes.ROLES_MENSAJES):
            self.assertEqual(self._ve("PR02"), set(conjunto) | self.DUENO)

    def test_datos_del_personal(self):
        self.assertEqual(self._ve("PR04"), set(roles.ROLES_ADMIN_PLATAFORMA | roles.ROLES_APROBADORES) | self.DUENO)

    def test_pagos(self):
        from servicio import clientes, cobro
        self.assertEqual(self._ve("PR05"), set(cobro.ROLES_PAGO_MANUAL) | self.DUENO)
        self.assertEqual(set(clientes.ROLES_GESTION), set(cobro.ROLES_PAGO_MANUAL))

    def test_fotos_de_tareas(self):
        from servicio.rutas import operacion
        self.assertEqual(self._ve("PR08"), set(operacion.ROLES_OPERACION) | self.DUENO)

    def test_la_administracion_de_plataforma_no_ve_datos_de_huespedes(self):
        for id_ in ("PR01", "PR02", "PR03", "PR05", "PR08"):
            self.assertNotIn(roles.ADMIN_PLATAFORMA, self._ve(id_))


class InventarioDeTablasTest(unittest.TestCase):
    def test_cada_tabla_clasificada_una_sola_vez(self):
        en_categorias = [t for c in rt.CATEGORIAS for t in c.tablas]
        repetidas = {t for t in en_categorias if en_categorias.count(t) > 1}
        self.assertEqual(repetidas, set(), "tabla en dos categorías")
        self.assertEqual(set(en_categorias) & rt.TABLAS_SIN_DATOS_DIRECTOS, set(), "tabla con y sin datos")

        clasificadas = set(en_categorias) | rt.TABLAS_SIN_DATOS_DIRECTOS
        existentes = tablas_de_las_migraciones()
        self.assertEqual(
            existentes - clasificadas, set(),
            "tabla nueva sin clasificar: súmala a una categoría o a TABLAS_SIN_DATOS_DIRECTOS",
        )
        self.assertEqual(clasificadas - existentes, set(), "el registro nombra una tabla que no existe")

    def test_las_categorias_sin_tablas_lo_dicen(self):
        for c in rt.CATEGORIAS:
            if not c.tablas and not c.fuera_de_la_base:
                with self.subTest(categoria=c.id):
                    self.assertRegex(c.datos, r"(?i)no (se recogen|se registran|hay un campo)")


class DocumentoTest(unittest.TestCase):
    def test_documento_al_dia(self):
        actual = rt.RUTA_DOCUMENTO.read_text(encoding="utf-8")
        self.assertEqual(actual, rt.markdown(), "regenera con: python -m servicio.registro_tratamiento")

    def test_documento_muestra_responsable_y_plazo_de_cada_una(self):
        texto = rt.markdown()
        for c in rt.CATEGORIAS:
            fila = next(l for l in texto.splitlines() if l.startswith(f"| {c.id} · "))
            self.assertIn(f"`{c.responsable}`", fila)
            self.assertIn(c.plazo.replace("|", "\\|"), fila)


if __name__ == "__main__":
    unittest.main()
