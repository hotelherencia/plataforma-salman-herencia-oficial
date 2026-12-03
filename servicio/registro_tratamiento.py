"""Registro de tratamiento de datos personales (requisito 3.2: SEC-002, PR01 a PR10, FR-006).

Para cada categoría de dato personal registra qué datos son y dónde están,
para qué se usan, quién puede verlos, cuánto tiempo se guardan, cómo se
borran, quién responde por ellos y qué servicios externos los reciben.

Es la fuente única: `docs/operacion/registro-tratamiento.md` se genera desde
aquí (`python -m servicio.registro_tratamiento`), y
`servicio/tests/test_registro_tratamiento.py` exige:
- las diez categorías, cada una con responsable y plazo;
- que «quién puede verlo» coincida con los roles que el código aplica;
- que cada tabla de las migraciones esté en una categoría o declarada sin
  datos personales directos (una tabla nueva obliga a clasificarla);
- que el documento generado esté al día.

Estado: REQUISITO PROPUESTO. Los plazos y responsables esperan la aprobación
del propietario (D16; requisito 3.4, propuesta del 2026-10-27 sin firma).
Origen: docs/definicion-herencia/seguridad/privacidad_retencion.csv.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .roles import ETIQUETAS

FECHA = "2026-12-03"
RESPONSABLE_DEL_TRATAMIENTO = "Herencia SpA"
ESTADO = "propuesto, con plazos y responsables pendientes de aprobación del propietario (D16)"

# Roles de servicio/roles.py. El dueño lee todo lo que lee la administración del
# hotel (servicio/rutas/comun.py): por eso aparece donde aparece admin_hotel.
ADMIN_HOTEL = ("super_admin", "administrador", "admin_hotel", "dueno")


@dataclass(frozen=True)
class Categoria:
    id: str
    nombre: str
    datos: str
    finalidad: str
    quien_ve: tuple[str, ...]
    quien_ve_detalle: str
    encargados: str
    plazo: str
    fundamento_plazo: str
    borrado_hoy: str
    como_se_borra: str
    responsable: str
    tablas: tuple[str, ...] = ()
    fuera_de_la_base: tuple[str, ...] = ()
    pendiente: str = ""
    aprobado: str | None = None  # «fecha · quién» cuando el propietario lo apruebe


CATEGORIAS: tuple[Categoria, ...] = (
    Categoria(
        id="PR01",
        nombre="Identidad del huésped",
        datos="Nombre, tipo y número de documento, nacionalidad, fecha de nacimiento, teléfono, correo y notas "
              "del huésped; titular de reservas y grupos; patente del vehículo en el estacionamiento.",
        finalidad="Registrar la estadía, identificar al huésped en la llegada y respaldar la boleta o factura "
                  "(el pasaporte justifica la factura de exportación).",
        quien_ve=ADMIN_HOTEL + ("recepcion",),
        quien_ve_detalle="Recepción y administración del hotel; el dueño en lectura. Caja y aseo no ven el "
                         "documento (ROLES_DOCUMENTO_HUESPED).",
        encargados="Railway (base de datos).",
        plazo="6 años desde la salida.",
        fundamento_plazo="Tope general propuesto en el requisito 3.4; respaldo de documentos tributarios mientras "
                         "no prescriban (Código Tributario, arts. 17 y 200).",
        borrado_hoy="No hay borrado automático. Recepción corrige la ficha y puede quitar un huésped de una reserva.",
        como_se_borra="Anonimizar: nombre a «Huésped anonimizado»; documento, nacionalidad, fecha de nacimiento, "
                      "teléfono, correo, notas y patente a vacío. Fechas y montos se conservan para la contabilidad.",
        responsable="admin_hotel",
        tablas=("huespedes", "reserva_huespedes", "reservas", "reservas_grupo", "estacionamiento_asignaciones"),
        pendiente="Tarea programada de anonimización, una vez aprobado el plazo.",
    ),
    Categoria(
        id="PR02",
        nombre="Contacto y conversaciones",
        datos="Consultas y solicitudes de la web (nombre, correo, teléfono, mensaje), contactos, consultas al "
              "agente (texto ya redactado), borradores y trazas del agente, envíos al huésped (destino enmascarado) "
              "e identificadores de conversación de WhatsApp.",
        finalidad="Responder la consulta y gestionar la solicitud o la reserva.",
        quien_ve=ADMIN_HOTEL + ("recepcion",),
        quien_ve_detalle="Recepción y administración del hotel; el dueño en lectura.",
        encargados="Railway (base de datos); Google Gemini recibe solo el texto con RUT, tarjetas, correos y "
                   "teléfonos tapados (requisito 3.5); proveedor del buzón de correo para consultas por correo.",
        plazo="12 meses desde el último movimiento si no se convierte en reserva; si se convierte, el contacto "
              "pasa a la ficha del huésped (PR01).",
        fundamento_plazo="Lo necesario para seguir la consulta y repetir la estadía; menor que el tope de 6 años "
                         "del requisito 3.4 porque no respalda documentos tributarios.",
        borrado_hoy="Parcial: el enlace de seguimiento de una consulta caduca a las 72 horas. El resto no se borra.",
        como_se_borra="Borrar consultas, solicitudes y conversaciones vencidas; anonimizar el contacto si quedó "
                      "ligado a una reserva.",
        responsable="admin_hotel",
        tablas=("contactos", "leads", "solicitudes", "consultas_agente", "borradores_agente", "trazas_agente",
                "mensajes_huesped_envios", "mensajes_whatsapp"),
        pendiente="Tarea programada de borrado, una vez aprobado el plazo.",
    ),
    Categoria(
        id="PR03",
        nombre="Restricciones alimentarias",
        datos="No hay un campo propio. La política del desayuno ofrece opción vegetariana o sin gluten «previa "
              "coordinación», así que el dato puede quedar escrito en las notas del huésped o en el mensaje de "
              "una consulta. Si revela una alergia o una enfermedad, es un dato sensible (salud).",
        finalidad="Servir un desayuno seguro a quien lo pidió.",
        quien_ve=ADMIN_HOTEL + ("recepcion",),
        quien_ve_detalle="Quien ve las notas del huésped y las consultas: recepción y administración del hotel; "
                         "el dueño en lectura. No existe un rol de cocina.",
        encargados="Railway (base de datos).",
        plazo="Hasta la salida del huésped.",
        fundamento_plazo="Solo sirve durante la estadía; la definición heredada pide minimizar y suprimir cuando "
                         "deja de ser necesario.",
        borrado_hoy="No hay borrado: queda en las notas mientras exista la ficha.",
        como_se_borra="Recepción lo quita de las notas al registrar la salida. Si se crea un campo propio, se "
                      "vacía solo en la salida.",
        responsable="admin_hotel",
        pendiente="Decidir si se crea un campo propio con borrado en la salida, o si se prohíbe anotarlo en texto "
                  "libre.",
    ),
    Categoria(
        id="PR04",
        nombre="Datos del personal",
        datos="Cuentas (nombre de usuario, correo, rol, estado del doble factor), turnos y cambios de turno, "
              "solicitudes de cambio de rol, lecturas de comunicados, sugerencias y destinatarios de avisos. "
              "La plataforma no guarda remuneraciones, asistencia ni contratos.",
        finalidad="Dar acceso según el rol, organizar los turnos y comunicar al equipo.",
        quien_ve=("super_admin", "administrador", "admin_plataforma", "admin_hotel", "dueno"),
        quien_ve_detalle="Cuentas: administración de plataforma; la administración del hotel y el dueño, en "
                         "lectura. Cada persona ve su cuenta y el rol de turnos del equipo.",
        encargados="Railway (base de datos); Google (inicio de sesión con Google: correo de la cuenta).",
        plazo="Mientras la persona trabaje en el hotel, y 2 años desde la baja de su cuenta.",
        fundamento_plazo="Respaldo ante reclamos laborales; validar con asesoría laboral.",
        borrado_hoy="No se borra: la baja desactiva la cuenta.",
        como_se_borra="A los 2 años de la baja, anonimizar el nombre y el correo de la cuenta y borrar sus turnos, "
                      "lecturas y sugerencias. El nombre de usuario que firmó cobros o cierres se conserva con "
                      "esos registros (PR05 y PR07).",
        responsable="admin_hotel",
        tablas=("usuarios", "turnos", "turno_cambios", "cambios_rol", "comunicado_lecturas", "sugerencias",
                "avisos_preferencias", "avisos_envios"),
        pendiente="La contraseña (hash Argon2) y el secreto del doble factor de usuarios siguen PR09.",
    ),
    Categoria(
        id="PR05",
        nombre="Pagos y facturas",
        datos="Pagos (medio, marca y 4 últimos dígitos de la tarjeta, código de autorización, comprobante, "
              "receptor de la factura), caja, cuentas por cobrar y por pagar, clientes empresa y su crédito, "
              "cartolas bancarias y facturas de proveedor con su archivo. Número completo de tarjeta y CVV "
              "prohibidos: la API acepta como máximo los 4 últimos dígitos.",
        finalidad="Registro contable y tributario, cobro y conciliación bancaria.",
        quien_ve=ADMIN_HOTEL + ("recepcion", "caja"),
        quien_ve_detalle="Caja y recepción registran cobros; la administración del hotel y el dueño, todo. "
                         "Las facturas de proveedor solo las ve la administración del hotel.",
        encargados="Railway (base de datos); Google Gemini lee la imagen o el PDF de la factura de proveedor "
                   "(excepción justificada: no se puede redactar); proveedor del buzón que recibe las facturas.",
        plazo="6 años desde la emisión del documento o el registro del movimiento.",
        fundamento_plazo="Conservar libros y documentos mientras no prescriban (Código Tributario, arts. 17 y "
                         "200); tope del requisito 3.4.",
        borrado_hoy="No se borra: los errores se corrigen con reversos, nunca borrando.",
        como_se_borra="Al vencer, anonimizar el receptor y los clientes que sean personas naturales y borrar los "
                      "archivos de facturas. Los totales contables se conservan.",
        responsable="admin_hotel",
        tablas=("pagos", "movimientos_directos", "caja_movimientos", "caja_turnos", "clientes", "cuentas_por_cobrar",
                "cxc_abonos", "cuentas_por_pagar", "cxp_movimientos", "documentos_proveedor", "archivos_documentos",
                "cartolas_bancarias", "cartola_movimientos", "importaciones_productos", "equivalencias_proveedor"),
        pendiente="Confirmar el plazo con el contador.",
    ),
    Categoria(
        id="PR06",
        nombre="Consentimientos",
        datos="Hoy no se registran. La web muestra el aviso de privacidad antes de enviar (requisito 3.1), pero "
              "no hay casillas de permiso ni un registro de permisos y bajas. No se envían comunicaciones "
              "comerciales.",
        finalidad="Demostrar qué permiso dio cada persona (reserva, contacto comercial, publicidad) y respetar "
                  "su baja (requisito 3.6).",
        quien_ve=("super_admin", "administrador", "admin_hotel", "dueno"),
        quien_ve_detalle="Administración del hotel y el dueño, en lectura (propuesto: aún no existe).",
        encargados="Railway (base de datos), cuando exista.",
        plazo="Mientras el permiso esté vigente, y 6 años después de retirarlo. La lista de bajas («no contactar») "
              "se conserva mientras opere el hotel, solo con el contacto normalizado.",
        fundamento_plazo="Probar el permiso ante un reclamo; tope del requisito 3.4. La baja se conserva para que "
                         "una lista antigua no vuelva a suscribir a nadie (requisito 3.6).",
        borrado_hoy="No aplica: no hay datos.",
        como_se_borra="Borrar la evidencia del permiso al vencer el plazo; la lista de bajas guarda solo el "
                      "contacto normalizado.",
        responsable="admin_hotel",
        pendiente="Crear el registro de permisos y bajas (requisito 3.6).",
    ),
    Categoria(
        id="PR07",
        nombre="Registros de acceso",
        datos="Auditoría (usuario, acción, recurso, resultado, IP), sesiones, eventos del freno del canal público "
              "(solo un hash), claves de idempotencia (guardan copia de la respuesta, que puede traer el nombre "
              "del huésped) y registros JSON del servicio (IP, usuario y ruta, ya saneados).",
        finalidad="Seguridad, detectar abusos y rendir cuentas de quién hizo qué.",
        quien_ve=("super_admin", "administrador", "admin_hotel", "recepcion", "dueno"),
        quien_ve_detalle="El historial de una consulta web lo ven recepción y la administración del hotel; la "
                         "auditoría de una reserva, solo los roles con doble factor. La auditoría completa y los "
                         "registros del servicio no tienen pantalla: solo los ve quien administra Railway.",
        encargados="Railway (base de datos y registros del servicio); Google reCAPTCHA (señales del visitante en "
                   "el canal público).",
        plazo="Auditoría: 6 años, pero la IP se borra a los 12 meses. Sesiones: 30 días desde que vencen. Claves "
              "de idempotencia: 30 días. Freno: su ventana. Registros del servicio: la retención del plan de "
              "Railway.",
        fundamento_plazo="La auditoría respalda quién cobró o anuló (evidencia contable, PR05); la IP solo sirve "
                         "para investigar incidentes recientes; lo demás es técnico.",
        borrado_hoy="Parcial: los eventos del freno se borran solos. Sesiones y claves de idempotencia no se "
                    "borran nunca (hallazgo).",
        como_se_borra="Tarea programada: borrar sesiones y claves de idempotencia vencidas, y vaciar la IP de la "
                      "auditoría con más de 12 meses.",
        responsable="admin_plataforma",
        tablas=("auditoria", "sesiones", "freno_solicitudes_eventos", "claves_idempotencia"),
        fuera_de_la_base=("Registros JSON del servicio en Railway (stdout).",),
        pendiente="Verificar cuántos días guarda los registros el plan de Railway.",
    ),
    Categoria(
        id="PR08",
        nombre="Fotos de tareas",
        datos="Fotos de incidencias y de aseo, subidas como evidencia desde el móvil.",
        finalidad="Evidencia operativa del daño o del trabajo hecho.",
        quien_ve=ADMIN_HOTEL + ("recepcion", "aseo"),
        quien_ve_detalle="Aseo, recepción y administración del hotel; el dueño en lectura.",
        encargados="Railway (base de datos).",
        plazo="180 días desde el cierre de la incidencia. Si respalda un cobro al huésped, se conserva con el "
              "cargo (PR05).",
        fundamento_plazo="La foto solo sirve mientras se resuelve la incidencia; la definición heredada la pide "
                         "opcional y sin personas ni pertenencias innecesarias.",
        borrado_hoy="No se borran.",
        como_se_borra="Borrar el archivo de la foto y dejar constancia en el historial de la incidencia.",
        responsable="admin_hotel",
        tablas=("incidencia_evidencias",),
        pendiente="Tarea programada de borrado, una vez aprobado el plazo.",
    ),
    Categoria(
        id="PR09",
        nombre="Credenciales de integración",
        datos="Claves de servicios (Gemini, SMTP, reCAPTCHA, inicio de sesión con Google, base de datos, clave que "
              "cifra los buzones) en las variables de Railway y Vercel; claves de buzones cifradas en la base; "
              "hash de contraseñas y secreto del doble factor de cada usuario.",
        finalidad="Autenticación técnica de la plataforma con sus proveedores y de cada usuario.",
        quien_ve=(),
        quien_ve_detalle="Ningún rol las ve en claro. La pantalla de buzones dice qué claves hay guardadas, nunca "
                         "su valor; las variables solo las ve quien administra Railway o Vercel.",
        encargados="Railway y Vercel (variables del despliegue).",
        plazo="Mientras la integración esté activa; se rotan ante cualquier sospecha y se revocan al desactivarla.",
        fundamento_plazo="Una credencial sin uso solo es riesgo. Nunca en el repositorio: lo bloquea la revisión "
                         "automática (claves y datos sensibles).",
        borrado_hoy="Borrar un buzón borra su clave; las variables se borran a mano en Railway o Vercel.",
        como_se_borra="Revocar en el proveedor y borrar la variable o el buzón.",
        responsable="admin_plataforma",
        tablas=("buzones_correo",),
        fuera_de_la_base=("Variables de entorno de Railway y Vercel.",),
    ),
    Categoria(
        id="PR10",
        nombre="Datos publicitarios",
        datos="No se recogen. La web y la plataforma no tienen etiquetas de medición ni píxeles, y no envían "
              "nada a redes publicitarias (requisito 3.7).",
        finalidad="Medir campañas, solo si se activa y con permiso (requisito 3.6).",
        quien_ve=(),
        quien_ve_detalle="Nadie: no hay datos.",
        encargados="Ninguno: no hay datos que enviar.",
        plazo="No se guardan. Antes de activar cualquier medición se fija aquí su plazo, solo con datos agregados.",
        fundamento_plazo="La definición heredada pide datos mínimos y no compartirlos entre sociedades.",
        borrado_hoy="No aplica: no hay datos.",
        como_se_borra="No aplica mientras no se active la medición.",
        responsable="admin_hotel",
    ),
)

# Tablas sin datos que identifiquen a una persona. Muchas apuntan a una reserva o
# a un pago por su id: quedan anónimas cuando se anonimiza la ficha (PR01, PR05).
# Otras solo guardan el nombre de usuario de quien registró, que rige PR07.
TABLAS_SIN_DATOS_DIRECTOS = frozenset({
    # Inventario, precios y configuración
    "activos", "ajustes", "ajustes_plataforma", "checklist_plantillas", "comisiones_medios", "convenios_tarifarios",
    "core_bodegas", "core_stock_bodega", "empresa_modulos", "excepciones_precio", "habitaciones",
    "mantenciones_plan", "mantenciones_realizadas", "movimientos_stock", "politica_agente", "politicas_hotel",
    "productos", "roles_catalogo", "schema_migrations", "tarifas", "tipos_habitacion",
    # Definición documental del hotel (habitaciones, insumos, proveedores, políticas declaradas)
    "doc_control_ocupacion", "doc_habitacion", "doc_ocupacion_reportada", "doc_paquete", "doc_registro", "doc_tarifa",
    # Operación: solo habitación, montos y autor
    "avisos_eventos", "biblioteca_documentos", "comunicados", "conteos_turno_fnb", "incidencia_eventos", "incidencias",
    "libro_novedades", "observaciones_direccion", "observaciones_habitacion", "reasignaciones", "tarea_subtareas",
    "tareas_generales", "tareas_operativas",
    # Contabilidad agregada: montos por reserva, pago o día
    "cargos", "cierres_diarios", "cierres_mensuales", "conciliaciones_bancarias", "efectos_nucleo",
    "imputaciones_pago", "liquidaciones", "reserva_noches",
})

DECISIONES_PENDIENTES = (
    "Aprobar los plazos y responsables de las diez categorías (D16; requisito 3.4).",
    "Nombrar a la persona a cargo de cada rol responsable (administración del hotel y de plataforma).",
    "PR03: crear un campo propio para restricciones alimentarias o prohibir anotarlas en texto libre.",
    "PR05: confirmar con el contador el plazo de 6 años.",
    "PR04: confirmar con asesoría laboral el plazo de 2 años desde la baja.",
    "Proveedor y región de cada encargado (Railway, Vercel, Google) por contrato (definición heredada).",
)


def categoria(id_: str) -> Categoria:
    return next(c for c in CATEGORIAS if c.id == id_)


def _responsable(rol: str) -> str:
    return f"{ETIQUETAS.get(rol, rol)} (`{rol}`)"


def _celda(texto: str) -> str:
    return texto.replace("|", "\\|").replace("\n", " ")


def markdown() -> str:
    """Documento legible del registro (docs/operacion/registro-tratamiento.md)."""
    lineas = [
        "# Registro de tratamiento de datos personales",
        "",
        f"Al {FECHA} · Responsable del tratamiento: {RESPONSABLE_DEL_TRATAMIENTO} · Estado: {ESTADO}.",
        "",
        "Diez categorías de datos personales, cada una con su finalidad, quién puede verla, plazo de "
        "conservación, forma de borrado y responsable (requisito 3.2: SEC-002, PR01 a PR10, FR-006). "
        "Lo que dice cómo funciona hoy la plataforma es HECHO DOCUMENTADO, verificado en el código. Plazos, "
        "formas de borrado y responsables son REQUISITO PROPUESTO hasta que el propietario los apruebe.",
        "",
        "> Generado desde `servicio/registro_tratamiento.py` con `python -m servicio.registro_tratamiento`. "
        "No se edita a mano: `servicio/tests/test_registro_tratamiento.py` exige que coincidan.",
        "",
        "## Resumen",
        "",
        "| Categoría | Responsable | Plazo propuesto | Borrado hoy | Aprobado |",
        "| --- | --- | --- | --- | --- |",
    ]
    for c in CATEGORIAS:
        lineas.append(
            f"| {c.id} · {c.nombre} | {_responsable(c.responsable)} | {_celda(c.plazo)} | {_celda(c.borrado_hoy)} "
            f"| {c.aprobado or 'Pendiente'} |"
        )
    for c in CATEGORIAS:
        lineas += [
            "",
            f"## {c.id} · {c.nombre}",
            "",
            f"- **Datos:** {c.datos}",
            f"- **Para qué:** {c.finalidad}",
            f"- **Quién puede verlo:** {c.quien_ve_detalle}"
            + (f" Roles: {', '.join(f'`{r}`' for r in c.quien_ve)}." if c.quien_ve else ""),
            f"- **Servicios externos que lo reciben:** {c.encargados}",
            f"- **Plazo (propuesto):** {c.plazo} {c.fundamento_plazo}",
            f"- **Borrado hoy:** {c.borrado_hoy}",
            f"- **Cómo se borra (propuesto):** {c.como_se_borra}",
            f"- **Responsable (propuesto):** {_responsable(c.responsable)}",
        ]
        if c.tablas or c.fuera_de_la_base:
            donde = [f"`{t}`" for t in c.tablas] + list(c.fuera_de_la_base)
            lineas.append(f"- **Dónde está:** {', '.join(donde)}")
        if c.pendiente:
            lineas.append(f"- **Pendiente:** {c.pendiente}")
    lineas += [
        "",
        "## Tablas sin datos personales directos",
        "",
        "No identifican a una persona: apuntan a una reserva o un pago por su id (quedan anónimas al "
        "anonimizar la ficha) o solo guardan el nombre de usuario de quien registró (PR07). Toda tabla nueva "
        "debe sumarse a una categoría o a esta lista; si no, la prueba falla.",
        "",
        ", ".join(f"`{t}`" for t in sorted(TABLAS_SIN_DATOS_DIRECTOS)),
        "",
        "## Decisiones pendientes",
        "",
    ]
    lineas += [f"- [ ] {d}" for d in DECISIONES_PENDIENTES]
    lineas += [
        "",
        "## Fuentes",
        "",
        "- Definición heredada: `docs/definicion-herencia/seguridad/privacidad_retencion.csv` (PR01 a PR10, "
        "PENDIENTE_APROBACION).",
        "- Requisitos 3.1 a 3.7 del documento «Requisitos de la plataforma Herencia: versión para revisión».",
        "- Roles: `servicio/roles.py`, `servicio/rutas/comun.py` (dueño en lectura, lista blanca de aseo).",
        "- Tablas: `servicio/migraciones/*.sql`.",
        "",
    ]
    return "\n".join(lineas)


RUTA_DOCUMENTO = Path(__file__).resolve().parent.parent / "docs" / "operacion" / "registro-tratamiento.md"

if __name__ == "__main__":
    RUTA_DOCUMENTO.write_text(markdown(), encoding="utf-8")
    print(f"escrito {RUTA_DOCUMENTO}")
