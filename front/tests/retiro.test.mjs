// Retiro de operación con o sin fecha de vuelta (2026-12-20).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cuerpoRetiro, retiroPorFechas, textoRetiro, validarRetiro } from '../lib/retiro.js'

const HOY = '2026-12-20'
const hab = (desde, hasta) => ({ mantenimiento: true, mantenimiento_desde: desde, mantenimiento_hasta: hasta, motivo_fuera_de_servicio: 'pintura' })

test('distingue retiro vigente, programado y terminado', () => {
  assert.equal(retiroPorFechas({ mantenimiento: false }, HOY), null)
  assert.equal(retiroPorFechas(hab('2026-12-10', '2026-12-20'), HOY), null)
  assert.equal(retiroPorFechas(hab('2026-12-20', '2026-12-21'), HOY).programado, false)
  assert.equal(retiroPorFechas(hab('2026-12-24', '2026-12-26'), HOY).programado, true)
  assert.equal(textoRetiro({ desde: '2026-12-24', hasta: '2026-12-26' }), 'desde 24/12/2026; vuelve a la venta el 26/12/2026')
})

test('valida el formulario y arma el cuerpo', () => {
  assert.match(validarRetiro({ motivo: ' ', desde: HOY, hasta: '' }, HOY), /motivo/)
  assert.match(validarRetiro({ motivo: 'pintura', desde: '2026-12-24', hasta: '' }, HOY), /cuándo vuelve/)
  assert.match(validarRetiro({ motivo: 'pintura', desde: '2026-12-24', hasta: '2026-12-24' }, HOY), /posterior/)
  assert.match(validarRetiro({ motivo: 'pintura', desde: '2026-12-10', hasta: '2026-12-20' }, HOY), /posterior/)
  assert.equal(validarRetiro({ motivo: 'pintura', desde: '2026-12-24', hasta: '2026-12-26' }, HOY), null)
  assert.deepEqual(cuerpoRetiro({ motivo: ' pintura ', desde: HOY, hasta: '' }, HOY), { en_servicio: false, motivo: 'pintura' })
  assert.deepEqual(cuerpoRetiro({ motivo: 'pintura', desde: '2026-12-24', hasta: '2026-12-26' }, HOY),
    { en_servicio: false, motivo: 'pintura', desde: '2026-12-24', hasta: '2026-12-26' })
})
