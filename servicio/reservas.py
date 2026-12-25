"""Acceso a datos del hotel: habitaciones, precios (servicio/precios.py), oferta y reservas.

La base de datos es la fuente de verdad de las reservas: la confirmación es
transaccional y el constraint de exclusión `reservas_sin_solape` rechaza el
solape en (habitación, rango). La tarifa aceptada queda congelada en la
reserva: cambiar tarifas no altera precios ya aceptados (spec-api-v1).
"""
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
from psycopg.errors import ExclusionViolation

from . import clientes, hotel_sql, iva, politicas, precios, seguridad

VIGENCIA_OFERTA = timedelta(minutes=15)
ESTABLECIMIENTO_SINTETICO = "EST-SINT-001"
ESTADOS_VALIDOS = ("confirmada", "en_estadia", "finalizada", "cancelada", "no_llego")
# Se cerraron sin que nadie se alojara: no suman ocupación ni venta.
ESTADOS_SIN_ESTADIA = ("cancelada", "no_llego")
ESTADOS_QUE_OCUPAN_CUPO = ("confirmada", "en_estadia")
# HECHO DOCUMENTADO (dominio, ESTADOS_VENDIBLES): bloqueada y fuera de servicio
# no entran al cupo para ninguna fecha; el mantenimiento tampoco.
ESTADOS_NO_VENDIBLES = ("bloqueada", "fuera_de_servicio")
CANALES_RESERVA = ("recepcion", "landing", "directo", "google", "ota", "telefono", "whatsapp", "otro")
# Booking y otras agencias: su cancelación se rige por las condiciones de la agencia (decisión 2026-12-21).
CANAL_AGENCIA_EXTERNA = "ota"
# #349 (2026-11-18, pedido del propietario): el mantenimiento solo saca la
# unidad del cupo en su rango de fechas. Sin fecha de término, bloquea desde
# que se abrió hasta hoy inclusive (rango móvil): las fechas futuras siguen
# vendibles. Un mantenimiento anterior a esta regla (sin fecha de inicio,
# abierto por SQL o antes de 0026) conserva la regla antigua: bloquea todo. La limpieza nunca quita cupo.
# Dos parámetros: inicio y fin del rango consultado.
SQL_MANTENIMIENTO_SOLAPA = (
    "(mantenimiento AND daterange(mantenimiento_desde, CASE WHEN mantenimiento_desde IS NULL THEN NULL "
    "ELSE COALESCE(mantenimiento_hasta, GREATEST(CURRENT_DATE, mantenimiento_desde) + 1) END, '[)') "
    "&& daterange(%s, %s, '[)'))"
)


def mantenimiento_solapa(conexion: psycopg.Connection, habitacion_id: str, inicio: date, fin: date) -> bool:
    fila = conexion.execute(
        f"SELECT {SQL_MANTENIMIENTO_SOLAPA} FROM habitaciones WHERE id = %s", (inicio, fin, habitacion_id)
    ).fetchone()
    return bool(fila and fila[0])
class SinCupo(Exception):
    """409: la unidad ya está reservada en ese rango."""


class SinTarifaVigente(Exception):
    """409: no hay tarifa para la fecha de inicio."""


class MontoAgenciaInvalido(SinTarifaVigente):
    """409: el monto de la agencia externa falta, sobra o no alcanza a repartirse."""


class HabitacionNoVendible(Exception):
    """409: la unidad está fuera del cupo (mantenimiento, bloqueada o fuera de servicio)."""


class HabitacionYaExiste(Exception):
    """409: alta con If-None-Match: * sobre una habitación existente."""


class HabitacionInexistente(Exception):
    """403 sin revelar existencia (mismo criterio que limpieza/mantenimiento)."""


class ReservasVigentes(Exception):
    """409: no se retira de operación una unidad con reservas confirmada/en_estadia."""

    def __init__(self, reservas: list[str]):
        super().__init__("la habitación tiene reservas vigentes")
        self.reservas = reservas


def sembrar_habitaciones(conexion: psycopg.Connection) -> None:
    for n in range(1, 4):
        conexion.execute(
            "INSERT INTO habitaciones (id, establecimiento_id, tipo, capacidad) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
            (f"HAB-SINT-10{n}", ESTABLECIMIENTO_SINTETICO, "doble", 2),
        )


# Requisito 4.1 (#530): datos descriptivos de la ficha. Nombres fijos (nunca vienen del cliente),
# así que se pueden escribir en el SQL.
CAMPOS_FICHA_HABITACION = ("camas", "bano", "equipamiento")


