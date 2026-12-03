"""Requisito: ninguna clave, número de tarjeta ni dato personal innecesario
queda en el código, en los registros ni en lo que se envía a la IA; una
revisión automática bloquea la entrega que contenga una clave.

Sin base de datos ni red externa. Las claves y tarjetas de prueba se arman en
tiempo de ejecución (concatenando) para que el propio archivo no las
contenga literalmente: si no, la revisión del repositorio lo bloquearía.
"""
import io
import json
import logging
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from servicio import agente, observabilidad, privacidad
from servicio.modelo_http import ModeloHttp
from servicio.tests.test_modelo_http import ServidorStub

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "scripts"))
import revisar_datos_sensibles  # noqa: E402

_AZ = "q7Lm2Xv9Rt4Kp8Zw3Nb6Hc1Jd5Fg0Ys"  # relleno de aspecto aleatorio


def clave_google() -> str:
    return "AI" + "za" + (_AZ + "Ab_-9")[:35]


def clave_openai() -> str:
    return "s" + "k-proj-" + _AZ


def url_railway() -> str:
    return "postgresql://postgres:" + _AZ[:20] + "@monorail.proxy.rlwy.net:41234/railway"


def tarjeta_valida(prefijo: str = "4539", largo: int = 16) -> str:
    """Número con dígito Luhn correcto (no es de nadie: se calcula aquí)."""
    cuerpo = (prefijo + "1488" * 5)[: largo - 1]
    for dv in "0123456789":
        if privacidad.luhn_valido(cuerpo + dv):
            return cuerpo + dv
    raise AssertionError


def rut_persona() -> str:
    cuerpo = 15_384_627
    return f"{cuerpo:,}".replace(",", ".") + "-" + privacidad.dv_rut(cuerpo)


class RedactarTest(unittest.TestCase):
    """`redactar` conserva el comportamiento que tenía en agente (NFR-A03)."""

    def test_mismo_resultado_que_antes(self):
        casos = {
            "escribe a ana.perez@gmail.com o al +56 9 1234 5678": "escribe a [correo] o al [teléfono]",
            "mi celular 912345678": "mi celular [teléfono]",
            "RUT 12.345.678-5 y 12345678-5": "RUT [rut] y [rut]",
            "tarjeta 4111 1111 1111 1111": "tarjeta [tarjeta]",
            "del 2026-12-20 al 2026-12-22 para 2 personas": "del 2026-12-20 al 2026-12-22 para 2 personas",
        }
        for entrada, esperado in casos.items():
            self.assertEqual(privacidad.redactar(entrada), esperado)
            self.assertEqual(agente.redactar(entrada), esperado)

    def test_vacio_e_idempotente(self):
        self.assertEqual(privacidad.redactar(""), "")
        una = privacidad.sanear("correo ana@x.cl, clave=" + _AZ)
        self.assertEqual(privacidad.sanear(una), una)


class QuitarClavesTest(unittest.TestCase):
    def test_formatos_conocidos(self):
        for secreto in (
            clave_google(), clave_openai(), "GOC" + "SPX-" + _AZ, "gh" + "p_" + _AZ + "abcdef",
            "AK" + "IA" + "ABCDEFGHIJKLMNOP", "eyJ" + "hbGciOiJIUzI1NiJ9.eyJ" + "zdWIiOiIxMjM0NTYifQ.c2lnbmF0dXJh",
        ):
            with self.subTest(secreto=secreto[:6]):
                salida = privacidad.quitar_claves(f"error con {secreto} al llamar")
                self.assertNotIn(secreto, salida)
                self.assertIn("[clave]", salida)

    def test_url_cabecera_y_asignaciones(self):
        casos = (
            url_railway(),
            "Authorization: Bearer " + _AZ,
            "SMTP_CLAVE=" + _AZ,
            '{"clave": "' + _AZ + '"}',
            "password: " + _AZ,
            "api_key=" + _AZ,
        )
        for texto in casos:
            with self.subTest(texto=texto[:12]):
                self.assertNotIn(_AZ[:16], privacidad.quitar_claves(texto))

    def test_url_conserva_host_y_no_se_confunde_con_correo(self):
        salida = privacidad.sanear(url_railway())
        self.assertEqual(salida, "postgresql://postgres:[clave]@monorail.proxy.rlwy.net:41234/railway")

    def test_no_toca_texto_operativo(self):
        for texto in (
            "Reserva del 2026-12-20 al 2026-12-22, total $150.000, clave de idempotencia",
            "Llegada desde 14:00 · Salida hasta 12:00",
            "token_invalido",
            "listar empresas/claves, bajar tarifas",
        ):
            self.assertEqual(privacidad.quitar_claves(texto), texto)


