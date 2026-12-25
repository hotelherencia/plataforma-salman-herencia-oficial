# Registro de tratamiento de datos personales

Al 2026-12-03 · Responsable del tratamiento: Herencia SpA · Estado: propuesto, con plazos y responsables pendientes de aprobación del propietario (D16).

Diez categorías de datos personales, cada una con su finalidad, quién puede verla, plazo de conservación, forma de borrado y responsable (requisito 3.2: SEC-002, PR01 a PR10, FR-006). Lo que dice cómo funciona hoy la plataforma es HECHO DOCUMENTADO, verificado en el código. Plazos, formas de borrado y responsables son REQUISITO PROPUESTO hasta que el propietario los apruebe.

> Generado desde `servicio/registro_tratamiento.py` con `python -m servicio.registro_tratamiento`. No se edita a mano: `servicio/tests/test_registro_tratamiento.py` exige que coincidan.

## Resumen

| Categoría | Responsable | Plazo propuesto | Borrado hoy | Aprobado |
| --- | --- | --- | --- | --- |
| PR01 · Identidad del huésped | Administrador del hotel (`admin_hotel`) | 6 años desde la salida. | No hay borrado automático. Recepción corrige la ficha y puede quitar un huésped de una reserva. | Pendiente |
| PR02 · Contacto y conversaciones | Administrador del hotel (`admin_hotel`) | 12 meses desde el último movimiento si no se convierte en reserva; si se convierte, el contacto pasa a la ficha del huésped (PR01). | Parcial: el enlace de seguimiento de una consulta caduca a las 72 horas. El resto no se borra. | Pendiente |
| PR03 · Restricciones alimentarias | Administrador del hotel (`admin_hotel`) | Hasta la salida del huésped. | No hay borrado: queda en las notas mientras exista la ficha. | Pendiente |
| PR04 · Datos del personal | Administrador del hotel (`admin_hotel`) | Mientras la persona trabaje en el hotel, y 2 años desde la baja de su cuenta. | No se borra: la baja desactiva la cuenta. | Pendiente |
| PR05 · Pagos y facturas | Administrador del hotel (`admin_hotel`) | 6 años desde la emisión del documento o el registro del movimiento. | No se borra: los errores se corrigen con reversos, nunca borrando. | Pendiente |
| PR06 · Consentimientos | Administrador del hotel (`admin_hotel`) | Mientras el permiso esté vigente, y 6 años después de retirarlo. La lista de bajas («no contactar») se conserva mientras opere el hotel, solo con el contacto normalizado. | No aplica: no hay datos. | Pendiente |
| PR07 · Registros de acceso | Administrador de plataforma (`admin_plataforma`) | Auditoría: 6 años, pero la IP se borra a los 12 meses. Sesiones: 30 días desde que vencen. Claves de idempotencia: 30 días. Freno: su ventana. Registros del servicio: la retención del plan de Railway. | Parcial: los eventos del freno se borran solos. Sesiones y claves de idempotencia no se borran nunca (hallazgo). | Pendiente |
| PR08 · Fotos de tareas | Administrador del hotel (`admin_hotel`) | 180 días desde el cierre de la incidencia. Si respalda un cobro al huésped, se conserva con el cargo (PR05). | No se borran. | Pendiente |
| PR09 · Credenciales de integración | Administrador de plataforma (`admin_plataforma`) | Mientras la integración esté activa; se rotan ante cualquier sospecha y se revocan al desactivarla. | Borrar un buzón borra su clave; las variables se borran a mano en Railway o Vercel. | Pendiente |
| PR10 · Datos publicitarios | Administrador del hotel (`admin_hotel`) | No se guardan. Antes de activar cualquier medición se fija aquí su plazo, solo con datos agregados. | No aplica: no hay datos. | Pendiente |

## PR01 · Identidad del huésped