def guardar_habitacion(
    conexion: psycopg.Connection,
    habitacion_id: str,
    tipo: str,
    capacidad: int,
    solo_crear: bool = False,
    establecimiento_id: str = ESTABLECIMIENTO_SINTETICO,
    ficha: dict | None = None,
) -> dict:
    """Alta o edición de tipo, capacidad y ficha (spec-hotel-operacion-v1 §2.2–2.3).

    Solo toca esas columnas: reservas, tarifas, estados y tareas quedan
    intactos. `ficha` trae solo los campos de CAMPOS_FICHA_HABITACION que se
    enviaron (un campo ausente no cambia; `None` lo borra). `solo_crear`
    (If-None-Match: *) rechaza una habitación existente. Devuelve `creada`,
    `cambios {campo: [antes, después]}` y los valores de la ficha que quedan."""
    ficha = {campo: valor for campo, valor in (ficha or {}).items() if campo in CAMPOS_FICHA_HABITACION}
    actual = conexion.execute(
        "SELECT tipo, capacidad, camas, bano, equipamiento FROM habitaciones WHERE id = %s FOR UPDATE",
        (habitacion_id,),
    ).fetchone()
    if actual is None:
        nuevos = {"tipo": tipo, "capacidad": capacidad, **{c: v for c, v in ficha.items() if v is not None}}
        columnas = ", ".join(nuevos)
        marcas = ", ".join(["%s"] * len(nuevos))
        conexion.execute(
            f"INSERT INTO habitaciones (id, establecimiento_id, {columnas}) VALUES (%s, %s, {marcas})",
            (habitacion_id, establecimiento_id, *nuevos.values()),
        )
        return {
            "creada": True,
            "cambios": {campo: [None, valor] for campo, valor in nuevos.items()},
            **{campo: ficha.get(campo) for campo in CAMPOS_FICHA_HABITACION},
        }
    if solo_crear:
        raise HabitacionYaExiste(f"la habitación {habitacion_id} ya existe")
    anteriores = dict(zip(("tipo", "capacidad", *CAMPOS_FICHA_HABITACION), actual))
    deseados = {"tipo": tipo, "capacidad": capacidad, **ficha}
    cambios = {
        campo: [anteriores[campo], despues] for campo, despues in deseados.items() if anteriores[campo] != despues
    }
    if cambios:
        asignaciones = ", ".join(f"{campo} = %s" for campo in cambios)
        conexion.execute(
            f"UPDATE habitaciones SET {asignaciones} WHERE id = %s",
            (*(despues for _, despues in cambios.values()), habitacion_id),
        )
    vigentes = {**anteriores, **deseados}
    return {"creada": False, "cambios": cambios, **{campo: vigentes[campo] for campo in CAMPOS_FICHA_HABITACION}}


def en_inventario(conexion: psycopg.Connection, habitacion_id: str) -> bool:
    fila = conexion.execute("SELECT en_inventario FROM habitaciones WHERE id = %s", (habitacion_id,)).fetchone()
    return bool(fila and fila[0])


def fijar_servicio(conexion: psycopg.Connection, habitacion_id: str, en_servicio: bool, motivo: str | None) -> dict:
    """Retiro de operación (baja lógica) y reincorporación (spec-hotel-operacion-v1
    §2.4). Retirar exige que ninguna reserva confirmada o en estadía use la
    unidad; nada se borra y la preparación y el mantenimiento se conservan."""
    fila = conexion.execute(
        "SELECT estado_operativo, motivo_fuera_de_servicio FROM habitaciones WHERE id = %s FOR UPDATE",
        (habitacion_id,),
    ).fetchone()
    if fila is None:
        raise HabitacionInexistente("acceso denegado")
    retirada = fila[0] == "fuera_de_servicio"
    cambio = False
    if not en_servicio and not retirada:
        vigentes = [
            f[0]
            for f in conexion.execute(
                "SELECT id FROM reservas WHERE habitacion_id = %s AND estado = ANY(%s) ORDER BY inicio, id",
                (habitacion_id, list(ESTADOS_QUE_OCUPAN_CUPO)),
            ).fetchall()
        ]
        if vigentes:
            raise ReservasVigentes(vigentes)
        conexion.execute(
            "UPDATE habitaciones SET estado_operativo = 'fuera_de_servicio', motivo_fuera_de_servicio = %s, "
            "fuera_de_servicio_desde = now() WHERE id = %s",
            (motivo, habitacion_id),
        )
        cambio = True
    elif en_servicio and retirada:
        conexion.execute(
            "UPDATE habitaciones SET estado_operativo = 'disponible', motivo_fuera_de_servicio = NULL, "
            "fuera_de_servicio_desde = NULL WHERE id = %s",
            (habitacion_id,),
        )
        cambio = True
    estado, motivo_actual = conexion.execute(
        "SELECT estado_operativo, motivo_fuera_de_servicio FROM habitaciones WHERE id = %s", (habitacion_id,)
    ).fetchone()
    return {
        "habitacion_id": habitacion_id,
        "en_servicio": estado != "fuera_de_servicio",
        "estado_operativo": estado,
        "motivo": motivo_actual,
        "cambio": cambio,
    }


