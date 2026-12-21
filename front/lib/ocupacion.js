// Enlace de una noche disponible de la rejilla de Ocupación a «Nueva reserva».
const PERSONAS_POR_DEFECTO = 2

/** Noche siguiente a «aaaa-mm-dd» (en UTC: no depende del huso del navegador). */
export function diaSiguiente(iso) {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + 1)
  return d.toISOString().slice(0, 10)
}

/** «Nueva reserva» con la habitación y esa noche puestas. Las personas nunca superan la capacidad:
 *  una single parte en 1, o la oferta no la incluiría. */
export function enlaceNuevaReserva(habitacionId, fecha, capacidad) {
  const personas = Math.max(1, Math.min(PERSONAS_POR_DEFECTO, Number(capacidad) || PERSONAS_POR_DEFECTO))
  const q = new URLSearchParams({ habitacion_id: habitacionId, inicio: fecha, fin: diaSiguiente(fecha), personas: String(personas) })
  return `/hotel/reserva?${q}`
}

/** Opciones de «Personas que ingresan» en la Llegada: de 1 a la capacidad de la habitación.
 *  Sin capacidad conocida se ofrece al menos lo reservado; la API valida el tope real. */
export function opcionesPersonas(capacidad, personasReserva) {
  const tope = Math.max(1, Number(capacidad) || Number(personasReserva) || 1)
  return Array.from({ length: tope }, (_, i) => i + 1)
}
