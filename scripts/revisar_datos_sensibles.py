"""Revisión de datos sensibles: bloquea la entrega si el código trae el número
de una tarjeta o el RUT de una persona.

Complementa a gitleaks (`.gitleaks.toml`), que busca claves. Usa la misma
detección que `servicio/privacidad.py`, pero estricta, para no frenar
entregas por falsos positivos:
- tarjeta: marca conocida + dígito Luhn válido (los números de prueba
  públicos de Visa, Mastercard, Amex, etc. quedan permitidos);
- RUT de persona: dígito verificador correcto y cuerpo bajo 50.000.000
  (sobre eso son empresas). Los ficticios (11.111.111-1, 12.345.678-5) pasan.

Uso:
    python scripts/revisar_datos_sensibles.py            # archivos versionados
    python scripts/revisar_datos_sensibles.py --staged   # lo preparado para commit
    python scripts/revisar_datos_sensibles.py RUTA...    # archivos puntuales

Una línea con `datos-sensibles: permitido` se salta (dejar el motivo al lado).
El informe nunca imprime el dato: solo archivo, línea y tipo.
Sale con 1 si encuentra algo, 0 si no.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from servicio.privacidad import buscar_datos_sensibles  # noqa: E402

MARCA_PERMITIDO = "datos-sensibles: permitido"
TOPE_BYTES = 5 * 1024 * 1024
OMITIR_NOMBRES = {"package-lock.json", "uv.lock", "yarn.lock", "pnpm-lock.yaml"}
OMITIR_SUFIJOS = (".lock", ".min.js", ".map", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico",
                  ".pdf", ".docx", ".xlsx", ".zip", ".woff", ".woff2", ".ttf")


def _git(*argumentos: str) -> bytes:
    return subprocess.run(["git", *argumentos], cwd=RAIZ, check=True, capture_output=True).stdout


def _omitir(ruta: str) -> bool:
    nombre = ruta.rsplit("/", 1)[-1]
    return nombre in OMITIR_NOMBRES or nombre.lower().endswith(OMITIR_SUFIJOS)


def _rutas(staged: bool, rutas: list[str]) -> list[str]:
    if rutas:
        return rutas
    if staged:
        salida = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    else:
        salida = _git("ls-files", "-z")
    return [r for r in salida.decode("utf-8").split("\0") if r]


def _contenido(ruta: str, staged: bool) -> bytes | None:
    try:
        if staged:
            return _git("show", f":{ruta}")
        return (RAIZ / ruta).read_bytes()
    except (OSError, subprocess.CalledProcessError):
        return None  # borrado, enlace roto o submódulo: nada que revisar


def revisar_texto(texto: str) -> list[tuple[int, str]]:
    """[(línea, tipo)] de los hallazgos del texto."""
    hallazgos = []
    for numero, linea in enumerate(texto.splitlines(), start=1):
        if MARCA_PERMITIDO in linea:
            continue
        hallazgos.extend((numero, tipo) for tipo, _ in buscar_datos_sensibles(linea))
    return hallazgos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--staged", action="store_true", help="revisar lo preparado para commit")
    parser.add_argument("rutas", nargs="*")
    args = parser.parse_args(argv)

    total = 0
    for ruta in _rutas(args.staged, args.rutas):
        if _omitir(ruta):
            continue
        datos = _contenido(ruta, args.staged)
        if not datos or len(datos) > TOPE_BYTES or b"\0" in datos[:8192]:
            continue
        for linea, tipo in revisar_texto(datos.decode("utf-8", errors="replace")):
            total += 1
            print(f"{ruta}:{linea}: posible {tipo} (no se muestra el valor)")
    if total:
        print(
            f"\n{total} hallazgo(s). Quita el dato o reemplázalo por uno ficticio. Si es un número "
            f"de prueba legítimo, marca la línea con «{MARCA_PERMITIDO}» y el motivo.",
            file=sys.stderr,
        )
        return 1
    print("revisión de datos sensibles: sin hallazgos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
