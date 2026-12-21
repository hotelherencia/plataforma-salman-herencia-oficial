import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { contactoParaEnviar, contactoRequerido, errorContacto, FALTA_CONTACTO } from '../lib/contacto.js'

const falta = (c) => contactoRequerido(c).filter(([valor]) => !valor).map(([, etiqueta]) => etiqueta)

test('nueva reserva: exige al menos un correo o un teléfono', () => {
  assert.deepEqual(falta({ correo: '', telefono: '' }), [FALTA_CONTACTO])
  assert.deepEqual(falta({ correo: '   ', telefono: undefined }), [FALTA_CONTACTO])
  assert.deepEqual(falta({ correo: 'ana@example.com', telefono: '' }), [])
  assert.deepEqual(falta({ correo: '', telefono: '9 1234 5678' }), [])
})

test('nueva reserva: lo que se escribe debe ser válido, aunque el otro dato sirva', () => {
  assert.equal(errorContacto({ correo: 'ana@example.com', telefono: '' }), '')
  assert.equal(errorContacto({ correo: '', telefono: '+56 9 1234 5678' }), '')
  assert.match(errorContacto({ correo: 'ana@', telefono: '9 1234 5678' }), /correo/)
  assert.match(errorContacto({ correo: 'ana@example.com', telefono: '123' }), /teléfono/)
})

test('reserva provisoria: no se exige, no se valida y no se envía', () => {
  const c = { correo: 'x', telefono: '', es_huesped_provisorio: true }
  assert.deepEqual(contactoRequerido(c), [])
  assert.equal(errorContacto(c), '')
  assert.deepEqual(contactoParaEnviar(c), {})
})

test('se envían solo los datos escritos, sin espacios', () => {
  assert.deepEqual(contactoParaEnviar({ correo: ' ana@example.com ', telefono: '' }), { correo: 'ana@example.com' })
  assert.deepEqual(contactoParaEnviar({ correo: '', telefono: ' 912345678 ' }), { telefono: '912345678' })
})

test('las dos modalidades de /hotel/reserva piden el contacto', () => {
  const t = readFileSync(new URL('../app/hotel/reserva/page.js', import.meta.url), 'utf8')
  for (const uso of [/\.\.\.contactoRequerido\(campos\)/g, /errorContacto\(campos\)/g, /\.\.\.contactoParaEnviar\(campos\)/g, /<CamposContacto /g]) {
    assert.equal(t.match(uso)?.length, 2, String(uso))
  }
})