def oferta(conexion: psycopg.Connection, inicio: date, fin: date, personas: int, ahora: datetime, empresa_id: str | None = None, extras: dict | None = None) -> dict:
    # ADP-4: qué unidades se venden lo decide `consultar_oferta` del dominio (ocupada y sucia se venden en
    # otras fechas; mantenimiento fuera de rango, bloqueada y fuera de servicio no). Aquí solo se enriquece
    # con la política del hotel y el IVA.
    hotel = hotel_sql.hotel_registrado()
    items = hotel_sql.candidatas(conexion, hotel, hotel.empresa.id, inicio, fin, personas, ahora)
    # UX: con 4+ personas la oferta queda vacía; el front explica el tope por
    # habitación con este dato (no lo inventa).
    tope = conexion.execute(
        f"SELECT max(capacidad) FROM habitaciones WHERE NOT {SQL_MANTENIMIENTO_SOLAPA} "
        "AND estado_operativo <> ALL(%s)",
        (inicio, fin, list(ESTADOS_NO_VENDIBLES)),
    ).fetchone()[0]
    cuerpo_politica = politicas.de(conexion, empresa_id)["cuerpo"] if empresa_id else politicas.inicial()
    tasa = iva.tasa(conexion)
    noches = (fin - inicio).days
    items = [politicas.enriquecer_item(item, cuerpo_politica, extras, tasa, noches) for item in items]
    return {
        "oferta": items,
        "emitida_en": ahora.isoformat(),
        "vigencia_minutos": VIGENCIA_OFERTA.total_seconds() // 60,
        "capacidad_maxima_habitacion": tope,
        "texto_cancelacion": politicas.texto_cancelacion(cuerpo_politica),
        "cancelacion_confirmacion": (cuerpo_politica.get("cancelacion") or {}).get("confirmacion"),
    }


_COLUMNAS_HABITACION = (
    "h.id, h.tipo, h.capacidad, h.estado_operativo, h.estado_preparacion, h.mantenimiento, "
    # Columna 6: precio por defecto de la unidad (propio, si no base del tipo).
    "COALESCE(h.precio_propio_clp, "
    "(SELECT th.precio_base_clp FROM tipos_habitacion th WHERE th.id = h.tipo), 0), "
    "(SELECT COUNT(*) FROM tareas_operativas ta WHERE ta.habitacion_id = h.id AND ta.estado = 'pendiente'), "
    "EXISTS(SELECT 1 FROM tareas_operativas ta WHERE ta.habitacion_id = h.id "
    "AND ta.estado = 'pendiente' AND ta.tipo = 'limpieza'), "
    # Columna 9: el precio vigente hoy lo completa el resolvedor único
    # (precios.py) en `_completar_precio_hoy`; aquí queda el hueco posicional.
    "NULL::integer, "
    "h.motivo_fuera_de_servicio, h.fuera_de_servicio_desde, h.creado_en, "
    "h.en_inventario, h.precio_propio_clp, "
    "(SELECT th.nombre FROM tipos_habitacion th WHERE th.id = h.tipo), "
    "(SELECT th.precio_base_clp FROM tipos_habitacion th WHERE th.id = h.tipo), "
    "h.mantenimiento_desde, h.mantenimiento_hasta, "
    # Columnas 19-21: ficha descriptiva (requisito 4.1, #530); NULL = sin registrar.
    "h.camas, h.bano, h.equipamiento"
)