- **Datos:** Nombre, tipo y número de documento, nacionalidad, fecha de nacimiento, teléfono, correo y notas del huésped; titular de reservas y grupos; patente del vehículo en el estacionamiento.
- **Para qué:** Registrar la estadía, identificar al huésped en la llegada y respaldar la boleta o factura (el pasaporte justifica la factura de exportación).
- **Quién puede verlo:** Recepción y administración del hotel; el dueño en lectura. Caja y aseo no ven el documento (ROLES_DOCUMENTO_HUESPED). Roles: `super_admin`, `administrador`, `admin_hotel`, `dueno`, `recepcion`.
- **Servicios externos que lo reciben:** Railway (base de datos).
- **Plazo (propuesto):** 6 años desde la salida. Tope general propuesto en el requisito 3.4; respaldo de documentos tributarios mientras no prescriban (Código Tributario, arts. 17 y 200).
- **Borrado hoy:** No hay borrado automático. Recepción corrige la ficha y puede quitar un huésped de una reserva.
- **Cómo se borra (propuesto):** Anonimizar: nombre a «Huésped anonimizado»; documento, nacionalidad, fecha de nacimiento, teléfono, correo, notas y patente a vacío. Fechas y montos se conservan para la contabilidad.
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)
- **Dónde está:** `huespedes`, `reserva_huespedes`, `reservas`, `reservas_grupo`, `estacionamiento_asignaciones`
- **Pendiente:** Tarea programada de anonimización, una vez aprobado el plazo.

## PR02 · Contacto y conversaciones

- **Datos:** Consultas y solicitudes de la web (nombre, correo, teléfono, mensaje), contactos, consultas al agente (texto ya redactado), borradores y trazas del agente, envíos al huésped (destino enmascarado) e identificadores de conversación de WhatsApp.
- **Para qué:** Responder la consulta y gestionar la solicitud o la reserva.
- **Quién puede verlo:** Recepción y administración del hotel; el dueño en lectura. Roles: `super_admin`, `administrador`, `admin_hotel`, `dueno`, `recepcion`.
- **Servicios externos que lo reciben:** Railway (base de datos); Google Gemini recibe solo el texto con RUT, tarjetas, correos y teléfonos tapados (requisito 3.5); proveedor del buzón de correo para consultas por correo.
- **Plazo (propuesto):** 12 meses desde el último movimiento si no se convierte en reserva; si se convierte, el contacto pasa a la ficha del huésped (PR01). Lo necesario para seguir la consulta y repetir la estadía; menor que el tope de 6 años del requisito 3.4 porque no respalda documentos tributarios.
- **Borrado hoy:** Parcial: el enlace de seguimiento de una consulta caduca a las 72 horas. El resto no se borra.
- **Cómo se borra (propuesto):** Borrar consultas, solicitudes y conversaciones vencidas; anonimizar el contacto si quedó ligado a una reserva.
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)
- **Dónde está:** `contactos`, `leads`, `solicitudes`, `consultas_agente`, `borradores_agente`, `trazas_agente`, `mensajes_huesped_envios`, `mensajes_whatsapp`
- **Pendiente:** Tarea programada de borrado, una vez aprobado el plazo.

## PR03 · Restricciones alimentarias

- **Datos:** No hay un campo propio. La política del desayuno ofrece opción vegetariana o sin gluten «previa coordinación», así que el dato puede quedar escrito en las notas del huésped o en el mensaje de una consulta. Si revela una alergia o una enfermedad, es un dato sensible (salud).
- **Para qué:** Servir un desayuno seguro a quien lo pidió.
- **Quién puede verlo:** Quien ve las notas del huésped y las consultas: recepción y administración del hotel; el dueño en lectura. No existe un rol de cocina. Roles: `super_admin`, `administrador`, `admin_hotel`, `dueno`, `recepcion`.
- **Servicios externos que lo reciben:** Railway (base de datos).
- **Plazo (propuesto):** Hasta la salida del huésped. Solo sirve durante la estadía; la definición heredada pide minimizar y suprimir cuando deja de ser necesario.
- **Borrado hoy:** No hay borrado: queda en las notas mientras exista la ficha.
- **Cómo se borra (propuesto):** Recepción lo quita de las notas al registrar la salida. Si se crea un campo propio, se vacía solo en la salida.
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)
- **Pendiente:** Decidir si se crea un campo propio con borrado en la salida, o si se prohíbe anotarlo en texto libre.

## PR04 · Datos del personal

