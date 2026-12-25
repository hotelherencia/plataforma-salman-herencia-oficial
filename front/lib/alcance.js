// Alcance de la V1 (C01, 22-12-2026): funciones construidas que se aplazan. Espejo de servicio/alcance.py.
// La API decide (las rutas aplazadas responden 404) y GET /sesion entrega la lista: aquí solo se ocultan.

export const FUNCIONES_APLAZABLES = {
  compras: 'Compras y proveedores',
  mantencion: 'Mantención preventiva',
  contabilidad_avanzada: 'Contabilidad avanzada',
  asistente_ia: 'Asistente con IA',
}

/** ¿La función está aplazada para esta sesión? Mientras la sesión carga se trata como aplazada, para
 *  no pedir rutas que la API puede rechazar. Una API sin la lista (versión anterior) no aplaza nada. */
export function aplazada(sesion, funcion) {
  if (sesion?.fase !== 'ok') return true
  const lista = sesion.usuario?.funciones_aplazadas
  return Array.isArray(lista) && lista.includes(funcion)
}
