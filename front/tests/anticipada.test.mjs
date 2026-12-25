import { test } from 'node:test'
import assert from 'node:assert/strict'
import { confirmarAnticipada, textoAnticipada } from '../lib/anticipada.js'

const COSTO = { permitida: true, motivo: null, horas: 3, hora_llegada: '14:00', incluido_clp: 0, monto_clp: 30000 }
const reserva = (c) => ({ huesped_nombre: 'Ana', llegada_anticipada: c })

test('el costo se dice antes de registrar', () => {
  assert.equal(textoAnticipada(COSTO), 'La llegada es desde las 14:00: son 3 horas de anticipación. Se cobrarán $30.000.')
  assert.match(textoAnticipada({ ...COSTO, horas: 1, incluido_clp: 10000, monto_clp: 0 }), /1 hora de anticipación\. Ya está cobrada/)
  assert.match(textoAnticipada({ ...COSTO, incluido_clp: 10000, monto_clp: 20000 }), /\$20\.000 \(ya se cobraron \$10\.000/)
})

test('cobrar, no cobrar con motivo, desistir y llegada normal', async () => {
  let dialogo
  const con = (respuesta, motivo) => ({ confirmar: async (d) => { dialogo = d; return respuesta }, solicitarTexto: async () => motivo })
  assert.deepEqual(await confirmarAnticipada(reserva(COSTO), con(true)), { llegada_anticipada: 'cobrar' })
  assert.equal(dialogo.textoAlternativa, 'Registrar sin cobrar')
  assert.deepEqual(await confirmarAnticipada(reserva(COSTO), con('alternativa', 'cortesía')), { llegada_anticipada: 'perdonar', motivo: 'cortesía' })
  assert.equal(await confirmarAnticipada(reserva(COSTO), con('alternativa', null)), null)
  assert.equal(await confirmarAnticipada(reserva(COSTO), con(false)), null)
  dialogo = null
  assert.deepEqual(await confirmarAnticipada(reserva(null), con(true)), {})
  assert.deepEqual(await confirmarAnticipada(reserva({ ...COSTO, permitida: false }), con(true)), {})
  assert.equal(dialogo, null)
})