def _habitacion_a_dict(f) -> dict:
    return {
        "habitacion_id": f[0],
        "tipo": f[1],
        "capacidad": f[2],
        "estado_operativo": f[3],
        "estado_preparacion": f[4],
        "mantenimiento": f[5],
        "tarifa_noche_clp": f[6],
        "tareas_pendientes": f[7],
        "limpieza_pendiente": f[8],
        "tarifa_vigente_hoy_clp": f[9],
        "en_servicio": f[3] != "fuera_de_servicio",
        "motivo_fuera_de_servicio": f[10],
        "fuera_de_servicio_desde": f[11].isoformat() if f[11] else None,
        "creado_en": f[12].isoformat(),
        "en_inventario": f[13],
        "precio_propio_clp": f[14],
        "tipo_nombre": f[15],
        "precio_base_tipo_clp": f[16],
        # #349: rango del mantenimiento (sin término: bloquea hasta hoy).
        "mantenimiento_desde": f[17].isoformat() if f[5] and f[17] else None,
        "mantenimiento_hasta": f[18].isoformat() if f[5] and f[18] else None,
        "camas": f[19],
        "bano": f[20],
        "equipamiento": f[21],
    }


def _completar_precio_hoy(conexion: psycopg.Connection, habitaciones: list[dict], hoy: date) -> list[dict]:
    """Precio vigente hoy y su origen, con el mismo resolvedor de la oferta."""
    if not habitaciones:
        return habitaciones
    tabla = precios.cargar(conexion, hoy, hoy + timedelta(days=1), [h["habitacion_id"] for h in habitaciones])
    for h in habitaciones:
        precio = tabla.precio(h["habitacion_id"], hoy)
        h["tarifa_vigente_hoy_clp"] = precio.precio_clp if precio else None
        h["origen_precio_hoy"] = precio.origen if precio else None
        # Referencia (`tarifa_noche_clp`): el precio de hoy; si hoy no se vende,
        # el precio por defecto de la unidad (propio o base del tipo).
        if precio:
            h["tarifa_noche_clp"] = precio.precio_clp
    return habitaciones


def listar_habitaciones(conexion: psycopg.Connection, hoy: date | None = None) -> list[dict]:
    """Inventario operativo de las unidades (GET /hotel/habitaciones,
    spec-api-v1 «Operación de la habitación»): estado operativo, preparación,
    mantenimiento y tareas pendientes, con la última tarifa configurada como
    referencia (`tarifa_noche_clp`) y la vigente hoy. Solo lectura."""
    hoy = hoy or date.today()
    filas = conexion.execute(
        f"SELECT {_COLUMNAS_HABITACION} FROM habitaciones h ORDER BY h.id"
    ).fetchall()
    return _completar_precio_hoy(conexion, [_habitacion_a_dict(f) for f in filas], hoy)


def excepciones_de_habitacion(
    conexion: psycopg.Connection, habitacion_id: str, hoy: date, aplicada_hoy: str | None = None
) -> list[dict]:
    """Excepciones por fecha activas que alcanzan a la habitación (las suyas y
    las de su tipo) y que aún no terminan. `aplicada_hoy` marca la que fija
    el precio de hoy (la ganadora según precios.py)."""
    return [
        {
            "excepcion_id": e[0],
            "alcance": "habitacion" if e[1] else "tipo",
            "fecha_desde": e[2].isoformat(),
            "fecha_hasta": e[3].isoformat(),
            "precio_clp": e[4],
            "motivo": e[5],
            "aplicada_hoy": e[0] == aplicada_hoy,
        }
        for e in conexion.execute(
            "SELECT e.id, e.habitacion_id, e.fecha_desde, e.fecha_hasta, e.precio_clp, e.motivo "
            "FROM excepciones_precio e JOIN habitaciones h ON h.id = %s "
            "WHERE e.activa AND e.fecha_hasta > %s AND (e.habitacion_id = h.id OR e.tipo_id = h.tipo) "
            "ORDER BY (e.habitacion_id IS NULL), e.fecha_desde, e.creado_en, e.id",
            (habitacion_id, hoy),
        ).fetchall()
    ]