- **Datos:** Cuentas (nombre de usuario, correo, rol, estado del doble factor), turnos y cambios de turno, solicitudes de cambio de rol, lecturas de comunicados, sugerencias y destinatarios de avisos. La plataforma no guarda remuneraciones, asistencia ni contratos.
- **Para qué:** Dar acceso según el rol, organizar los turnos y comunicar al equipo.
- **Quién puede verlo:** Cuentas: administración de plataforma; la administración del hotel y el dueño, en lectura. Cada persona ve su cuenta y el rol de turnos del equipo. Roles: `super_admin`, `administrador`, `admin_plataforma`, `admin_hotel`, `dueno`.
- **Servicios externos que lo reciben:** Railway (base de datos); Google (inicio de sesión con Google: correo de la cuenta).
- **Plazo (propuesto):** Mientras la persona trabaje en el hotel, y 2 años desde la baja de su cuenta. Respaldo ante reclamos laborales; validar con asesoría laboral.
- **Borrado hoy:** No se borra: la baja desactiva la cuenta.
- **Cómo se borra (propuesto):** A los 2 años de la baja, anonimizar el nombre y el correo de la cuenta y borrar sus turnos, lecturas y sugerencias. El nombre de usuario que firmó cobros o cierres se conserva con esos registros (PR05 y PR07).
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)
- **Dónde está:** `usuarios`, `turnos`, `turno_cambios`, `cambios_rol`, `comunicado_lecturas`, `sugerencias`, `avisos_preferencias`, `avisos_envios`
- **Pendiente:** La contraseña (hash Argon2) y el secreto del doble factor de usuarios siguen PR09.

## PR05 · Pagos y facturas

- **Datos:** Pagos (medio, marca y 4 últimos dígitos de la tarjeta, código de autorización, comprobante, receptor de la factura), caja, cuentas por cobrar y por pagar, clientes empresa y su crédito, cartolas bancarias y facturas de proveedor con su archivo. Número completo de tarjeta y CVV prohibidos: la API acepta como máximo los 4 últimos dígitos.
- **Para qué:** Registro contable y tributario, cobro y conciliación bancaria.
- **Quién puede verlo:** Caja y recepción registran cobros; la administración del hotel y el dueño, todo. Las facturas de proveedor solo las ve la administración del hotel. Roles: `super_admin`, `administrador`, `admin_hotel`, `dueno`, `recepcion`, `caja`.
- **Servicios externos que lo reciben:** Railway (base de datos); Google Gemini lee la imagen o el PDF de la factura de proveedor (excepción justificada: no se puede redactar); proveedor del buzón que recibe las facturas.
- **Plazo (propuesto):** 6 años desde la emisión del documento o el registro del movimiento. Conservar libros y documentos mientras no prescriban (Código Tributario, arts. 17 y 200); tope del requisito 3.4.
- **Borrado hoy:** No se borra: los errores se corrigen con reversos, nunca borrando.
- **Cómo se borra (propuesto):** Al vencer, anonimizar el receptor y los clientes que sean personas naturales y borrar los archivos de facturas. Los totales contables se conservan.
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)
- **Dónde está:** `pagos`, `movimientos_directos`, `caja_movimientos`, `caja_turnos`, `clientes`, `cuentas_por_cobrar`, `cxc_abonos`, `cuentas_por_pagar`, `cxp_movimientos`, `documentos_proveedor`, `archivos_documentos`, `cartolas_bancarias`, `cartola_movimientos`, `importaciones_productos`, `equivalencias_proveedor`
- **Pendiente:** Confirmar el plazo con el contador.

## PR06 · Consentimientos

- **Datos:** Hoy no se registran. La web muestra el aviso de privacidad antes de enviar (requisito 3.1), pero no hay casillas de permiso ni un registro de permisos y bajas. No se envían comunicaciones comerciales.
- **Para qué:** Demostrar qué permiso dio cada persona (reserva, contacto comercial, publicidad) y respetar su baja (requisito 3.6).
- **Quién puede verlo:** Administración del hotel y el dueño, en lectura (propuesto: aún no existe). Roles: `super_admin`, `administrador`, `admin_hotel`, `dueno`.
- **Servicios externos que lo reciben:** Railway (base de datos), cuando exista.
- **Plazo (propuesto):** Mientras el permiso esté vigente, y 6 años después de retirarlo. La lista de bajas («no contactar») se conserva mientras opere el hotel, solo con el contacto normalizado. Probar el permiso ante un reclamo; tope del requisito 3.4. La baja se conserva para que una lista antigua no vuelva a suscribir a nadie (requisito 3.6).
- **Borrado hoy:** No aplica: no hay datos.
- **Cómo se borra (propuesto):** Borrar la evidencia del permiso al vencer el plazo; la lista de bajas guarda solo el contacto normalizado.
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)
- **Pendiente:** Crear el registro de permisos y bajas (requisito 3.6).

