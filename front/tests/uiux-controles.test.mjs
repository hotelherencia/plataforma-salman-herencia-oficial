import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const leer = (ruta) => readFileSync(new URL(ruta, import.meta.url), 'utf8')

describe('Auditoría UI/UX de controles, alineación y cero botones repetidos (2026-11-23)', () => {
  it('usa BarraContextual y SelectorFila en todas las vistas con tablas o listados repetitivos', () => {
    const vistas = [
      '../app/hotel/_componentes/lista-reservas.js',
      '../app/hotel/leads/page.js',
      '../app/hotel/solicitudes/page.js',
      '../app/hotel/clientes/page.js',
      '../app/hotel/_componentes/cuentas-por-cobrar.js',
      '../app/hotel/productos/page.js',
      '../app/hotel/aseo/page.js',
      '../app/hotel/_componentes/movimientos-contables.js',
      '../app/hotel/_componentes/caja-contable.js',
    ]
    for (const v of vistas) {
      const src = leer(v)
      assert.ok(src.includes('BarraContextual'), `${v}: debe usar BarraContextual`)
      assert.ok(src.includes('SelectorFila'), `${v}: debe usar SelectorFila`)
    }
  })

  it('en el inventario de habitaciones la fila abre la ficha y solo queda «Completar limpieza» donde hace falta', () => {
    const tabla = leer('../app/hotel/_componentes/inventario-habitaciones.js')
    const ficha = leer('../app/hotel/habitaciones/[id]/page.js')
    const css = leer('../app/diseno.css')
    assert.ok(!tabla.includes('BarraContextual') && !tabla.includes('SelectorFila'), 'sin selección previa')
    assert.ok(tabla.includes('className="inventario-enlace"'))
    assert.ok(css.includes('.inventario-enlace::after'), 'el enlace cubre la fila')
    assert.match(tabla, /limpiezaPorCompletar\(h\) && \(/)
    assert.ok(!tabla.includes('Abrir mantenimiento') && !ficha.includes('Abrir mantenimiento'), 'la app ya no abre mantenimientos')
    assert.ok(ficha.includes('Vuelve a la venta (opcional)'), 'el retiro por fechas cumple esa función')
    assert.ok(!ficha.includes('Editar datos'), 'la ficha muestra los datos sin formulario de edición')
    for (const dato of ['Camas', 'Baño', 'Equipamiento']) assert.ok(!ficha.includes(`<dt>${dato}</dt>`), `${dato} no se muestra`)
  })

  it('el estado de habitaciones muestra la situación de hoy y no repite el alta de Configuración', () => {
    const tabla = leer('../app/hotel/_componentes/inventario-habitaciones.js')
    const pagina = leer('../app/hotel/habitaciones/page.js')
    for (const etiqueta of ['Libre', 'Llega hoy', 'Llegada atrasada', 'Ocupada', 'Sale hoy']) {
      assert.ok(tabla.includes(`['${etiqueta}', `), `falta «${etiqueta}»`)
    }
    assert.ok(!tabla.includes("'Disponible'"), '«Disponible» no distinguía una habitación reservada para hoy')
    assert.ok(!pagina.includes('Dar de alta') && !pagina.includes("metodo: 'PUT'"), 'el alta vive en Configuración')
    assert.ok(leer('../app/hotel/_componentes/mantenedor-tipos-precios.js').includes('Agregar habitaciones'))
  })

  it('mantiene etiquetas legibles en castellano en combo lists (sin valores crudos en_estadia)', () => {
    const reservas = leer('../app/hotel/reservas/page.js')
    const panel = leer('../app/hotel/panel/page.js')
    const agente = leer('../app/hotel/agente/page.js')
    assert.ok(reservas.includes('>En estadía</option>'))
    assert.ok(!reservas.includes('>en_estadia</option>'))
    assert.ok(panel.includes('nombreTipo(t)'))
    assert.ok(agente.includes('Sitio web'))
  })

  it('garantiza reglas geométricas de alineación y área táctil mínima 44px en diseno.css', () => {
    const css = leer('../app/diseno.css')
    assert.ok(css.includes('.filtros {\n  display: flex;\n  flex-wrap: wrap;\n  gap: var(--e-2) var(--e-3);\n  align-items: flex-end;'))
    assert.ok(css.includes('.barra-contextual'))
    assert.ok(css.includes('.selector-fila'))
    assert.ok(css.includes('height: 2.75rem;'))
    assert.ok(css.includes('min-height: 2.75rem;'))
  })

  it('soporta error en línea accesible (aria-invalid + aria-describedby) e inputMode numérico en Campo', () => {
    const api = leer('../lib/api.js')
    assert.ok(api.includes("inputMode={modo}"))
    assert.ok(api.includes('aria-describedby={descrito}'))
    assert.ok(api.includes('className="error-campo"'))
  })
})
