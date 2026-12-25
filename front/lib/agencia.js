// Reservas de agencia externa (Booking, Airbnb): recepción las carga a mano con el monto que cobró el
// sitio por toda la estadía (alcance V1, 2026-12-22). Módulo puro (node --test).
const clp = (n) => `$${Number(n || 0).toLocaleString('es-CL')}`

export const CANAL_AGENCIA = 'ota'
export const ETIQUETA_MONTO_AGENCIA = 'Monto que cobró el sitio'
export const AYUDA_MONTO_AGENCIA = 'Total de la estadía en pesos, con IVA y sin descontar la comisión. Reemplaza la tarifa del hotel.'

export const esAgencia = (canal) => canal === CANAL_AGENCIA

const entero = (valor) => /^\d+$/.test(String(valor ?? '').trim()) && Number(valor) > 0

/** Par para `camposFaltantes`: solo se exige en una reserva de agencia externa. */
export function montoAgenciaRequerido(canal, monto) {
  return esAgencia(canal) ? [[entero(monto) ? monto : '', ETIQUETA_MONTO_AGENCIA]] : []
}

/** Lo que viaja a la API: nada si la reserva no es de agencia. */
export function montoAgenciaParaEnviar(canal, monto) {
  return esAgencia(canal) ? { monto_agencia_clp: Number(monto) } : {}
}

/** Al elegir agencia externa se quitan convenio y upgrade: el precio es el del sitio. */
export function alCambiarCanal(campos, canal) {
  return { ...campos, canal, ...(esAgencia(canal) ? { convenio_id: '', upgrade_a_single: false } : {}) }
}

/** Comparación para la ficha: «$60.000 · $5.000 más que la tarifa del hotel ($55.000)». */
export function textoMontoAgencia(monto, lista) {
  if (!monto) return ''
  if (!lista) return clp(monto)
  const diferencia = monto - lista
  if (diferencia === 0) return `${clp(monto)} · igual a la tarifa del hotel`
  return `${clp(monto)} · ${clp(Math.abs(diferencia))} ${diferencia > 0 ? 'más' : 'menos'} que la tarifa del hotel (${clp(lista)})`
}
