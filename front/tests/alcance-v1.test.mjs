import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { FUNCIONES_APLAZABLES, aplazada } from '../lib/alcance.js'

const leer = (ruta) => readFileSync(new URL(`../app/${ruta}`, import.meta.url), 'utf8')
const conLista = (lista) => ({ fase: 'ok', usuario: { rol: 'administrador', funciones_aplazadas: lista } })

test('alcance V1: las cuatro funciones aplazadas, espejo de servicio/alcance.py', () => {
  assert.deepEqual(Object.keys(FUNCIONES_APLAZABLES).sort(), ['asistente_ia', 'compras', 'contabilidad_avanzada', 'mantencion'])
  const py = readFileSync(new URL('../../servicio/alcance.py', import.meta.url), 'utf8')
  for (const f of Object.keys(FUNCIONES_APLAZABLES)) assert.match(py, new RegExp(`"${f}": \\(`), f)
})

test('alcance V1: la sesión decide; mientras carga se oculta; una API sin lista no aplaza nada', () => {
  assert.equal(aplazada(conLista(['compras']), 'compras'), true)
  assert.equal(aplazada(conLista(['compras']), 'mantencion'), false)
  assert.equal(aplazada(conLista([]), 'asistente_ia'), false)
  assert.equal(aplazada({ fase: 'cargando', usuario: null }, 'compras'), true)
  assert.equal(aplazada({ fase: 'ok', usuario: { rol: 'recepcion' } }, 'compras'), false)
})

test('alcance V1: cada pantalla consulta su función antes de mostrarla o pedirla', () => {
  const casos = [
    ['barra.jsx', 'asistente_ia'],
    ['_componentes/asistente-ayuda.js', 'asistente_ia'],
    ['hotel/agente/page.js', 'asistente_ia'],
    ['hotel/panel/page.js', 'mantencion'],
    ['hotel/aseo/page.js', 'mantencion'],
    ['hotel/_componentes/contable-mensual.js', 'contabilidad_avanzada'],
    ['hotel/_componentes/conciliacion-bancaria-tributaria.js', 'contabilidad_avanzada'],
    ['hotel/productos/page.js', 'compras'],
  ]
  for (const [ruta, funcion] of casos) assert.match(leer(ruta), new RegExp(`aplazada\\(.*'${funcion}'\\)`), ruta)
})

test('alcance V1: el contador de solicitudes no depende del agente aplazado', () => {
  assert.doesNotMatch(leer('barra.jsx'), /useContadorSolicitudes\([^)]*puedeVerAgente/)
})

test('alcance V1: Configuración ya no ofrece cama adicional', () => {
  const conf = leer('hotel/configuracion/page.js')
  assert.doesNotMatch(conf, /¿Cama adicional\?/)
  assert.doesNotMatch(conf, /cama_adicional_permitida/)
  assert.match(conf, /no se ofrece en la V1/)
})
