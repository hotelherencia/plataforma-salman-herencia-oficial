import { test } from 'node:test'
import assert from 'node:assert/strict'
import { avisoSinBuzon, CORREOS_HUESPED } from '../lib/correo-huesped.js'
import { resumirAtencion } from '../lib/operacion-etiquetas.js'

test('hay dos correos: confirmación y recordatorio', () => {
  assert.deepEqual(CORREOS_HUESPED.map((c) => c.id), ['confirmacion', 'recordatorio'])
})

test('encendido sin buzón de envío lo advierte; apagado o con buzón, no', () => {
  const encendido = { confirmacion: true, recordatorio: false }
  assert.match(avisoSinBuzon({ origen: 'ninguno' }, encendido), /pestaña Correo/)
  assert.match(avisoSinBuzon({ origen: 'entorno' }, encendido), /pestaña Correo/)
  assert.equal(avisoSinBuzon({ origen: 'buzon' }, encendido), '')
  assert.equal(avisoSinBuzon({ origen: 'ninguno' }, { confirmacion: false, recordatorio: false }), '')
})

test('los correos que no salieron se cuentan en lo que necesita atención', () => {
  assert.equal(resumirAtencion({ total: 1, correos_sin_enviar: [{}] }), '1 correo al huésped sin enviar')
})
