import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const leer = (p) => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8')
const PANTALLAS = ['habitaciones/page.js', 'habitaciones/[id]/page.js', 'estadia/page.js', 'reserva/page.js', 'usuarios/page.js']

test('«Limpiar mensajes» reemplaza a «Nueva operación», solo con mensajes y sin renovar la clave', () => {
  for (const p of PANTALLAS) {
    const src = leer(`app/hotel/${p}`)
    assert.doesNotMatch(src, /Nueva operación/, p)
    const uso = src.match(/<LimpiarMensajes visible=\{Boolean\(salida \|\| error\)\} alLimpiar=\{.*\} \/>/)
    assert.ok(uso, p)
    assert.match(uso[0], /setSalida\(null\); setError\(''\)/, p)
    assert.doesNotMatch(uso[0], /renovar/, p)
  }
  const boton = leer('app/hotel/_componentes/limpiar-mensajes.js')
  assert.match(boton, />Limpiar mensajes</)
  assert.match(boton, /if \(!visible\) return null/)
})
