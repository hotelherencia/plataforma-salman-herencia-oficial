import { fechaATexto } from './formato.js'

/** Fecha local de hoy en AAAA-MM-DD. */
export const hoyLocal = () => new Date().toLocaleDateString('sv-SE')

/**
 * Retiro por fechas de una habitación (la API lo guarda en el rango de mantenimiento), o null si no
 * hay ninguno o ya terminó. `programado`: todavía no empieza.
 */
export function retiroPorFechas(habitacion, hoy = hoyLocal()) {
  if (!habitacion?.mantenimiento) return null
  const desde = habitacion.mantenimiento_desde || null
  const hasta = habitacion.mantenimiento_hasta || null
  if (hasta && hasta <= hoy) return null
  return { desde, hasta, motivo: habitacion.motivo_fuera_de_servicio || null, programado: Boolean(desde && desde > hoy) }
}

/** «desde 24/12/2026; vuelve a la venta el 26/12/2026» */
export function textoRetiro({ desde, hasta }) {
  return [desde && `desde ${fechaATexto(desde)}`, hasta && `vuelve a la venta el ${fechaATexto(hasta)}`].filter(Boolean).join('; ')
}

/** Revisa el formulario antes de enviarlo; devuelve el mensaje de error o null. */
export function validarRetiro({ motivo, desde, hasta }, hoy = hoyLocal()) {
  if ((motivo || '').trim().length < 3) return 'Indica el motivo del retiro (al menos 3 caracteres).'
  if (!hasta) return desde && desde !== hoy ? 'Para retirarla desde otro día, indica también cuándo vuelve a la venta.' : null
  if (hasta <= (desde || hoy) || hasta <= hoy) return 'La fecha en que vuelve a la venta debe ser posterior al inicio y a hoy.'
  return null
}

/** Cuerpo para POST /hotel/habitaciones/{id}/servicio: sin fecha de vuelta, el retiro queda abierto. */
export function cuerpoRetiro({ motivo, desde, hasta }, hoy = hoyLocal()) {
  return { en_servicio: false, motivo: motivo.trim(), ...(hasta ? { desde: desde || hoy, hasta } : {}) }
}
