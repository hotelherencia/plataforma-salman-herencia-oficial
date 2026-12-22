'use client'

import Link from 'next/link'
import { useSesion } from '../lib/api'
import { LOGO, NOMBRE_COMERCIAL } from '../lib/marca'
import { etiquetaRol } from '../lib/roles'

/**
 * Inicio de PLATAFORMA (capa Herencia): después del login se ve la
 * plataforma — marca, empresa de la sesión y selector de módulos — y desde
 * aquí se entra al módulo Hotel. No es un redirect oculto a la oferta.
 * Solo se muestran los módulos que operan; hoy, Hotel.
 * Presentación de las tarjetas adaptada de «Dashboard Overview»
 * de @uniquesonu (21st.dev, id 8371): cabecera con rótulo e insignia de
 * estado, nombre protagonista y pie de acción.
 */

function IconoHotel() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 4v16" /><path d="M2 8h18a2 2 0 0 1 2 2v10" /><path d="M2 17h20" /><path d="M6 8v9" />
    </svg>
  )
}

const MODULOS = [
  {
    nombre: 'Hotel',
    icono: IconoHotel,
    descripcion: 'Panel operativo, ocupación, habitaciones, oferta, reservas, estadía, caja y limpieza.',
    href: '/hotel/panel',
  },
]

export default function Inicio() {
  const sesion = useSesion()

  if (sesion.fase === 'cargando')
    return (
      <main className="pagina">
        <p className="estado" role="status" aria-busy="true">Cargando…</p>
      </main>
    )
  if (sesion.fase === 'caida')
    return (
      <main className="pagina">
        <p role="alert" className="alerta">No se pudo conectar con el servidor. Nada se puede leer ni confirmar por el momento.</p>
      </main>
    )
  if (sesion.fase === 'fuera')
    return (
      <main className="pagina">
        <p>Sesión cerrada. <a href="/login">Inicia sesión</a>.</p>
      </main>
    )

  return (
    <main className="pagina">
      <section className="plataforma-hero">
        <img className="plataforma-hero-logo" src={LOGO.hojaSvg} alt="" width="68" height="60" />
        <p className="plataforma-hero-rotulo">Plataforma</p>
        <h1 className="plataforma-hero-titulo">{NOMBRE_COMERCIAL}</h1>
        <p className="plataforma-hero-texto">
          Reservas, Llegadas y Salidas, habitaciones, aseo y caja del hotel en un
          solo lugar, cada persona con lo que le toca hacer.
        </p>
        <p className="plataforma-hero-sesion">
          <span className="plataforma-chip suave">
            {sesion.usuario.usuario} · {etiquetaRol(sesion.usuario.rol)}
          </span>
        </p>
      </section>

      <p className="nav-rotulo oscuro">Módulos</p>
      <section className="modulos-rejilla">
        {MODULOS.map((m) => (
          <Link key={m.nombre} href={m.nombre === 'Hotel' && sesion.usuario?.rol === 'aseo' ? '/hotel/aseo' : m.href} className="modulo-tarjeta operable">
            <div className="modulo-cabecera">
              <span className="modulo-rotulo">Módulo</span>
              <span className="modulo-insignia operable">Operable</span>
            </div>
            <div className="modulo-nombre-fila">
              <m.icono />
              <span className="modulo-nombre">{m.nombre}</span>
            </div>
            <span className="modulo-descripcion">{m.descripcion}</span>
            <span className="modulo-accion">Entrar al módulo →</span>
          </Link>
        ))}
      </section>
    </main>
  )
}
