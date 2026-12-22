import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { diaSiguiente, enlaceNuevaReserva, opcionesPersonas } from '../lib/ocupacion.js'

const leer = (p) => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8')

test('la noche siguiente cruza fin de mes, de año y 29 de febrero', () => {
  assert.equal(diaSiguiente('2026-12-17'), '2026-12-18')
  assert.equal(diaSiguiente('2026-12-31'), '2027-01-01')
  assert.equal(diaSiguiente('2028-02-28'), '2028-02-29')
})

test('el enlace lleva habitación, una noche y personas dentro de la capacidad', () => {
  const leerEnlace = (...a) => Object.fromEntries(new URL(enlaceNuevaReserva(...a), 'http://x').searchParams)
  assert.deepEqual(leerEnlace('HAB-01', '2026-12-31', 2), { habitacion_id: 'HAB-01', inicio: '2026-12-31', fin: '2027-01-01', personas: '2' })
  assert.equal(leerEnlace('HAB-07', '2026-12-20', 1).personas, '1')
  assert.equal(leerEnlace('HAB-17', '2026-12-20', 3).personas, '2')
})

test('solo las noches disponibles abren Nueva reserva, y solo para quien puede reservar', () => {
  const rejilla = leer('app/hotel/ocupacion/page.js')
  assert.match(rejilla, /puedeReservar && noche\.estado === 'disponible'/)
  assert.match(rejilla, /gestionaRecepcion\(sesion\.usuario\.rol\)/)
  assert.match(leer('app/hotel/reserva/page.js'), /personas: params\.get\('personas'\) \|\| c\.personas/)
})

test('Llegada: se puede ingresar desde 1 hasta la capacidad de la habitación', () => {
  assert.deepEqual(opcionesPersonas(4, 4), [1, 2, 3, 4])
  assert.deepEqual(opcionesPersonas(1, 1), [1])
  // Sin capacidad conocida se ofrece al menos lo reservado.
  assert.deepEqual(opcionesPersonas(undefined, 3), [1, 2, 3])
  assert.deepEqual(opcionesPersonas(undefined, null), [1])
})
