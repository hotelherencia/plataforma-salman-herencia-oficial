"""Correos automáticos al huésped (alcance V1, decisión del propietario 2026-12-22).

La plataforma envía sola la confirmación de la reserva y un recordatorio el día antes de la Llegada, con
las plantillas de `mensajes_huesped` y por el buzón de envío activo (Configuración → Correo). Reglas:

- Nace apagado: cada correo se enciende en Configuración → Avisos (ajuste `correo_huesped`). La confirmación
  solo sale para reservas creadas después de encenderla, así que encenderla no escribe a quienes ya reservaron.
- Un mensaje sale una vez: se reclama la fila (clave primaria plantilla + referencia) y se confirma en la
  base antes de enviar. Si el proceso muere a mitad de un envío, no se repite: queda «agotado» para que
  recepción lo revise. Un error del servidor de correo sí se reintenta, con esperas crecientes. (Si ese
  servidor aceptó el mensaje pero cortó antes de responder, el reintento puede llegar repetido.)
- Un grupo recibe un solo correo con todas sus habitaciones. Una habitación agregada después no genera otra
  confirmación.
- Agencia externa (Booking, Airbnb): sin confirmación, porque el sitio ya la mandó y rigen sus condiciones
  de cancelación, no las del hotel. El recordatorio sí.
- Sin correo del huésped no se envía ni se registra nada: si lo cargan dentro del plazo, sale.
- Si recepción ya envió ese mensaje a mano, no se repite.
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

import psycopg

from . import ajustes, avisos, mensajes_huesped, reservas

_log = logging.getLogger(__name__)
ACTOR = "envío automático"
MAX_INTENTOS = 5
# Minutos de espera después de cada intento fallido.
ESPERAS_MIN = (2, 10, 30, 120)
# Una confirmación que no salió en dos días ya no sirve (el servicio estuvo caído).
VENTANA_CONFIRMACION = timedelta(hours=48)
# Horario del recordatorio (hora de Chile): ni de madrugada ni tarde en la noche.
HORA_RECORDATORIO = 10
HORA_LIMITE_RECORDATORIO = 21
# Un envío «en curso» más viejo que esto es de un proceso que murió.
ENVIO_COLGADO = timedelta(minutes=15)
LIMITE_POR_CICLO = 20

# En un grupo vale lo enviado a cualquiera de sus habitaciones; en el recordatorio, a las que llegan ese día.
_SIN_ENVIO_A_MANO = (
    "NOT EXISTS (SELECT 1 FROM mensajes_huesped_envios m WHERE m.plantilla = %(plantilla)s "
    "AND m.canal = 'correo' AND m.estado = 'enviado' AND m.reserva_id IN "
    "(SELECT o.id FROM reservas o WHERE o.id = r.id OR (o.grupo_id = r.grupo_id "
    "AND (m.plantilla <> 'recordatorio' OR o.inicio = r.inicio))))"
)


def _por_confirmar(conexion: psycopg.Connection, empresa_id: str, ahora: datetime, desde: datetime) -> list[tuple]:
    # La carga de apertura trae reservas ya confirmadas por el operador anterior: no se les escribe.
    filas = conexion.execute(
        "SELECT r.id, r.grupo_id FROM reservas r WHERE r.empresa_id = %(empresa)s AND r.estado = 'confirmada' "
        "AND COALESCE(r.canal, '') <> %(ota)s AND r.creado_en >= %(desde)s AND r.inicio >= %(hoy)s "
        "AND NOT EXISTS (SELECT 1 FROM claves_idempotencia k WHERE k.empresa_id = r.empresa_id "
        "AND k.clave LIKE 'apertura:rsv:%%' AND k.cuerpo_respuesta->>'reserva_id' = r.id) "
        f"AND {_SIN_ENVIO_A_MANO} ORDER BY r.creado_en, r.id",
        {"empresa": empresa_id, "ota": reservas.CANAL_AGENCIA_EXTERNA, "plantilla": "confirmacion",
         "desde": max(desde, ahora - VENTANA_CONFIRMACION), "hoy": ahora.date()},
    ).fetchall()
    return [("confirmacion", grupo or rid, rid, grupo, None) for rid, grupo in filas]


def _por_recordar(conexion: psycopg.Connection, empresa_id: str, ahora: datetime) -> list[tuple]:
    if not HORA_RECORDATORIO <= ahora.hour < HORA_LIMITE_RECORDATORIO:
        return []
    manana = ahora.date() + timedelta(days=1)
    # Quien reservó hoy para mañana acaba de recibir la confirmación con la misma fecha.
    comienzo_de_hoy = datetime.combine(ahora.date(), time.min, tzinfo=ahora.tzinfo)
    filas = conexion.execute(
        "SELECT r.id, r.grupo_id FROM reservas r WHERE r.empresa_id = %(empresa)s AND r.estado = 'confirmada' "
        f"AND r.inicio = %(manana)s AND r.creado_en < %(hoy)s AND {_SIN_ENVIO_A_MANO} ORDER BY r.creado_en, r.id",
        {"empresa": empresa_id, "manana": manana, "hoy": comienzo_de_hoy, "plantilla": "recordatorio"},
    ).fetchall()
    return [("recordatorio", f"{grupo}:{manana.isoformat()}" if grupo else rid, rid, grupo, manana)
            for rid, grupo in filas]


def _reclamar(conexion: psycopg.Connection, empresa_id: str, plantilla: str, referencia: str, reserva_id: str,
              ahora: datetime) -> int | None:
    """Toma el mensaje para enviarlo y devuelve el número de intento, o None si ya salió, lo tiene otro
    proceso, se agotó o aún no toca reintentar."""
    fila = conexion.execute(
        "INSERT INTO correos_automaticos AS c (plantilla, referencia, empresa_id, reserva_id, estado, creado_en, "
        "actualizado_en) VALUES (%(p)s, %(r)s, %(e)s, %(rid)s, 'enviando', %(ahora)s, %(ahora)s) "
        "ON CONFLICT (plantilla, referencia) DO UPDATE SET estado = 'enviando', intentos = c.intentos + 1, "
        "reserva_id = EXCLUDED.reserva_id, actualizado_en = EXCLUDED.actualizado_en "
        "WHERE c.estado = 'fallido' AND c.actualizado_en <= %(ahora)s - make_interval(mins => "
        "(%(esperas)s::int[])[LEAST(c.intentos, cardinality(%(esperas)s::int[]))]) RETURNING intentos",
        {"p": plantilla, "r": referencia, "e": empresa_id, "rid": reserva_id, "ahora": ahora,
         "esperas": list(ESPERAS_MIN)},
    ).fetchone()
    conexion.commit()  # antes de enviar: si el proceso muere, este mensaje no se repite
    return fila[0] if fila else None


def _cerrar(conexion, empresa_id, plantilla, referencia, estado, ahora, error, reservas_ids, destino) -> None:
    conexion.execute(
        "UPDATE correos_automaticos SET estado = %s, ultimo_error = %s, actualizado_en = %s "
        "WHERE plantilla = %s AND referencia = %s", (estado, error, ahora, plantilla, referencia))
    if estado in ("enviado", "agotado"):  # los reintentos no ensucian el historial de la ficha
        for rid in reservas_ids:
            mensajes_huesped.registrar(conexion, empresa_id, rid, plantilla, "correo", destino,
                                       "enviado" if estado == "enviado" else "fallido", ACTOR, error)
    conexion.commit()


def _soltar_colgados(conexion: psycopg.Connection, empresa_id: str, ahora: datetime) -> None:
    conexion.execute(
        "UPDATE correos_automaticos SET estado = 'agotado', ultimo_error = 'interrumpido', actualizado_en = %s "
        "WHERE empresa_id = %s AND estado = 'enviando' AND actualizado_en < %s",
        (ahora, empresa_id, ahora - ENVIO_COLGADO))
    conexion.commit()


def procesar(database_url: str, empresa_id: str, ahora: datetime | None = None, buzon=None) -> dict:
    """Una vuelta: envía lo que toca y devuelve cuántos salieron y cuántos fallaron."""
    resultado = {"enviados": 0, "fallidos": 0}
    ahora = (ahora or avisos.ahora_hotel()).astimezone(avisos.ZONA_HOTEL)
    with psycopg.connect(database_url) as conexion:
        ajuste = ajustes.leer(conexion, empresa_id, "correo_huesped")
        if not (ajuste["confirmacion"] or ajuste["recordatorio"]):
            return resultado
        if buzon is None:
            from . import correo
            buzon = correo.buzon_envio_activo(conexion, empresa_id)
        if buzon is None:
            return resultado
        _soltar_colgados(conexion, empresa_id, ahora)
        pendientes: list[tuple] = []
        if ajuste["confirmacion"] and ajuste.get("confirmacion_desde"):
            pendientes += _por_confirmar(conexion, empresa_id, ahora,
                                         datetime.fromisoformat(ajuste["confirmacion_desde"]))
        if ajuste["recordatorio"]:
            pendientes += _por_recordar(conexion, empresa_id, ahora)
        vistos = set()
        for plantilla, referencia, reserva_id, grupo_id, llegada in pendientes:
            if sum(resultado.values()) >= LIMITE_POR_CICLO:
                break
            if (plantilla, referencia) in vistos:
                continue
            vistos.add((plantilla, referencia))
            destino = mensajes_huesped.contacto_de_reserva(conexion, reserva_id)["correo"]
            if not destino or not mensajes_huesped.PATRON_CORREO.match(destino):
                vistos.discard((plantilla, referencia))  # otra habitación del grupo puede traer el correo
                continue
            intento = _reclamar(conexion, empresa_id, plantilla, referencia, reserva_id, ahora)
            if intento is None:
                continue
            try:
                asunto, texto, ids = mensajes_huesped.componer(
                    conexion, empresa_id, reserva_id, plantilla, grupo_id, llegada)
                conexion.commit()  # sin transacción abierta mientras responde el servidor de correo
                buzon.enviar(asunto, texto, destinos=[destino])
            except Exception as error:  # noqa: BLE001 (cualquier fallo de red o proveedor)
                conexion.rollback()
                estado = "agotado" if intento >= MAX_INTENTOS else "fallido"
                _log.warning("correo_huesped_fallido plantilla=%s reserva=%s intento=%s error=%s",
                             plantilla, reserva_id, intento, type(error).__name__)
                _cerrar(conexion, empresa_id, plantilla, referencia, estado, ahora, type(error).__name__,
                        [reserva_id], destino)
                resultado["fallidos"] += 1
                continue
            _cerrar(conexion, empresa_id, plantilla, referencia, "enviado", ahora, None, ids, destino)
            resultado["enviados"] += 1
    return resultado


def sin_enviar(conexion: psycopg.Connection) -> list[dict]:
    """Correos que la plataforma no pudo enviar y que nadie mandó a mano: van a «Lo que necesita atención»."""
    return [
        {"id": f[0], "plantilla": f[1], "habitacion_id": f[2], "enlace": f"/hotel/reservas/{f[0]}"}
        for f in conexion.execute(
            "SELECT r.id, c.plantilla, r.habitacion_id FROM correos_automaticos c JOIN reservas r ON r.id = c.reserva_id "
            "WHERE c.estado = 'agotado' AND r.estado = 'confirmada' AND NOT EXISTS (SELECT 1 FROM "
            "mensajes_huesped_envios m WHERE m.reserva_id = r.id AND m.plantilla = c.plantilla AND "
            "((m.canal = 'correo' AND m.estado = 'enviado') OR m.canal = 'whatsapp_manual')) "
            "ORDER BY c.actualizado_en LIMIT 50").fetchall()
    ]
