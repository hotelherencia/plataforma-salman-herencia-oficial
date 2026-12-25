"""Alcance de la V1 (C01, aprobado por el propietario el 22-12-2026): funciones construidas que se aplazan.

Una función aplazada queda apagada en la API (sus rutas responden 404 «función aplazada» sin tocar
datos) y oculta en el front (GET /sesion entrega la lista). No se borra nada: para encenderla después
basta con nombrarla en FUNCIONES_REACTIVADAS (separadas por coma, o «todas»).
"""
from __future__ import annotations

from collections.abc import Iterable

# Cada función aplazada y los prefijos de ruta que la componen. Lo que no está aquí sigue en la V1:
# productos y stock, turnos, crédito a empresas, reportes tributarios, resumen del dueño, caja diaria.
FUNCIONES_APLAZADAS: dict[str, tuple[str, tuple[str, ...]]] = {
    "compras": (
        "Compras y proveedores",
        (
            "/hotel/productos/documentos",
            "/hotel/productos/recepcion-correo",
            "/hotel/productos/equivalencias",
            "/hotel/productos/cuentas-por-pagar",
        ),
    ),
    "mantencion": (
        "Mantención preventiva",
        ("/hotel/activos", "/hotel/mantenciones"),
    ),
    "contabilidad_avanzada": (
        "Contabilidad avanzada",
        (
            "/hotel/contabilidad/cierre-mensual",
            "/hotel/contabilidad/indicadores-ejecutivos",
            "/hotel/contabilidad/cartolas",
            "/hotel/contabilidad/conciliacion-bancaria",
            "/hotel/contabilidad/comisiones-medios",
        ),
    ),
    "asistente_ia": (
        "Asistente con IA",
        ("/hotel/agente", "/hotel/asistente", "/publico/asistente"),
    ),
}


def aplazadas_desde_entorno(reactivadas: str | None) -> frozenset[str]:
    """Funciones apagadas según FUNCIONES_REACTIVADAS: sin valor, todas las de la V1 quedan apagadas."""
    nombres = {n.strip() for n in (reactivadas or "").split(",") if n.strip()}
    if "todas" in nombres:
        return frozenset()
    desconocidas = nombres - FUNCIONES_APLAZADAS.keys()
    if desconocidas:
        raise ValueError(f"FUNCIONES_REACTIVADAS no reconoce: {', '.join(sorted(desconocidas))}")
    return frozenset(FUNCIONES_APLAZADAS) - nombres


def funcion_de_ruta(ruta: str, aplazadas: Iterable[str]) -> str | None:
    """La función aplazada a la que pertenece la ruta, o None si la ruta sigue en la V1."""
    for funcion in aplazadas:
        for prefijo in FUNCIONES_APLAZADAS[funcion][1]:
            if ruta == prefijo or ruta.startswith(prefijo + "/"):
                return funcion
    return None


def nombre(funcion: str) -> str:
    return FUNCIONES_APLAZADAS[funcion][0]
