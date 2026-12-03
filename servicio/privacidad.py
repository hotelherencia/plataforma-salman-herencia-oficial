"""Privacidad: un solo lugar para quitar datos personales y claves de un texto.

Lo usan:
- el agente y el asistente, antes de guardar o enviar al modelo (NFR-A03);
- el adaptador del modelo (`modelo_http`), como última barrera antes de la red;
- los registros JSON (`observabilidad.FormatoJson`), para que ni un mensaje
  de error ni una traza dejen correos, teléfonos, RUT, tarjetas o claves;
- la revisión del repositorio (`scripts/revisar_datos_sensibles.py`).

Solo usa la biblioteca estándar: la revisión del repositorio corre en CI sin
instalar dependencias.

`redactar` conserva exactamente el comportamiento que tenía en `agente`
(datos personales; fechas y cantidad de personas se conservan), porque
`agente.envio_automatico` lo usa para saber si el texto traía datos.
`quitar_claves` cubre credenciales y `sanear` aplica ambas cosas.
"""
from __future__ import annotations

import re

MARCA_RUT = "[rut]"
MARCA_CORREO = "[correo]"
MARCA_TELEFONO = "[teléfono]"
MARCA_TARJETA = "[tarjeta]"
MARCA_CLAVE = "[clave]"

RE_CORREO = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
RE_TELEFONO_LARGO = re.compile(r"\+\s?5\s?6[\s-]?9[\s-]?\d{4}[\s-]?\d{4}")
RE_TELEFONO_LOCAL = re.compile(r"\b9\d{8}\b")
RE_RUT_PUNTOS = re.compile(r"\b(\d{1,2}\.\d{3}\.\d{3})-([\dkK])\b")
RE_RUT_PLANO = re.compile(r"\b(\d{7,9})-([\dkK])\b")
RE_TARJETA = re.compile(r"\b(?:\d[ -]?){13,19}\b")

# Claves: formatos conocidos de proveedores y credenciales embebidas. El orden
# importa: primero las formas específicas, al final «nombre=valor».
_PATRONES_CLAVE: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), MARCA_CLAVE),
    # usuario:clave@host en una URL (DATABASE_URL, SMTP, IMAP...).
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s:/@]+):[^\s@/]+@"), r"\1:" + MARCA_CLAVE + "@"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 " + MARCA_CLAVE),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}"), MARCA_CLAVE),  # Google (Gemini, Maps)
    (re.compile(r"\bGOCSPX-[A-Za-z0-9_-]{20,}"), MARCA_CLAVE),  # secreto OAuth de Google
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), MARCA_CLAVE),  # OpenAI / Anthropic
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{22,})"), MARCA_CLAVE),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), MARCA_CLAVE),  # AWS
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), MARCA_CLAVE),  # Slack
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), MARCA_CLAVE),  # JWT
    # clave=..., "password": "...", api_key: ..., SMTP_CLAVE=..., token=...
    (
        re.compile(
            r"(?i)\b(\w*(?:clave|contrase[ñn]a|password|passwd|secret|secreto|token|api_?key)\w*)"
            r"([\"']?\s*[=:]\s*[\"']?)([^\s\"',;&}]{4,})"
        ),
        r"\1\2" + MARCA_CLAVE,
    ),
)


def redactar(texto: str) -> str:
    """NFR-A03: quita RUT, tarjetas, correos y teléfonos antes de persistir
    o enviar al modelo. Las fechas y la cantidad de personas se conservan."""
    if not texto:
        return ""
    salida = RE_CORREO.sub(MARCA_CORREO, texto)
    salida = RE_TELEFONO_LARGO.sub(MARCA_TELEFONO, salida)
    salida = RE_TELEFONO_LOCAL.sub(MARCA_TELEFONO, salida)
    salida = RE_RUT_PUNTOS.sub(MARCA_RUT, salida)
    salida = RE_RUT_PLANO.sub(MARCA_RUT, salida)
    salida = RE_TARJETA.sub(MARCA_TARJETA, salida)
    return salida


def quitar_claves(texto: str) -> str:
    """Reemplaza por [clave] las credenciales reconocibles del texto."""
    if not texto:
        return ""
    salida = texto
    for patron, reemplazo in _PATRONES_CLAVE:
        salida = patron.sub(reemplazo, salida)
    return salida


def sanear(texto: str) -> str:
    """Claves y datos personales fuera. Primero las claves: una URL con
    `usuario:clave@host` no debe leerse como correo."""
    return redactar(quitar_claves(texto))