## PR07 · Registros de acceso

- **Datos:** Auditoría (usuario, acción, recurso, resultado, IP), sesiones, eventos del freno del canal público (solo un hash), claves de idempotencia (guardan copia de la respuesta, que puede traer el nombre del huésped) y registros JSON del servicio (IP, usuario y ruta, ya saneados).
- **Para qué:** Seguridad, detectar abusos y rendir cuentas de quién hizo qué.
- **Quién puede verlo:** El historial de una consulta web lo ven recepción y la administración del hotel; la auditoría de una reserva, solo los roles con doble factor. La auditoría completa y los registros del servicio no tienen pantalla: solo los ve quien administra Railway. Roles: `super_admin`, `administrador`, `admin_hotel`, `recepcion`, `dueno`.
- **Servicios externos que lo reciben:** Railway (base de datos y registros del servicio); Google reCAPTCHA (señales del visitante en el canal público).
- **Plazo (propuesto):** Auditoría: 6 años, pero la IP se borra a los 12 meses. Sesiones: 30 días desde que vencen. Claves de idempotencia: 30 días. Freno: su ventana. Registros del servicio: la retención del plan de Railway. La auditoría respalda quién cobró o anuló (evidencia contable, PR05); la IP solo sirve para investigar incidentes recientes; lo demás es técnico.
- **Borrado hoy:** Parcial: los eventos del freno se borran solos. Sesiones y claves de idempotencia no se borran nunca (hallazgo).
- **Cómo se borra (propuesto):** Tarea programada: borrar sesiones y claves de idempotencia vencidas, y vaciar la IP de la auditoría con más de 12 meses.
- **Responsable (propuesto):** Administrador de plataforma (`admin_plataforma`)
- **Dónde está:** `auditoria`, `sesiones`, `freno_solicitudes_eventos`, `claves_idempotencia`, Registros JSON del servicio en Railway (stdout).
- **Pendiente:** Verificar cuántos días guarda los registros el plan de Railway.

## PR08 · Fotos de tareas

- **Datos:** Fotos de incidencias y de aseo, subidas como evidencia desde el móvil.
- **Para qué:** Evidencia operativa del daño o del trabajo hecho.
- **Quién puede verlo:** Aseo, recepción y administración del hotel; el dueño en lectura. Roles: `super_admin`, `administrador`, `admin_hotel`, `dueno`, `recepcion`, `aseo`.
- **Servicios externos que lo reciben:** Railway (base de datos).
- **Plazo (propuesto):** 180 días desde el cierre de la incidencia. Si respalda un cobro al huésped, se conserva con el cargo (PR05). La foto solo sirve mientras se resuelve la incidencia; la definición heredada la pide opcional y sin personas ni pertenencias innecesarias.
- **Borrado hoy:** No se borran.
- **Cómo se borra (propuesto):** Borrar el archivo de la foto y dejar constancia en el historial de la incidencia.
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)
- **Dónde está:** `incidencia_evidencias`
- **Pendiente:** Tarea programada de borrado, una vez aprobado el plazo.

## PR09 · Credenciales de integración

