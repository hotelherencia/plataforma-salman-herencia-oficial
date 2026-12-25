import { it } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const leer = (ruta) => readFileSync(new URL(ruta, import.meta.url), 'utf8')

it('la lista «Habitación» del reporte usa habitacion_id, el campo que envía GET /hotel/habitaciones', () => {
  const src = leer('../app/hotel/_componentes/incidencias.js')
  assert.ok(src.includes('<option key={h.habitacion_id} value={h.habitacion_id}>{h.habitacion_id}</option>'))
  assert.ok(!/\bh\.id\b/.test(src), 'con h.id las opciones salen en blanco y no se puede registrar desde Aseo')
})
