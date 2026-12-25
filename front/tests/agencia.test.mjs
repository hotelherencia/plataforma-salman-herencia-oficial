import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { alCambiarCanal, ETIQUETA_MONTO_AGENCIA, montoAgenciaParaEnviar, montoAgenciaRequerido, textoMontoAgencia } from '../lib/agencia.js'

const falta = (canal, monto) => montoAgenciaRequerido(canal, monto).filter(([v]) => !v).map(([, e]) => e)

test('el monto del sitio se exige solo en agencia externa', () => {
  assert.deepEqual(falta('recepcion', ''), [])
  for (const malo of ['', undefined, '0', '-5', '60.000', '12,5']) assert.deepEqual(falta('ota', malo), [ETIQUETA_MONTO_AGENCIA], String(malo))
  assert.deepEqual(falta('ota', '60000'), [])
})

test('viaja a la API solo en agencia externa', () => {
  assert.deepEqual(montoAgenciaParaEnviar('ota', '60000'), { monto_agencia_clp: 60000 })
  assert.deepEqual(montoAgenciaParaEnviar('recepcion', '60000'), {})
})

test('elegir agencia externa quita convenio y upgrade; los demás canales no', () => {
  const c = { canal: 'recepcion', convenio_id: 'CNV-1', upgrade_a_single: true }
  assert.deepEqual(alCambiarCanal(c, 'ota'), { canal: 'ota', convenio_id: '', upgrade_a_single: false })
  assert.deepEqual(alCambiarCanal(c, 'telefono'), { ...c, canal: 'telefono' })
})

test('la ficha compara con la tarifa del hotel', () => {
  assert.equal(textoMontoAgencia(60000, 55000), '$60.000 · $5.000 más que la tarifa del hotel ($55.000)')
  assert.equal(textoMontoAgencia(50000, 55000), '$50.000 · $5.000 menos que la tarifa del hotel ($55.000)')
  assert.equal(textoMontoAgencia(55000, 55000), '$55.000 · igual a la tarifa del hotel')
  assert.equal(textoMontoAgencia(null, null), '')
})

test('reserva individual y de grupo piden el monto', () => {
  const t = readFileSync(new URL('../app/hotel/reserva/page.js', import.meta.url), 'utf8')
  for (const uso of [/<CampoMontoAgencia /g, /montoAgenciaRequerido\(campos\.canal/g, /\.\.\.montoAgenciaParaEnviar\(campos\.canal/g]) {
    assert.equal(t.match(uso)?.length, 2, String(uso))
  }
})
