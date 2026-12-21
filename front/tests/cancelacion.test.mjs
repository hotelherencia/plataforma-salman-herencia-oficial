import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { confirmarCierre, textoCerrada, textoCosto } from '../lib/cancelacion.js'

const PENALIDAD = {
  penalidad_clp: 165000, concepto: 'Cancelación fuera de plazo: 100 % de la reserva', sin_cobro: null, sin_cargo_hasta: '2026-12-20T14:00',
}
const reserva = (cancelacion) => ({ reserva_id: 'RSV-1', huesped_nombre: 'Ana', cancelacion })

test('el costo se dice antes de cancelar', () => {
  assert.equal(textoCosto(PENALIDAD), 'Se cobrarán $165.000 (100 % de la reserva). El plazo sin costo venció el 20/12/2026 14:00.')
  assert.equal(textoCosto({ penalidad_clp: 0, sin_cobro: 'dentro_de_plazo', sin_cargo_hasta: '2026-12-22T14:00' }),
    'Sin costo: está dentro del plazo, hasta el 22/12/2026 14:00.')
  assert.match(textoCosto({ penalidad_clp: 0, sin_cobro: 'agencia_externa' }), /agencia externa/)
  assert.match(textoCosto({ penalidad_clp: 0, sin_cobro: 'sin_definir' }), /no está definida/)
})

test('el aviso final dice lo que ocurrió', () => {
  assert.match(textoCerrada({ penalidad_clp: 165000 }), /cobrada: \$165\.000/)
  assert.match(textoCerrada({ penalidad_clp: 0, penalidad_perdonada_clp: 165000 }), /No se cobró la penalidad de \$165\.000/)
  assert.equal(textoCerrada({ penalidad_clp: 0, sin_cobro: 'dentro_de_plazo' }), 'Reserva cancelada. Sin penalidad (dentro del plazo).')
  assert.match(textoCerrada({ penalidad_clp: 0, sin_cobro: 'agencia_externa' }), /agencia externa/)
  assert.match(textoCerrada({ estado: 'no_llego', penalidad_clp: 165000 }), /no llegó\. Penalidad cobrada: \$165\.000/)
})

test('confirmar, desistir o no cobrar con motivo', async () => {
  let dialogo
  const con = (respuesta, motivo) => ({ confirmar: async (d) => { dialogo = d; return respuesta }, solicitarTexto: async () => motivo })
  assert.deepEqual(await confirmarCierre('cancelacion', reserva(PENALIDAD), con(true)), {})
  assert.equal(dialogo.textoAlternativa, 'Cancelar sin cobrar')
  assert.equal(await confirmarCierre('cancelacion', reserva(PENALIDAD), con(false)), null)
  assert.deepEqual(await confirmarCierre('cancelacion', reserva(PENALIDAD), con('alternativa', 'emergencia')),
    { perdonar_penalidad: true, motivo: 'emergencia' })
  assert.equal(await confirmarCierre('cancelacion', reserva(PENALIDAD), con('alternativa', null)), null)
  await confirmarCierre('cancelacion', reserva({ penalidad_clp: 0, sin_cobro: 'agencia_externa' }), con(true))
  assert.equal(dialogo.textoAlternativa, '', 'sin penalidad no hay nada que perdonar')
})

test('las dos pantallas que cancelan informan el costo con datos recién leídos', () => {
  for (const p of ['app/hotel/estadia/page.js', 'app/hotel/reservas/[id]/page.js']) {
    const t = readFileSync(new URL(`../${p}`, import.meta.url), 'utf8')
    assert.match(t, /confirmarCierre\(operacion, actual\.datos/, p)
    assert.match(t, /no_llego && \(/, p)
  }
})

test('«No llegó» usa su propio costo y advierte que no se deshace', async () => {
  let dialogo
  const r = { ...reserva({ penalidad_clp: 1, concepto: 'x: y' }), no_llego: { penalidad_clp: 165000, concepto: 'No llegó: 100 % de la reserva' } }
  const cuerpo = await confirmarCierre('no-llego', r, { confirmar: async (d) => { dialogo = d; return true } })
  assert.deepEqual(cuerpo, {})
  assert.match(dialogo.mensaje, /Ana no llegó.*Se cobrarán \$165\.000 \(100 % de la reserva\).*no se puede deshacer/)
  assert.equal(dialogo.textoAlternativa, 'Registrar sin cobrar')
})

test('Políticas permite escribir el valor de la penalidad de No-show', () => {
  const t = readFileSync(new URL('../app/hotel/configuracion/page.js', import.meta.url), 'utf8')
  assert.match(t, /setRuta\('no_show\.penalidad_valor'/)
})