def ficha_habitacion(
    conexion: psycopg.Connection,
    habitacion_id: str,
    empresa_id: str,
    ver_documento: bool,
    ver_auditoria: bool,
    hoy: date | None = None,
) -> dict:
    """Ficha de la habitación (spec-hotel-operacion-v1 §2.6): datos, precio de
    hoy y su origen, excepciones por fecha que la alcanzan, tarifas heredadas
    archivadas por la migración 0022 (solo lectura), reservas en cualquier estado, tareas y —solo
    para administrador— la auditoría cuyo recurso es la habitación."""
    hoy = hoy or date.today()
    fila = conexion.execute(
        f"SELECT {_COLUMNAS_HABITACION} FROM habitaciones h WHERE h.id = %s", (habitacion_id,)
    ).fetchone()
    if fila is None:
        raise HabitacionInexistente("acceso denegado")
    ficha = _completar_precio_hoy(conexion, [_habitacion_a_dict(fila)], hoy)[0]
    origen = ficha.get("origen_precio_hoy") or ""
    ficha["excepciones"] = excepciones_de_habitacion(
        conexion, habitacion_id, hoy, origen.split(":", 1)[1] if origen.startswith("excepcion_") else None
    )
    ficha["tarifas_archivadas"] = [
        {
            "tarifa_id": t[0],
            "fecha_desde": t[1].isoformat(),
            "fecha_hasta": t[2].isoformat(),
            "tarifa_noche_clp": t[3],
            "registrada_en": t[4].isoformat(),
            "archivada_en": t[5].isoformat() if t[5] else None,
        }
        for t in conexion.execute(
            "SELECT t.id, t.fecha_desde, t.fecha_hasta, t.tarifa_noche_clp, t.creado_en, t.archivada_en "
            "FROM tarifas t WHERE t.habitacion_id = %s "
            "ORDER BY t.fecha_desde DESC, t.creado_en DESC, t.id DESC",
            (habitacion_id,),
        ).fetchall()
    ]
    ficha["reservas"] = list(
        reversed(buscar_reservas(conexion, empresa_id, habitacion_id=habitacion_id, ver_documento=ver_documento))
    )
    ficha["tareas"] = [
        {
            "tarea_id": t[0],
            "tipo": t[1],
            "estado": t[2],
            "creada_en": t[3].isoformat(),
            "completada_en": t[4].isoformat() if t[4] else None,
        }
        for t in conexion.execute(
            "SELECT id, tipo, estado, creado_en, completada_en FROM tareas_operativas "
            "WHERE habitacion_id = %s ORDER BY creado_en DESC, id DESC",
            (habitacion_id,),
        ).fetchall()
    ]
    if ver_auditoria:
        ficha["auditoria"] = [
            {"actor": a[0], "accion": a[1], "resultado": a[2], "registrada_en": a[3].isoformat()}
            for a in conexion.execute(
                "SELECT actor, accion, resultado, creado_en FROM auditoria WHERE recurso = %s "
                "ORDER BY creado_en DESC, id DESC",
                (habitacion_id,),
            ).fetchall()
        ]
    return ficha


def buscar_reservas(
    conexion: psycopg.Connection,
    empresa_id: str,
    fecha: date | None = None,
    estado: str | None = None,
    texto: str | None = None,
    ver_documento: bool = False,
    desde: date | None = None,
    hasta: date | None = None,
    habitacion_id: str | None = None,
) -> list[dict]:
    """Búsqueda de reservas de la empresa (spec-api-v1): filtros opcionales con
    AND, orden por inicio, id. huesped_documento solo para ROLES_DOCUMENTO.
    `desde`/`hasta` (2026-11-03): la reserva toca el periodo [desde, hasta)."""
    consulta = (
        "SELECT id, habitacion_id, inicio, fin, huesped_nombre, estado, "
        "tarifa_noche_aceptada_clp, huesped_documento, canal, grupo_id, titular_aloja "
        "FROM reservas WHERE empresa_id = %s"
    )
    parametros: list = [empresa_id]
    if fecha is not None:
        consulta += " AND inicio <= %s AND fin > %s"
        parametros += [fecha, fecha]
    if desde is not None:
        consulta += " AND fin > %s"
        parametros.append(desde)
    if hasta is not None:
        consulta += " AND inicio < %s"
        parametros.append(hasta)
    if habitacion_id is not None:
        consulta += " AND habitacion_id = %s"
        parametros.append(habitacion_id)
    if estado is not None:
        consulta += " AND estado = %s"
        parametros.append(estado)
    if texto:
        patron = f"%{texto}%"
        consulta += " AND (id ILIKE %s OR huesped_nombre ILIKE %s OR huesped_documento ILIKE %s OR habitacion_id ILIKE %s)"
        parametros += [patron, patron, patron, patron]
    consulta += " ORDER BY inicio, id"
    filas = conexion.execute(consulta, parametros).fetchall()
    items = []
    for fila in filas:
        item = {
            "reserva_id": fila[0],
            "habitacion_id": fila[1],
            "inicio": fila[2].isoformat(),
            "fin": fila[3].isoformat(),
            "huesped_nombre": fila[4],
            "estado": fila[5],
            "canal": fila[8],
            "tarifa_noche_aceptada_clp": fila[6],
            "noches": (fila[3] - fila[2]).days,
            "grupo_id": fila[9],
            "titular_aloja": bool(fila[10]) if fila[10] is not None else True,
        }
        if ver_documento:
            item["huesped_documento"] = fila[7]
        items.append(item)
    return items