- **Datos:** Claves de servicios (Gemini, SMTP, reCAPTCHA, inicio de sesión con Google, base de datos, clave que cifra los buzones) en las variables de Railway y Vercel; claves de buzones cifradas en la base; hash de contraseñas y secreto del doble factor de cada usuario.
- **Para qué:** Autenticación técnica de la plataforma con sus proveedores y de cada usuario.
- **Quién puede verlo:** Ningún rol las ve en claro. La pantalla de buzones dice qué claves hay guardadas, nunca su valor; las variables solo las ve quien administra Railway o Vercel.
- **Servicios externos que lo reciben:** Railway y Vercel (variables del despliegue).
- **Plazo (propuesto):** Mientras la integración esté activa; se rotan ante cualquier sospecha y se revocan al desactivarla. Una credencial sin uso solo es riesgo. Nunca en el repositorio: lo bloquea la revisión automática (claves y datos sensibles).
- **Borrado hoy:** Borrar un buzón borra su clave; las variables se borran a mano en Railway o Vercel.
- **Cómo se borra (propuesto):** Revocar en el proveedor y borrar la variable o el buzón.
- **Responsable (propuesto):** Administrador de plataforma (`admin_plataforma`)
- **Dónde está:** `buzones_correo`, Variables de entorno de Railway y Vercel.

## PR10 · Datos publicitarios

- **Datos:** No se recogen. La web y la plataforma no tienen etiquetas de medición ni píxeles, y no envían nada a redes publicitarias (requisito 3.7).
- **Para qué:** Medir campañas, solo si se activa y con permiso (requisito 3.6).
- **Quién puede verlo:** Nadie: no hay datos.
- **Servicios externos que lo reciben:** Ninguno: no hay datos que enviar.
- **Plazo (propuesto):** No se guardan. Antes de activar cualquier medición se fija aquí su plazo, solo con datos agregados. La definición heredada pide datos mínimos y no compartirlos entre sociedades.
- **Borrado hoy:** No aplica: no hay datos.
- **Cómo se borra (propuesto):** No aplica mientras no se active la medición.
- **Responsable (propuesto):** Administrador del hotel (`admin_hotel`)

## Tablas sin datos personales directos

No identifican a una persona: apuntan a una reserva o un pago por su id (quedan anónimas al anonimizar la ficha) o solo guardan el nombre de usuario de quien registró (PR07). Toda tabla nueva debe sumarse a una categoría o a esta lista; si no, la prueba falla.

`activos`, `ajustes`, `ajustes_plataforma`, `avisos_eventos`, `biblioteca_documentos`, `cargos`, `checklist_plantillas`, `cierres_diarios`, `cierres_mensuales`, `comisiones_medios`, `comunicados`, `conciliaciones_bancarias`, `conteos_turno_fnb`, `convenios_tarifarios`, `core_bodegas`, `core_stock_bodega`, `doc_control_ocupacion`, `doc_habitacion`, `doc_ocupacion_reportada`, `doc_paquete`, `doc_registro`, `doc_tarifa`, `efectos_nucleo`, `empresa_modulos`, `excepciones_precio`, `habitaciones`, `imputaciones_pago`, `incidencia_eventos`, `incidencias`, `libro_novedades`, `liquidaciones`, `mantenciones_plan`, `mantenciones_realizadas`, `movimientos_stock`, `observaciones_direccion`, `observaciones_habitacion`, `politica_agente`, `politicas_hotel`, `productos`, `reasignaciones`, `reserva_noches`, `roles_catalogo`, `schema_migrations`, `tarea_subtareas`, `tareas_generales`, `tareas_operativas`, `tarifas`, `tipos_habitacion`

## Decisiones pendientes

- [ ] Aprobar los plazos y responsables de las diez categorías (D16; requisito 3.4).
- [ ] Nombrar a la persona a cargo de cada rol responsable (administración del hotel y de plataforma).
- [ ] PR03: crear un campo propio para restricciones alimentarias o prohibir anotarlas en texto libre.
- [ ] PR05: confirmar con el contador el plazo de 6 años.
- [ ] PR04: confirmar con asesoría laboral el plazo de 2 años desde la baja.
- [ ] Proveedor y región de cada encargado (Railway, Vercel, Google) por contrato (definición heredada).

## Fuentes

- Definición heredada: `docs/definicion-herencia/seguridad/privacidad_retencion.csv` (PR01 a PR10, PENDIENTE_APROBACION).
- Requisitos 3.1 a 3.7 del documento «Requisitos de la plataforma Herencia: versión para revisión».
- Roles: `servicio/roles.py`, `servicio/rutas/comun.py` (dueño en lectura, lista blanca de aseo).
- Tablas: `servicio/migraciones/*.sql`.
