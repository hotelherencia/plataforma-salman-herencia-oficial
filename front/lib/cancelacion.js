// Cancelar una reserva o registrar que el huésped no llegó: se informa el costo antes de confirmar y,
// si hay penalidad, se puede perdonar con motivo. Módulo puro (node --test); el cálculo lo hace siempre la API.
import { fechaHora } from './formato.js'

const pesos = (n) => `$${Number(n || 0).toLocaleString('es-CL')}`

const SIN_COBRO = {
  agencia_externa: 'Sin costo del hotel: es una reserva de agencia externa y rigen las condiciones de la agencia.',
  sin_definir: 'No se cobrará nada: la penalidad no está definida en la política de esta reserva. Revisa el caso con Administración.',
  sin_costo: 'Sin costo, según la política de esta reserva.',
}

/** Qué se cobrará, en una frase. `costo` es `cancelacion` o `no_llego` del detalle de la reserva. */
export function textoCosto(costo) {
  if (!costo) return 'Se aplica la política de la reserva.'
  if (costo.penalidad_clp > 0) {
    const detalle = String(costo.concepto || '').split(': ')[1]
    const plazo = costo.sin_cargo_hasta ? ` El plazo sin costo venció el ${fechaHora(costo.sin_cargo_hasta)}.` : ''
    return `Se cobrarán ${pesos(costo.penalidad_clp)}${detalle ? ` (${detalle})` : ''}.${plazo}`
  }
  if (costo.sin_cobro === 'dentro_de_plazo') return `Sin costo: está dentro del plazo, hasta el ${fechaHora(costo.sin_cargo_hasta)}.`
  return SIN_COBRO[costo.sin_cobro] || 'Sin costo.'
}

/** Aviso final con lo que de verdad ocurrió, incluido por qué no se cobró. */
export function textoCerrada(datos) {
  const hecho = datos.estado === 'no_llego' ? 'Registrado: el huésped no llegó.' : 'Reserva cancelada.'
  if (datos.penalidad_clp) return `${hecho} Penalidad cobrada: ${pesos(datos.penalidad_clp)}.`
  if (datos.penalidad_perdonada_clp) return `${hecho} No se cobró la penalidad de ${pesos(datos.penalidad_perdonada_clp)}.`
  const motivo = {
    dentro_de_plazo: ' (dentro del plazo)', agencia_externa: ' (reserva de agencia externa)',
    sin_definir: ' (penalidad sin definir en la política)',
  }[datos.sin_cobro] || ''
  return `${hecho} Sin penalidad${motivo}.`
}

const OPERACIONES = {
  cancelacion: {
    costo: 'cancelacion', titulo: 'Cancelar reserva', pregunta: (r) => `¿Cancelar la reserva ${r.reserva_id} de ${r.huesped_nombre}?`,
    advertencia: '', conCobro: 'Cancelar y cobrar', sinCobro: 'Cancelar sin cobrar', gratis: 'Cancelar reserva',
  },
  'no-llego': {
    costo: 'no_llego', titulo: 'El huésped no llegó', pregunta: (r) => `¿Registrar que ${r.huesped_nombre} no llegó (reserva ${r.reserva_id})?`,
    advertencia: ' La habitación queda libre y no se puede deshacer: si aparece, habrá que crear otra reserva.',
    conCobro: 'Registrar y cobrar', sinCobro: 'Registrar sin cobrar', gratis: 'Registrar que no llegó',
  },
}

/**
 * Muestra el costo y pide confirmación para `operacion` («cancelacion» o «no-llego»). Devuelve el
 * cuerpo para la API, o null si la persona desiste. `reserva` debe venir recién leída: el plazo puede
 * vencer con la pantalla abierta.
 */
export async function confirmarCierre(operacion, reserva, { confirmar, solicitarTexto }) {
  const op = OPERACIONES[operacion]
  const costo = reserva[op.costo]
  const cobra = costo?.penalidad_clp > 0
  const respuesta = await confirmar({
    titulo: op.titulo,
    mensaje: `${op.pregunta(reserva)} ${textoCosto(costo)}${op.advertencia}`,
    textoConfirmar: cobra ? op.conCobro : op.gratis,
    textoCancelar: 'Volver',
    textoAlternativa: cobra ? op.sinCobro : '',
    variante: 'peligro',
  })
  if (!respuesta) return null
  if (respuesta !== 'alternativa') return {}
  const motivo = await solicitarTexto({
    titulo: 'No cobrar la penalidad',
    mensaje: `No se cobrarán los ${pesos(costo.penalidad_clp)} de penalidad. El motivo queda registrado con tu usuario.`,
    etiqueta: 'Motivo',
    placeholder: 'Ej.: emergencia médica del huésped',
    minCaracteres: 3,
    maxCaracteres: 150,
    mensajeMinimo: 'Indica un motivo de al menos 3 caracteres.',
    textoConfirmar: op.sinCobro,
    textoCancelar: 'Volver',
    variante: 'peligro',
  })
  return motivo ? { perdonar_penalidad: true, motivo } : null
}