class DeteccionEstrictaTest(unittest.TestCase):
    def test_tarjetas(self):
        self.assertTrue(privacidad.es_tarjeta(tarjeta_valida()))
        self.assertTrue(privacidad.es_tarjeta(" ".join(tarjeta_valida()[i:i + 4] for i in range(0, 16, 4))))
        self.assertFalse(privacidad.es_tarjeta("4111111111111111"))  # número de prueba público
        self.assertFalse(privacidad.es_tarjeta(tarjeta_valida()[:-1] + "0" if not tarjeta_valida().endswith("0")
                                               else tarjeta_valida()[:-1] + "1"))  # Luhn malo
        self.assertFalse(privacidad.es_tarjeta("1733241600000"))  # epoch en ms
        self.assertFalse(privacidad.es_tarjeta("9" + tarjeta_valida()[1:]))  # sin marca

    def test_rut(self):
        self.assertEqual(privacidad.dv_rut(12_345_678), "5")
        self.assertEqual(privacidad.dv_rut(7_000_013), "K")
        self.assertEqual(privacidad.dv_rut(76_707_504), "9")
        cuerpo, dv = rut_persona().split("-")
        self.assertTrue(privacidad.es_rut_de_persona(cuerpo, dv))
        self.assertFalse(privacidad.es_rut_de_persona(cuerpo, "0" if dv != "0" else "1"))  # DV malo
        self.assertFalse(privacidad.es_rut_de_persona("76.707.504", "9"))  # empresa
        self.assertFalse(privacidad.es_rut_de_persona("12.345.678", "5"))  # ficticio
        self.assertFalse(privacidad.es_rut_de_persona("11.111.111", "1"))  # ficticio

    def test_buscar_no_devuelve_el_dato(self):
        hallazgos = privacidad.buscar_datos_sensibles(f"pago {tarjeta_valida()} de {rut_persona()} el 2026-12-20")
        self.assertEqual([t for t, _ in hallazgos], ["tarjeta", "rut"])


class RevisionRepositorioTest(unittest.TestCase):
    def test_marca_hallazgos_y_respeta_permitidos(self):
        texto = "\n".join([
            "ok: 2026-12-20, total 150000",
            f"cliente {rut_persona()}",
            f"tarjeta {tarjeta_valida()}",
            f"tarjeta {tarjeta_valida()}  # datos-sensibles: permitido (fixture de prueba)",
        ])
        self.assertEqual(revisar_datos_sensibles.revisar_texto(texto), [(2, "rut"), (3, "tarjeta")])

    def test_cli_bloquea_sin_imprimir_el_valor(self):
        archivo = Path(self.id().rsplit(".", 1)[-1] + ".txt")
        ruta = RAIZ / "servicio" / "tests" / archivo
        ruta.write_text(f"pago {tarjeta_valida()}\n", encoding="utf-8")
        try:
            salida = io.StringIO()
            with redirect_stdout(salida), mock.patch("sys.stderr", io.StringIO()):
                codigo = revisar_datos_sensibles.main([str(ruta)])
            self.assertEqual(codigo, 1)
            self.assertIn("posible tarjeta", salida.getvalue())
            self.assertNotIn(tarjeta_valida(), salida.getvalue())
        finally:
            ruta.unlink()

    def test_el_repositorio_esta_limpio(self):
        salida = io.StringIO()
        with redirect_stdout(salida), mock.patch("sys.stderr", io.StringIO()):
            codigo = revisar_datos_sensibles.main([])
        self.assertEqual(codigo, 0, salida.getvalue())


