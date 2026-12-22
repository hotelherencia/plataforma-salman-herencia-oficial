/**
 * Recorrido completo del huésped en el navegador: solicitud web → reserva → Llegada → consumo y pago →
 * Salida → aseo, más «No llegó», pantallas en celular y API caída. Escribe solo datos sintéticos.
 *
 * Requiere una base recién creada (cuenta filas exactas), FRONT_URL, API_URL y E2E_DB_URL (psql).
 * Opcionales: MFA=1 si la API exige segundo factor; API_PID y API_SH (guion que vuelve a levantarla) para
 * el paso de API caída; CAPTURAS_DIR. Ver README.md.
 */
import { chromium } from 'playwright'
import { createHmac } from 'node:crypto'
import { spawn, execFileSync } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
const { FRONT_URL: FRONT, API_URL: API, E2E_DB_URL: DB } = process.env
const CAP = process.env.CAPTURAS_DIR || 'capturas-recorrido'
mkdirSync(CAP, { recursive: true })
const RUN = Date.now().toString(36); let n = 0
const K = () => `rec-${RUN}-${++n}-xxxxxxxx`
const ok = (c, m) => { if (!c) throw new Error(m) }
const ses = {}
async function api(metodo, ruta, cuerpo, quien) {
  const r = await fetch(API + ruta, { method: metodo, headers: { 'Content-Type': 'application/json', 'Idempotency-Key': K(), ...(quien ? { Cookie: ses[quien] } : {}) }, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) })
  const t = await r.text(); let d; try { d = JSON.parse(t) } catch { d = t }
  return { s: r.status, d, c: (r.headers.get('set-cookie') || '').split(';')[0] }
}
const sql = (q) => execFileSync('psql', [DB, '-Atqc', q], { encoding: 'utf8' }).trim()
const b32 = (s) => { let b = ''; for (const c of s.replace(/=+$/, '')) b += 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(c).toString(2).padStart(5, '0'); return Buffer.from(b.match(/.{8}/g).map((x) => parseInt(x, 2))) }
const totp = (s, mas = 0) => { const b = Buffer.alloc(8); b.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + mas)); const h = createHmac('sha1', b32(s)).update(b).digest(); const o = h[19] & 15; return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0') }
let malos = 0
async function paso(t, f) { try { console.log(`✓ ${t} · ${await f() || ''}`) } catch (e) { malos++; console.log(`✗ ${t} · ${e.message.slice(0, 500)}`) } }
const nav = await chromium.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome' })
const errores = []
async function pagina(vp = { width: 1366, height: 900 }) { const p = await (await nav.newContext({ viewport: vp })).newPage(); p.setDefaultTimeout(8000); p.on('pageerror', (e) => errores.push(`${p.url()}: ${e.message}`)); return p }
async function entrar(u, c, vp) { const p = await pagina(vp); await p.goto(`${FRONT}/login`); await p.getByRole('textbox', { name: 'Usuario' }).fill(u); await p.getByRole('textbox', { name: 'Clave' }).fill(c); await p.getByRole('button', { name: 'Entrar' }).click(); await p.waitForURL((x) => !x.pathname.startsWith('/login')).catch(() => {}); await p.waitForTimeout(800); return p }
const foto = (p, x) => p.screenshot({ path: `${CAP}/${String(++n).padStart(3, '0')}-${x}.png`, fullPage: true })
const main = (p) => p.evaluate(() => document.querySelector('main')?.innerText || document.body.innerText)
const HOY = new Date().toLocaleDateString('sv'); const D = (k) => { const d = new Date(`${HOY}T12:00:00`); d.setDate(d.getDate() + k); return d.toLocaleDateString('sv') }
const HAB = 'HAB-01'; let sol, rid, secreto, extra = 0