def sanear_valor(valor):
    """`sanear` aplicado a textos dentro de listas, tuplas y diccionarios."""
    if isinstance(valor, str):
        return sanear(valor)
    if isinstance(valor, dict):
        return {clave: sanear_valor(v) for clave, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [sanear_valor(v) for v in valor]
    return valor


# --- Detección precisa (revisión del repositorio) ---------------------------
# `redactar` prefiere tapar de más. Para bloquear una entrega hace falta lo
# contrario: marcar solo lo que de verdad es una tarjeta o el RUT de una
# persona, validando el dígito verificador.

# Números de prueba públicos de las marcas y pasarelas (no son tarjetas reales).
TARJETAS_DE_PRUEBA = frozenset({
    "4111111111111111", "4012888888881881", "4222222222222", "4242424242424242",
    "4000056655665556", "4000000000000002", "4000000000009995", "4051885600446623",
    "5555555555554444", "5105105105105100", "5200828282828210", "2223003122003222",
    "378282246310005", "371449635398431", "378734493671000", "30569309025904",
    "38520000023237", "6011111111111117", "6011000990139424",
})
# Cuerpos de RUT ficticios de uso habitual en ejemplos y pruebas. 7.000.013-K
# es el vector del repositorio para probar el dígito verificador «K»
# (front/tests/contabilidad.test.mjs, servicio/tests/test_imputacion_21.py).
_RUT_FICTICIOS = frozenset(
    {"12345678", "7000013"} | {str(d) * 8 for d in range(1, 10)} | {str(d) * 7 for d in range(1, 10)}
)
# Bajo este cuerpo el RUT es de una persona natural; las empresas van sobre 50.000.000.
TOPE_RUT_PERSONA = 50_000_000

_RE_TARJETA_CANDIDATA = re.compile(r"(?<![\d.])(?:\d[ -]?){12,18}\d(?![\d.])")
_RE_RUT_CANDIDATO = re.compile(r"(?<![\d.])(\d{1,2}\.\d{3}\.\d{3}|\d{7,8})-([\dkK])(?![\w])")


def luhn_valido(digitos: str) -> bool:
    if not digitos.isdigit():
        return False
    total = 0
    for i, c in enumerate(reversed(digitos)):
        n = int(c)
        if i % 2 == 1:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def _marca_conocida(digitos: str) -> bool:
    largo = len(digitos)
    if digitos[0] == "4":
        return largo in (13, 16, 19)  # Visa
    if 51 <= int(digitos[:2]) <= 55 or 2221 <= int(digitos[:4]) <= 2720:
        return largo == 16  # Mastercard
    if digitos[:2] in ("34", "37"):
        return largo == 15  # American Express
    if digitos[:2] in ("36", "38") or 300 <= int(digitos[:3]) <= 305:
        return largo == 14  # Diners
    if digitos.startswith(("6011", "65")) or 644 <= int(digitos[:3]) <= 649:
        return largo == 16  # Discover
    return False


def es_tarjeta(candidato: str) -> bool:
    digitos = re.sub(r"[ -]", "", candidato)
    return (
        13 <= len(digitos) <= 19
        and digitos not in TARJETAS_DE_PRUEBA
        and _marca_conocida(digitos)
        and luhn_valido(digitos)
    )


def dv_rut(cuerpo: int) -> str:
    suma, factor = 0, 2
    while cuerpo:
        suma += (cuerpo % 10) * factor
        cuerpo //= 10
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    return {11: "0", 10: "K"}.get(resto, str(resto))


def es_rut_de_persona(cuerpo_texto: str, dv: str) -> bool:
    cuerpo_limpio = cuerpo_texto.replace(".", "")
    if cuerpo_limpio in _RUT_FICTICIOS:
        return False
    cuerpo = int(cuerpo_limpio)
    return 1_000_000 <= cuerpo < TOPE_RUT_PERSONA and dv_rut(cuerpo) == dv.upper()


def buscar_datos_sensibles(texto: str) -> list[tuple[str, int]]:
    """[(tipo, posición)] de tarjetas válidas (Luhn y marca) y RUT de persona
    con dígito verificador correcto. No devuelve el dato: quien informa no
    debe volver a imprimirlo."""
    hallazgos = [("tarjeta", m.start()) for m in _RE_TARJETA_CANDIDATA.finditer(texto) if es_tarjeta(m.group())]
    hallazgos += [
        ("rut", m.start()) for m in _RE_RUT_CANDIDATO.finditer(texto) if es_rut_de_persona(m.group(1), m.group(2))
    ]
    return sorted(hallazgos, key=lambda h: h[1])
