// Requisito 4.1 (#530): camas, baño y equipamiento en la ficha de la habitación.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  cuerpoEdicion, edicionDesdeFicha, equipamientoDesdeTexto, etiquetaBano, textoEquipamiento, validarFicha,
} from '../lib/ficha-habitacion.js'

test('el equipamiento se escribe separado por comas o líneas y se normaliza como en la API', () => {
  assert.deepEqual(equipamientoDesdeTexto(' TV cable, WiFi,\nwifi , ,Calefacción '), ['TV cable', 'WiFi', 'Calefacción'])
  assert.equal(equipamientoDesdeTexto('  , \n '), null)
  assert.equal(equipamientoDesdeTexto(undefined), null)
})

test('la ficha sin datos se muestra como «sin registrar» y vacía en el formulario', () => {
  assert.equal(etiquetaBano(null), 'sin registrar')
  assert.equal(etiquetaBano('privado'), 'Privado')
  assert.equal(textoEquipamiento(null), '')
  assert.deepEqual(
    edicionDesdeFicha({ tipo: 'doble', capacidad: 2, camas: null, bano: null, equipamiento: null }),
    { tipo: 'doble', capacidad: 2, camas: '', bano: '', equipamiento: '' },
  )
})

test('el cuerpo envía siempre los tres campos y lo vacío como null', () => {
  const ficha = { tipo: 'doble', capacidad: 2, camas: '1 de 2 plazas', bano: 'privado', equipamiento: ['TV cable', 'WiFi'] }
  assert.deepEqual(cuerpoEdicion(edicionDesdeFicha(ficha)), ficha)
  assert.deepEqual(
    cuerpoEdicion({ tipo: 'doble', capacidad: '3', camas: '   ', bano: '', equipamiento: '' }),
    { tipo: 'doble', capacidad: 3, camas: null, bano: null, equipamiento: null },
  )
})

test('valida los mismos límites que la API antes de enviar', () => {
  assert.equal(validarFicha({ camas: '1 de 2 plazas', equipamiento: 'TV cable, WiFi' }), null)
  assert.match(validarFicha({ camas: 'x'.repeat(121), equipamiento: '' }), /120 caracteres/)
  assert.match(validarFicha({ camas: '', equipamiento: Array.from({ length: 21 }, (_, i) => `item ${i}`).join(',') }), /20 elementos/)
  assert.equal(validarFicha({ camas: '', equipamiento: Array.from({ length: 20 }, (_, i) => `item ${i}`).join(',') + ',ITEM 0' }), null)
  assert.match(validarFicha({ camas: '', equipamiento: 'x'.repeat(41) }), /40 caracteres/)
})
