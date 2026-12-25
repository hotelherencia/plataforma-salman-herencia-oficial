// Configuración → Avisos: correos que la plataforma envía sola al huésped (2026-12-25).
// Módulo puro (node --test); las reglas las aplica servicio/correo_huesped.py.

export const CORREOS_HUESPED = [
  {
    id: 'confirmacion',
    nombre: 'Confirmación de la reserva',
    descripcion: 'Sale al confirmarse la reserva, con fechas, habitación, total y política de cancelación. Solo para '
      + 'reservas hechas después de encenderlo. Booking y Airbnb no la reciben: el sitio ya envía la suya.',
  },
  {
    id: 'recordatorio',
    nombre: 'Recordatorio de la Llegada',
    descripcion: 'Sale el día antes de la Llegada, desde las 10:00 (hora de Chile). También para Booking y Airbnb.',
  },
]

/** Encendido sin buzón de envío no sale nada: hay que decirlo. '' si está todo bien o está apagado. */
export function avisoSinBuzon(canal, valor) {
  if (!valor || !(valor.confirmacion || valor.recordatorio) || canal?.origen === 'buzon') return ''
  return 'No saldrá ningún correo al huésped: falta un buzón de envío activo en la pestaña Correo.'
}
