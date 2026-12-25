import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const leer = (ruta) => readFileSync(new URL(ruta, import.meta.url), 'utf8')

test('la barra «Reservar» tiene todos los campos que lee widget.js', () => {
  const formulario = leer('../index.html').match(/<form[^>]*data-widget-reserva[\s\S]*?<\/form>/)[0]
  const campos = [...leer('../js/widget.js').matchAll(/campo\('(\w+)'\)\.value/g)].map((m) => m[1])
  assert.deepEqual(campos, ['inicio', 'fin', 'personas'])
  for (const campo of campos) assert.match(formulario, new RegExp(`name="${campo}"`), `falta ${campo}: el botón no haría nada`)
})