if (process.env.MFA !== '1') ses.adm = (await api('POST', '/sesion', { usuario: 'admin_e2e', clave: 'E2eClave123' })).c
else await paso('Administrador sin segundo factor no opera; lo activa y opera', async () => {
  ses.adm = (await api('POST', '/sesion', { usuario: 'admin_e2e', clave: 'E2eClave123' })).c
  ok((await api('GET', '/usuarios', undefined, 'adm')).s === 403, 'operó sin 2FA')
  const p = await entrar('admin_e2e', 'E2eClave123')
  // El aviso aparece cuando la sesión termina de cargar: esperarlo en vez de leer la página de inmediato.
  const t = await p.waitForFunction(() => /doble factor/i.test(document.body.innerText)).then(() => p.evaluate(() => document.body.innerText)).catch(() => p.evaluate(() => document.body.innerText))
  await foto(p, 'admin-sin-2fa'); ok(/doble factor/i.test(t), 'sin aviso: ' + t.slice(0, 200))
  const a = await api('POST', '/cuenta/2fa', undefined, 'adm'); secreto = a.d.secreto || a.d.secret; ok(secreto, JSON.stringify(a.d).replace(/[A-Z2-7]{16,}/g, '…'))
  const r = await api('POST', '/cuenta/2fa/activar', { codigo: totp(secreto) }, 'adm'); ok(r.s < 300, `activar ${r.s} ${JSON.stringify(r.d)}`)
  if (r.c) ses.adm = r.c
  let u = await api('GET', '/usuarios', undefined, 'adm')
  if (u.s === 401) { const l = await api('POST', '/sesion', { usuario: 'admin_e2e', clave: 'E2eClave123', totp: totp(secreto, 1) }); ses.adm = l.c; u = await api('GET', '/usuarios', undefined, 'adm') }
  ok(u.s === 200, `usuarios ${u.s}`); ok((await api('DELETE', '/cuenta/2fa', undefined, 'adm')).s === 401, 'quitó el 2FA sin clave'); return 'quitarlo exige la clave'
})
await paso('Semilla: habitación, precio y una cuenta por rol', async () => {
  let r = await api('PUT', `/hotel/habitaciones/${HAB}`, { tipo: 'doble', capacidad: 2, camas: '2 de 1 plaza', bano: 'privado', equipamiento: ['TV'] }, 'adm'); ok(r.s < 300, `hab ${r.s} ${JSON.stringify(r.d)}`)
  r = await api('POST', '/hotel/precios/excepciones', { habitacion_id: HAB, fecha_desde: D(-5), fecha_hasta: D(60), precio_clp: 55000 }, 'adm'); ok(r.s < 300, `precio ${r.s}`)
  for (const rol of ['recepcion', 'caja', 'aseo']) { r = await api('POST', '/usuarios', { nombre: `${rol}_r`, rol, clave: 'ClaveRol12345' }, 'adm'); ok(r.s === 201, `${rol} ${r.s} ${JSON.stringify(r.d)}`); ses[rol] = (await api('POST', '/sesion', { usuario: `${rol}_r`, clave: 'ClaveRol12345' })).c }
})
await paso('Visitante envía la solicitud desde la web', async () => {
  const p = await pagina({ width: 390, height: 844 }); await p.goto(`${FRONT}/reservar?inicio=${HOY}&fin=${D(1)}&personas=2`)
  await p.waitForSelector('.lista-opciones'); ok((await main(p)).includes('55.000'), 'sin precio'); await p.locator('.opcion input').first().check()
  await p.getByRole('textbox', { name: 'Nombre' }).fill('Visitante Recorrido'); await p.getByRole('textbox', { name: 'Correo' }).fill('visita@example.test'); await p.getByRole('textbox', { name: 'Teléfono' }).fill('+56 9 1234 5678')
  await p.getByRole('textbox', { name: 'RUT' }).fill('12.345.678-9'); await p.getByRole('button', { name: 'Enviar solicitud' }).click(); await p.waitForTimeout(600)
  ok(sql('select count(*) from solicitudes') === '0', 'aceptó un RUT inválido')
  await p.getByRole('textbox', { name: 'RUT' }).fill('12.345.678-5'); await p.getByRole('button', { name: 'Enviar solicitud' }).click()
  await p.waitForFunction(() => /SOL-/.test(document.body.innerText)); sol = (await main(p)).match(/SOL-[a-z0-9]+/i)[0]; await foto(p, 'solicitud'); return `${sol}; RUT inválido rechazado`
})
const rec = await entrar('recepcion_r', 'ClaveRol12345')
await paso('Recepción la convierte en reserva', async () => {
  await rec.goto(`${FRONT}/hotel/solicitudes`); const f = rec.locator(`tr:has-text("${sol}"), [data-solicitud="${sol}"]`).first(); await f.waitFor(); 
  let b = rec.getByRole('button', { name: 'Convertir en reserva' }); if (!(await b.count())) await f.click(); await b.first().click()
  await rec.waitForSelector('.operacion-confirmada'); rid = (await rec.locator('.operacion-confirmada').innerText()).match(/RSV-[A-Za-z0-9-]+/)?.[0] || sql(`select reserva_id from solicitudes where id='${sol}'`)
  const d = (await api('GET', `/hotel/reservas/${rid}`, undefined, 'recepcion')).d; ok(d.estado === 'confirmada' && d.total_aceptado_clp === 55000, JSON.stringify(d).slice(0, 300)); return `${rid}, $55.000`
})
await paso('El último cupo no se vende dos veces', async () => {
  const c = { habitacion_id: HAB, inicio: HOY, fin: D(1), huesped: { nombre: 'Otro' } }; const r = await api('POST', '/hotel/reservas', c, 'recepcion'); ok(r.s === 409, `${r.s}`)
  const o = await api('GET', `/publico/disponibilidad?inicio=${HOY}&fin=${D(1)}&personas=2`); ok(o.d.oferta?.length === 0, JSON.stringify(o.d).slice(0, 200))
})
await paso('Recepción registra la Llegada', async () => {
  await rec.goto(`${FRONT}/hotel/estadia`); await rec.locator(`[data-reserva="${rid}"]`).click(); await rec.waitForTimeout(1200); const an = await api('POST', `/hotel/reservas/${rid}/huespedes`, { nombre: 'Acompañante Prueba', documento_tipo: 'pasaporte', documento: 'AB1234567' }, 'recepcion'); ok(an.s === 201, `huésped ${an.s} ${JSON.stringify(an.d)}`); ok(!(await rec.getByRole('textbox', { name: 'Número de documento' }).count()), 'volvió a pedir el documento de la solicitud'); const costo = (await api('GET', `/hotel/reservas/${rid}`, undefined, 'recepcion')).d.llegada_anticipada; await rec.getByRole('button', { name: 'Registrar Llegada' }).click()
  if (costo) { const b = rec.getByRole('button', { name: 'Registrar y cobrar' }); await b.waitFor(); await foto(rec, 'llegada-anticipada'); await b.click(); extra = costo.monto_clp }
  await rec.waitForFunction(() => document.querySelector('.operacion-confirmada')?.textContent.includes('Llegada registrada')).catch(async (e) => { await foto(rec, 'llegada-falla'); throw new Error((await rec.locator('[role=alert]').allInnerTexts()).join('|') || e.message) }); await foto(rec, 'llegada')
  ok(sql(`select estado from reservas where id='${rid}'`) === 'en_estadia', 'estado'); ok(Number(sql(`select sum(monto_clp) from cargos where reserva_id='${rid}'`)) === 55000 + extra, 'cargos'); return extra ? `anticipada: +$${extra}` : 'a la hora, sin cobro extra'
})
await paso('Consumo, pago y Salida con saldo bloqueada hasta pagar', async () => {
  const r = await api('POST', '/hotel/productos', { nombre: 'Agua', categoria: 'minibar', precio_clp: 2000 }, 'adm'); ok(r.s < 300, `producto ${r.s} ${JSON.stringify(r.d)}`)
  const c = await api('POST', `/hotel/reservas/${rid}/cargos`, { producto_id: r.d.producto_id, cantidad: 1 }, 'recepcion'); ok(c.s < 300, `cargo ${c.s} ${JSON.stringify(c.d)}`)
  await rec.goto(`${FRONT}/hotel/salida`); await rec.getByRole('searchbox', { name: 'Buscar huésped' }).fill('visitante'); await rec.locator(`[data-reserva="${rid}"]`).click()
  const b = rec.getByRole('button', { name: 'Registrar Salida y liquidar cuenta' }); await rec.waitForTimeout(1200); ok(await b.isDisabled(), 'permitía salir con saldo')
  const caja = await entrar('caja_r', 'ClaveRol12345'); await caja.goto(`${FRONT}/hotel/pago`); await caja.locator(`[data-reserva="${rid}"]`).click(); await caja.waitForTimeout(1200)
  await caja.getByRole('spinbutton', { name: 'Monto pagado (CLP)' }).fill(String(57000 + extra)); await caja.getByRole('combobox', { name: 'Medio de pago' }).selectOption('transferencia'); await caja.getByRole('button', { name: 'Registrar pago' }).click(); await caja.waitForFunction(() => document.querySelector('.operacion-confirmada')?.textContent.includes('Cuenta saldada')); await foto(caja, 'pago')
  await rec.reload(); await rec.waitForTimeout(1500); if (await rec.locator(`[data-reserva="${rid}"]`).count()) await rec.locator(`[data-reserva="${rid}"]`).click(); else if (await rec.getByRole('searchbox').count()) { await rec.getByRole('searchbox', { name: 'Buscar huésped' }).fill('visitante'); await rec.locator(`[data-reserva="${rid}"]`).click() }
  await rec.waitForTimeout(1200); await b.click(); await rec.waitForFunction(() => document.querySelector('.operacion-confirmada')?.textContent.includes('Salida registrada')); await foto(rec, 'salida')
  ok(sql(`select estado from reservas where id='${rid}'`) === 'finalizada', 'estado'); return `$${57000 + extra} pagados`
})
await paso('Aseo limpia desde el celular y administración verifica', async () => {
  ok(sql(`select estado_preparacion from habitaciones where id='${HAB}'`) === 'sucia', 'no quedó sucia')
  ok((await api('GET', '/hotel/reservas', undefined, 'aseo')).s === 403, 'aseo ve reservas')
  const p = await entrar('aseo_r', 'ClaveRol12345', { width: 390, height: 844 }); await p.goto(`${FRONT}/hotel/aseo`); await p.locator(`[data-habitacion="${HAB}"]`).click(); await p.getByRole('button', { name: 'Empezar limpieza' }).click(); await p.waitForTimeout(700); await p.getByRole('button', { name: 'Marcar limpia' }).click(); await p.waitForTimeout(900); await foto(p, 'aseo')
  ok(sql(`select estado_preparacion from habitaciones where id='${HAB}'`) === 'limpia', 'sigue sucia')
  const t = sql(`select id from tareas_operativas where habitacion_id='${HAB}' and estado='completada' order by completada_en desc limit 1`); const v = await api('POST', `/hotel/limpiezas/${t}/verificacion`, { aprobada: true }, 'adm'); ok(v.s === 200, `verificar ${v.s} ${JSON.stringify(v.d)}`)
})
await paso('La cuenta, la caja y el cierre concilian', async () => {
  const q = sql(`select (select sum(monto_clp) from pagos),(select sum(monto_clp) from caja_movimientos),(select total_clp||'/'||pagado_clp||'/'||saldo_clp from liquidaciones where reserva_id='${rid}')`); const t = 57000 + extra; ok(q === `${t}|${t}|${t}/${t}/0`, q); return q
})
await paso('«No llegó»: penalidad, motivo obligatorio y habitación libre', async () => {
  const mk = async (i) => { const r = await api('POST', '/hotel/reservas', { habitacion_id: HAB, inicio: D(5 + i), fin: D(6 + i), huesped: { nombre: `Ausente ${i}` } }, 'recepcion'); ok(r.s === 201, `${r.s} ${JSON.stringify(r.d)}`); return r.d.reserva_id }
  const a = await mk(0); ok((await api('POST', `/hotel/reservas/${a}/no-llego`, {}, 'recepcion')).s === 409, 'aceptó antes de tiempo')
  sql(`update reservas set inicio='${D(-2)}', fin='${D(-1)}' where id='${a}'`)
  ok((await api('POST', `/hotel/reservas/${a}/no-llego`, { perdonar_penalidad: true }, 'recepcion')).s === 422, 'perdonó sin motivo')
  const r = await api('POST', `/hotel/reservas/${a}/no-llego`, {}, 'recepcion'); ok(r.s === 200 && r.d.estado === 'no_llego', `${r.s} ${JSON.stringify(r.d)}`); return `penalidad $${r.d.penalidad_clp} (${r.d.sin_cobro || 'cobrada'})`
})
await paso('Pantallas en celular sin desborde y sin errores', async () => {
  const p = await entrar('recepcion_r', 'ClaveRol12345', { width: 390, height: 844 }); const mal = []
  for (const r of ['/hotel/panel', '/hotel/reserva', '/hotel/reservas', `/hotel/reservas/${rid}`, '/hotel/estadia', '/hotel/salida', '/hotel/pago', '/hotel/habitaciones', '/hotel/ocupacion', '/hotel/solicitudes', '/cuenta']) { await p.goto(FRONT + r); await p.waitForTimeout(700); const x = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth); if (x > 1) { mal.push(`${r} +${x}px`); await foto(p, 'desborde' + r.replaceAll('/', '_')) } }
  ok(!mal.length, mal.join(', '))
})
if (process.env.API_PID && process.env.API_SH) await paso('API caída: la web no confirma; al volver, los datos siguen', async () => {
  const p = await pagina(); await p.goto(`${FRONT}/reservar?inicio=${D(20)}&fin=${D(21)}&personas=2`); await p.waitForSelector('.lista-opciones'); await p.locator('.opcion input').first().check()
  for (const [k, v] of [['Nombre', 'Sin Servicio'], ['Correo', 'sin@example.test'], ['Teléfono', '+56 9 1234 5678'], ['RUT', '12.345.678-5']]) await p.getByRole('textbox', { name: k }).fill(v)
  const antes = sql('select (select count(*) from reservas),(select count(*) from pagos),(select count(*) from auditoria),(select count(*) from solicitudes)')
  process.kill(+process.env.API_PID, 'SIGTERM'); await new Promise((r) => setTimeout(r, 2500)); let viva = true; try { await fetch(API + '/sesion') } catch { viva = false }; ok(!viva, 'la API no se apagó')
  await p.getByRole('button', { name: 'Enviar solicitud' }).click(); await p.waitForTimeout(4000); const t = await main(p); await foto(p, 'api-caida'); ok(!/SOL-/.test(t), 'confirmó sin servidor'); ok(await p.locator('[role=alert]').count(), 'sin aviso de error')
  const h = spawn('bash', [process.env.API_SH], { stdio: 'ignore', detached: true }); h.unref(); if (process.env.API2_PID_FILE) writeFileSync(process.env.API2_PID_FILE, String(h.pid))
  for (let i = 0; i < 40; i++) { try { await fetch(API + '/sesion'); break } catch { await new Promise((r) => setTimeout(r, 500)) } }
  const d = sql('select (select count(*) from reservas),(select count(*) from pagos),(select count(*) from auditoria),(select count(*) from solicitudes)'); ok(d === antes, `${antes} → ${d}`)
  ok((await api('GET', `/hotel/reservas/${rid}`, undefined, 'recepcion')).d.estado === 'finalizada', 'la sesión o la reserva no sobrevivió')
  await p.getByRole('button', { name: 'Enviar solicitud' }).click(); await p.waitForFunction(() => /SOL-/.test(document.body.innerText)); ok(sql("select count(*) from solicitudes where huesped_nombre='Sin Servicio'") === '1', 'duplicó'); return 'reintento crea una sola solicitud'
})
await paso('Sin errores de JavaScript en las pantallas', async () => ok(!errores.length, [...new Set(errores)].join(' | ')))
await nav.close(); process.exit(malos ? 1 : 0)