def _cotizacion_single_para_upgrade(
    conexion: psycopg.Connection, hotel, empresa_id: str, habitacion_id: str, inicio: date, fin: date,
    adultos: int | None, ninos: int, personas: int | None,
):
    """Cotización a tarifa Single para un upgrade; 409 (SinCupo) si no corresponde."""
    if (adultos if adultos is not None else (personas or 1)) + (ninos or 0) != 1:
        raise SinCupo("el upgrade a tarifa Single es solo para 1 persona")
    tipo = conexion.execute("SELECT tipo FROM habitaciones WHERE id = %s", (habitacion_id,)).fetchone()
    if tipo is None or tipo[0] == "single":
        raise SinCupo("el upgrade a tarifa Single se asigna a una habitación de categoría superior")
    libres = hotel_sql.candidatas(
        conexion, hotel, empresa_id, inicio, fin, 1, datetime.now(timezone.utc),
    )
    if any(item.get("tipo") == "single" for item in libres):
        raise SinCupo("hay una habitación Single disponible: no corresponde el upgrade a tarifa Single")
    singles = [f[0] for f in conexion.execute(
        "SELECT id FROM habitaciones WHERE tipo = 'single' AND en_inventario ORDER BY id").fetchall()]
    for single_id in singles:
        cotizacion = precios.cotizar(conexion, single_id, inicio, fin)
        if cotizacion.sin_tarifa is None:
            return cotizacion
    raise SinTarifaVigente("no hay tarifa Single vigente para cotizar el upgrade")


def _cotizacion_de_agencia(cotizacion: precios.Cotizacion, monto_clp: int) -> precios.Cotizacion:
    """Reparte lo que cobró el sitio entre las noches, en pesos enteros y sin perder ninguno: la suma de
    las noches es exactamente el monto (los pesos que sobran van en las primeras noches)."""
    dias = [noche for noche, _ in cotizacion.noches]
    if monto_clp < len(dias):
        raise MontoAgenciaInvalido("el monto que cobró el sitio no alcanza a un peso por noche")
    base, resto = divmod(monto_clp, len(dias))
    return precios.Cotizacion(
        inicio=cotizacion.inicio, sin_tarifa=None,
        noches=[(dia, precios.PrecioNoche(base + (1 if i < resto else 0), "agencia")) for i, dia in enumerate(dias)],
    )