class RegistrosTest(unittest.TestCase):
    def _linea(self, registro: logging.LogRecord) -> str:
        return observabilidad.FormatoJson().format(registro)

    def test_mensaje_extras_y_traza_salen_saneados(self):
        try:
            raise RuntimeError(f'Key (correo)=(ana.perez@gmail.com) already exists; url={url_railway()}')
        except RuntimeError:
            exc_info = sys.exc_info()
        registro = logging.LogRecord(
            "servicio.correo", logging.WARNING, __file__, 1,
            "revision_correo_fallida buzon=%s error=%s", ("BUZ-1", f"login falló con clave={_AZ}"), exc_info,
        )
        registro.detalle = {"tarjeta": tarjeta_valida(), "contacto": ["+56 9 1234 5678"]}
        linea = self._linea(registro)
        datos = json.loads(linea)
        for sensible in ("ana.perez@gmail.com", _AZ[:16], tarjeta_valida(), "1234 5678"):
            self.assertNotIn(sensible, linea)
        self.assertIn("BUZ-1", datos["mensaje"])
        self.assertIn("monorail.proxy.rlwy.net", datos["traza"])  # el host sirve para diagnosticar
        self.assertEqual(datos["detalle"]["tarjeta"], "[tarjeta]")

    def test_campos_de_seguridad_se_conservan(self):
        registro = logging.LogRecord("servicio.http", logging.INFO, __file__, 1, "peticion", (), None)
        registro.ip, registro.actor, registro.ruta = "190.100.20.30", "recepcion1", "/hotel/reservas/RSV-1"
        datos = json.loads(self._linea(registro))
        self.assertEqual((datos["ip"], datos["actor"], datos["ruta"]), ("190.100.20.30", "recepcion1", "/hotel/reservas/RSV-1"))

    def test_uvicorn_sin_log_de_acceso(self):
        """El log de acceso de uvicorn escribe la query (code/state de Google)."""
        from servicio import aplicacion
        with mock.patch.object(aplicacion, "crear_app", return_value=object()), \
                mock.patch("uvicorn.run") as correr:
            aplicacion.main(SimpleNamespace(host="127.0.0.1", puerto=0))
        self.assertIs(correr.call_args.kwargs.get("access_log"), False)


def _respuesta(contenido: dict) -> dict:
    return {"choices": [{"message": {"content": json.dumps(contenido)}}]}


class ModeloHttpBarreraTest(unittest.TestCase):
    """Última barrera: lo que sale hacia el proveedor de IA va limpio aunque
    un llamador nuevo olvide redactar."""

    def test_decidir_sanea_mensajes_no_sistema(self):
        decision = {"herramienta": "proponer_borrador", "argumentos": {"plantilla": "escalar"}}
        with ServidorStub(payload=_respuesta(decision)) as stub:
            ModeloHttp(stub.base_url, "k").decidir(
                [{"rol": "user", "texto": f"soy ana@gmail.com, tarjeta {tarjeta_valida()}, rut {rut_persona()}, "
                                          f"mi clave: {_AZ}, del 2026-12-20 al 2026-12-22 para 2"},
                 {"role": "assistant", "content": "llamé con " + clave_google()}],
                ["proponer_borrador"],
            )
        enviados = stub.ultima["cuerpo"]["messages"]
        texto = json.dumps(enviados, ensure_ascii=False)
        for sensible in ("ana@gmail.com", tarjeta_valida(), rut_persona(), _AZ[:16], clave_google()):
            self.assertNotIn(sensible, texto)
        self.assertIn("del 2026-12-20 al 2026-12-22 para 2", enviados[1]["content"])
        self.assertEqual(enviados[0]["role"], "system")

    def test_responder_sanea_pregunta_y_solo_claves_del_sistema(self):
        sistema = "Hotel: escribe a reservas@hotelherencia.cl o al +56 9 1111 2222. clave_interna=" + _AZ
        with ServidorStub(payload={"choices": [{"message": {"content": "hola"}}]}) as stub:
            ModeloHttp(stub.base_url, "k").responder(sistema, f"mi correo es ana@gmail.com y mi rut {rut_persona()}")
        sis, preg = (m["content"] for m in stub.ultima["cuerpo"]["messages"])
        self.assertIn("reservas@hotelherencia.cl", sis)  # dato del hotel: debe llegar
        self.assertIn("+56 9 1111 2222", sis)
        self.assertNotIn(_AZ[:16], sis)
        self.assertNotIn("ana@gmail.com", preg)
        self.assertNotIn(rut_persona(), preg)


if __name__ == "__main__":
    unittest.main()
