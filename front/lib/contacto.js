// Contacto del huésped en «Nueva reserva»: recepción debe dejar al menos un correo o un teléfono.
// Módulo puro (node --test). El formato es el mismo de la solicitud pública.
import { errorCorreo, errorTelefono } from '../app/reservar/continuidad.js'

export const FALTA_CONTACTO = 'Correo o teléfono'

const limpio = (valor) => String(valor || '').trim()

/** Par para `camposFaltantes`: basta con uno de los dos. En una reserva provisoria no se exige. */
export function contactoRequerido({ correo, telefono, es_huesped_provisorio: provisoria }) {
  return provisoria ? [] : [[limpio(correo) || limpio(telefono), FALTA_CONTACTO]]
}

/** Error de formato de lo que se haya escrito, o '' si está bien. */
export function errorContacto({ correo, telefono, es_huesped_provisorio: provisoria }) {
  if (provisoria) return ''
  return (limpio(correo) && errorCorreo(correo)) || (limpio(telefono) && errorTelefono(telefono)) || ''
}

/** Lo que viaja a la API: solo los datos escritos. En provisoria nada, porque la reserva no los guarda. */
export function contactoParaEnviar({ correo, telefono, es_huesped_provisorio: provisoria }) {
  if (provisoria) return {}
  return {
    ...(limpio(correo) ? { correo: limpio(correo) } : {}),
    ...(limpio(telefono) ? { telefono: limpio(telefono) } : {}),
  }
}
