// Llegada antes de la hora: se informa el costo y recepción decide cobrar o no cobrar con motivo.
// Módulo puro (node --test); el monto lo calcula siempre la API.
const pesos = (n) => `$${Number(n || 0).toLocaleString('es-CL')}`

/** Qué se cobrará, en una frase. `costo` es `llegada_anticipada` del detalle de la reserva. */
export function textoAnticipada(costo) {
  const horas = `${costo.horas} ${costo.horas === 1 ? 'hora' : 'horas'}`
  const inicio = `La llegada es desde las ${costo.hora_llegada}: son ${horas} de anticipación.`
  if (costo.monto_clp > 0) {
    const previo = costo.incluido_clp > 0 ? ` (ya se cobraron ${pesos(costo.incluido_clp)} al reservar)` : ''
    return `${inicio} Se cobrarán ${pesos(costo.monto_clp)}${previo}.`
  }
  return costo.incluido_clp > 0 ? `${inicio} Ya está cobrada en la reserva.` : `${inicio} Sin costo, según la política de esta reserva.`
}

/**
 * Pide la decisión y devuelve lo que se agrega al cuerpo de la Llegada; {} si no es anticipada, o null si
 * la persona desiste. `reserva` debe venir recién leída: el costo cambia con la hora.
 */
export async function confirmarAnticipada(reserva, { confirmar, solicitarTexto }) {
  const costo = reserva?.llegada_anticipada
  if (!costo?.permitida) return {} // no es anticipada, o la API explica por qué no se admite
  const cobra = costo.monto_clp > 0
  const respuesta = await confirmar({
    titulo: 'Llegada anticipada',
    mensaje: `¿Registrar ahora la Llegada de ${reserva.huesped_nombre}? ${textoAnticipada(costo)}`,
    textoConfirmar: cobra ? 'Registrar y cobrar' : 'Registrar Llegada',
    textoCancelar: 'Volver',
    textoAlternativa: cobra ? 'Registrar sin cobrar' : '',
  })
  if (!respuesta) return null
  if (respuesta !== 'alternativa') return { llegada_anticipada: 'cobrar' }
  const motivo = await solicitarTexto({
    titulo: 'No cobrar la llegada anticipada',
    mensaje: `No se cobrarán los ${pesos(costo.monto_clp)}. El motivo queda registrado con tu usuario.`,
    etiqueta: 'Motivo',
    placeholder: 'Ej.: cortesía autorizada por Administración',
    minCaracteres: 3,
    maxCaracteres: 150,
    mensajeMinimo: 'Indica un motivo de al menos 3 caracteres.',
    textoConfirmar: 'Registrar sin cobrar',
    textoCancelar: 'Volver',
  })
  return motivo ? { llegada_anticipada: 'perdonar', motivo } : null
}