def crear_reserva(
    conexion: psycopg.Connection,
    empresa_id: str,
    habitacion_id: str,
    inicio: date,
    fin: date,
    huesped_nombre: str,
    huesped_documento: str | None,
    personas: int | None = None,
    extras: dict | None = None,
    huesped_documento_tipo: str | None = None,
    canal: str = "recepcion",
    grupo_id: str | None = None,
    titular_aloja: bool = True,
    adultos: int | None = None,
    ninos_ocupacion: int = 0,
    upgrade_a_single: bool = False,
    huesped_correo: str | None = None,
    huesped_telefono: str | None = None,
    convenio_id: str | None = None,
    cliente_id: str | None = None,
    es_huesped_provisorio: bool = False,
    monto_agencia_clp: int | None = None,
    actor: str = "sistema",
) -> dict:
    canal_normalizado = canal if canal in CANALES_RESERVA else "recepcion"
    # Alcance V1 (decisión del propietario, 2026-12-22): Booking y Airbnb se cargan a mano con el monto que
    # cobró el sitio. Sin él la reserva quedaría a tarifa del hotel sin que nadie lo note.
    if canal_normalizado == CANAL_AGENCIA_EXTERNA and monto_agencia_clp is None:
        raise MontoAgenciaInvalido("indica el monto que cobró el sitio por toda la estadía")
    if canal_normalizado != CANAL_AGENCIA_EXTERNA and monto_agencia_clp is not None:
        raise MontoAgenciaInvalido("el monto que cobró el sitio solo va en reservas de agencia externa")
    if monto_agencia_clp is not None and (convenio_id or upgrade_a_single):
        raise MontoAgenciaInvalido("una reserva de agencia externa no lleva convenio ni upgrade a tarifa Single")
    # Un RUT es una sola persona o empresa: si ya es de un cliente registrado con otro nombre, no se acepta.
    if huesped_documento and huesped_documento_tipo == "rut":
        clientes.exigir_nombre_coherente(conexion, clientes.rut_clave(huesped_documento), huesped_nombre)
    # ADP-4: si la unidad se vende y hay cupo lo decide `hotel.reservar` del dominio (tras el cerrojo de
    # fila de la unidad). Aquí solo se cotiza con el resolvedor de precios y se aplica la política del hotel.
    hotel = hotel_sql.hotel_registrado()
    # Cada noche necesita tarifa (§2.8) y cada noche se cobra con su tarifa
    # vigente (#305, DECISIÓN 2026-11-06; reemplaza D-TAR-02).
    cotizacion = precios.cotizar(conexion, habitacion_id, inicio, fin)
    if cotizacion.sin_tarifa is not None:
        raise SinTarifaVigente(f"sin tarifa vigente para {habitacion_id} la noche {cotizacion.sin_tarifa}")
    tarifa_lista = None
    total_lista = None
    diferencia_convenio = None
    convenio_aplicado = None
    cliente_final = cliente_id.strip() if isinstance(cliente_id, str) and cliente_id.strip() else None
    if upgrade_a_single and convenio_id:
        raise SinTarifaVigente("elige convenio tarifario o upgrade a tarifa Single, no ambos")
    if upgrade_a_single:
        # SPEC-UPG-01: se cobra la tarifa Single; la de la habitación asignada queda como referencia.
        tarifa_lista = cotizacion.tarifa_primera
        cotizacion = _cotizacion_single_para_upgrade(
            conexion, hotel, empresa_id, habitacion_id, inicio, fin, adultos, ninos_ocupacion, personas,
        )
    elif convenio_id:
        # SPEC-CONV-01: el servidor calcula tarifa convenio, tarifa lista y diferencia exacta.
        from . import convenios as convenios_db
        cotizacion, convenio_aplicado, tarifa_lista, diferencia_convenio = convenios_db.aplicar_a_cotizacion(
            conexion, empresa_id, convenio_id, habitacion_id, cotizacion, inicio, fin,
        )
        if cliente_final is None and convenio_aplicado.get("cliente_id"):
            cliente_final = convenio_aplicado["cliente_id"]
    elif monto_agencia_clp is not None:
        total_lista = cotizacion.total
        cotizacion = _cotizacion_de_agencia(cotizacion, monto_agencia_clp)
        # El sitio ya cobró por quienes se alojan: no se suma un recargo por niño. Los demás extras son del hotel.
        extras = {k: v for k, v in (extras or {}).items() if k != "ninos"} or None
    if cliente_final is not None:
        existe_cli = conexion.execute(
            "SELECT 1 FROM clientes WHERE id = %s",
            (cliente_final,),
        ).fetchone()
        if not existe_cli:
            raise SinTarifaVigente("cliente_id no corresponde a un cliente registrado de esta empresa")
    cuerpo_politica = politicas.de(conexion, empresa_id)["cuerpo"]
    item = politicas.enriquecer_item(
        {"habitacion_id": habitacion_id, "tarifa_noche_clp": cotizacion.tarifa_primera, "total_clp": cotizacion.total},
        cuerpo_politica, extras, iva.tasa(conexion), (fin - inicio).days,
    )
    # El mínimo de noches es una regla de venta del hotel: lo que el sitio ya vendió se recibe igual.
    if not item.get("reservable", True) and monto_agencia_clp is None:
        raise SinTarifaVigente(
            f"la estadía no cumple el mínimo de {item['minimo_noches']} noches de la política del hotel"
        )
    tarifa, total = cotizacion.tarifa_primera, item["total_clp"]
    snapshot = politicas.snapshot_para_reserva(cuerpo_politica, item)
    adultos_val = adultos if adultos is not None else (personas or 1)
    ninos_val = ninos_ocupacion if ninos_ocupacion is not None else 0
    columnas_reserva = {
        "huesped_documento_tipo": huesped_documento_tipo,
        "adultos": adultos_val,
        "ninos": ninos_val,
        "total_aceptado_clp": total,
        "politica_snapshot": psycopg.types.json.Json(snapshot),
        "recargos": psycopg.types.json.Json(item.get("recargos") or []),
        "canal": canal_normalizado,
        "titular_aloja": bool(titular_aloja) and not bool(es_huesped_provisorio),
        "es_huesped_provisorio": bool(es_huesped_provisorio),
    }
    if cliente_final is not None:
        columnas_reserva["cliente_id"] = cliente_final
    if upgrade_a_single:
        columnas_reserva.update({
            "upgrade_desde_tipo": "single",
            "tarifa_lista_clp": tarifa_lista,
            "tarifa_noche_aceptada_clp": tarifa,
        })
    elif convenio_aplicado is not None:
        columnas_reserva.update({
            "convenio_id": convenio_aplicado["convenio_id"],
            "tarifa_lista_clp": tarifa_lista,
            "diferencia_convenio_clp": diferencia_convenio,
            "tarifa_noche_aceptada_clp": tarifa,
        })
    elif monto_agencia_clp is not None:
        columnas_reserva.update({
            "monto_agencia_clp": monto_agencia_clp,
            "total_lista_clp": total_lista,
            "tarifa_noche_aceptada_clp": tarifa,
        })
    if grupo_id is not None:
        columnas_reserva["grupo_id"] = grupo_id
    creada = hotel_sql.reservar(
        conexion, hotel, empresa_id, habitacion_id, inicio, fin, huesped_nombre, huesped_documento, personas,
        columnas=columnas_reserva,
        noches=cotizacion.noches,
        recargos=item.get("recargos") or [],
    )
    reserva_id = creada["reserva_id"]
    if monto_agencia_clp is not None:
        # Es el único precio que escribe una persona: queda con autor y contra la tarifa del hotel.
        seguridad.auditar(conexion, actor, "reserva-monto-agencia", reserva_id,
                          f"monto {monto_agencia_clp}, tarifa del hotel {total_lista}")
    if titular_aloja and not es_huesped_provisorio:
        from . import huespedes as huespedes_db
        titular_id = huespedes_db.asegurar_titular_reserva(
            conexion, empresa_id, reserva_id, huesped_nombre, huesped_documento, huesped_documento_tipo,
        )
        if huesped_correo or huesped_telefono:
            conexion.execute(
                "UPDATE huespedes SET correo = COALESCE(%s, correo), telefono = COALESCE(%s, telefono), "
                "actualizado_en = now() WHERE id = %s", (huesped_correo, huesped_telefono, titular_id),
            )
    # Aviso «reserva confirmada» en la misma transacción (sin datos del huésped).
    from . import avisos

    avisos.registrar_evento(conexion, "reserva_confirmada", reserva_id, {
        "habitacion_id": habitacion_id, "inicio": inicio.isoformat(), "fin": fin.isoformat(),
        "personas": personas, "total_clp": total, "canal": canal_normalizado}, empresa_id)
    total_personas = (adultos_val or 0) + (ninos_val or 0)
    abono_sugerido_pct = None
    if convenio_aplicado is not None:
        abono_sugerido_pct = convenio_aplicado["requiere_abono_pct"]
    if total_personas > 10:
        abono_sugerido_pct = max(abono_sugerido_pct or 0, 50)
    respuesta = {
        "reserva_id": reserva_id,
        "habitacion_id": habitacion_id,
        "inicio": inicio.isoformat(),
        "fin": fin.isoformat(),
        "estado": "confirmada",
        "canal": canal_normalizado,
        "tarifa_noche_aceptada_clp": tarifa,
        "total_clp": total,
        "subtotal_noches_clp": item["subtotal_noches_clp"],
        "recargos": item.get("recargos") or [],
        "desglose": item.get("desglose"),
        "politica_cancelacion": snapshot["texto_cancelacion"],
        "personas": personas,
        "es_huesped_provisorio": bool(es_huesped_provisorio),
    }
    if convenio_aplicado is not None:
        respuesta.update({
            "convenio_id": convenio_aplicado["convenio_id"],
            "convenio_nombre": convenio_aplicado["nombre"],
            "tarifa_lista_clp": tarifa_lista,
            "diferencia_convenio_clp": diferencia_convenio,
        })
    if monto_agencia_clp is not None:
        respuesta.update({
            "monto_agencia_clp": monto_agencia_clp,
            "total_lista_clp": total_lista,
            "diferencia_agencia_clp": monto_agencia_clp - total_lista,
        })
    if cliente_final is not None:
        respuesta["cliente_id"] = cliente_final
    if abono_sugerido_pct is not None:
        respuesta["abono_sugerido_pct"] = abono_sugerido_pct
    return respuesta


def noches_de_reserva(conexion: psycopg.Connection, reserva_id: str) -> list[dict]:
    """Precio congelado por noche (vacío para reservas anteriores a la 1A)."""
    return [
        {"noche": f[0].isoformat(), "precio_clp": f[1], "origen": f[2]}
        for f in conexion.execute(
            "SELECT noche, precio_clp, origen FROM reserva_noches WHERE reserva_id = %s ORDER BY noche",
            (reserva_id,),
        ).fetchall()
    ]
