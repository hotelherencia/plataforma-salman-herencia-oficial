'use client'

import { useCallback, useEffect, useState } from 'react'
import { api, alRechazar, mensajeDeError, MarcoHotel, SalidaJson, useClaveOperacion, useSesion } from '../../../lib/api'
import { LimpiarMensajes } from '../_componentes/limpiar-mensajes'
import { InventarioHabitaciones, InventarioVacio } from '../_componentes/inventario-habitaciones'
import { esAdminHotel, gestionaRecepcion } from '../../../lib/roles'

/**
 * Estado de las habitaciones hoy (spec-hotel-operacion-v1 §2). Retirar o
 * reincorporar se hace en la ficha de cada habitación (/hotel/habitaciones/[id]).
 * Los precios (entrega 1A.2) y el alta de habitaciones (2026-12-25) están solo en
 * «Tipos, habitaciones y precios» (/hotel/tipos).
 */
export default function Habitaciones() {
  const sesion = useSesion()
  const [habitaciones, setHabitaciones] = useState(null)
  const [salida, setSalida] = useState(null)
  const [error, setError] = useState('')
  const [claveLimpieza, renovarClaveLimpieza] = useClaveOperacion()

  const rol = sesion.fase === 'ok' ? sesion.usuario.rol : null
  const esAdmin = esAdminHotel(rol)

  const cargarInventario = useCallback(async () => {
    try {
      const r = await api('/hotel/habitaciones')
      if (r.estado === 200) setHabitaciones(r.datos.habitaciones)
      else setHabitaciones([])
    } catch {
      setHabitaciones([])
    }
  }, [])

  useEffect(() => {
    if (sesion.fase === 'ok') cargarInventario()
  }, [sesion.fase, cargarInventario])

  async function accionInventario(ruta, cuerpo, clave, renovar) {
    setError('')
    setSalida(null)
    try {
      const r = await api(ruta, { metodo: 'POST', cuerpo, claveIdempotencia: clave })
      if (r.estado >= 400) {
        setError(mensajeDeError(r.datos, r.estado))
        alRechazar(r.estado, renovar)
      } else {
        setSalida(r.datos)
        renovar()
        cargarInventario()
      }
    } catch {
      setError('No se pudo conectar con el servidor. Intenta nuevamente en unos minutos.')
    }
  }

  const limpiar = (habitacionId) =>
    accionInventario(`/hotel/habitaciones/${habitacionId}/limpieza`, {}, claveLimpieza, renovarClaveLimpieza)
  return (
    <MarcoHotel titulo="Estado de habitaciones">
      <section className="tarjeta">
        <h2>Inventario de habitaciones</h2>
        <p className="nota-clave">
          Haz clic en una habitación para abrir su <strong>ficha</strong>: precio, reservas e historial
          {esAdmin ? '; también permite retirarla de operación' : ''}. {esAdmin ? 'Los precios se cambian y las habitaciones se agregan' : 'Los precios se cambian'} en{' '}
          <a href="/hotel/tipos">Tipos, habitaciones y precios</a>.
        </p>
        {habitaciones === null ? (
          <p className="estado" role="status" aria-busy="true">Cargando inventario…</p>
        ) : habitaciones.length === 0 ? (
          <InventarioVacio />
        ) : (
          <InventarioHabitaciones
            habitaciones={habitaciones}
            rol={rol}
            alLimpiar={limpiar}
          />
        )}
        {gestionaRecepcion(rol) && (
          <p className="nota-clave nota-tecnica">
            Si una operación falla por la conexión, vuelve a intentarla: no se registra dos veces.
            <span className="nota-idempotencia" aria-hidden="true">
              <code>{claveLimpieza}</code>
            </span>
          </p>
        )}
      </section>

      {error && <p role="alert" className="alerta">{error}</p>}
      <SalidaJson datos={salida} />
      <LimpiarMensajes visible={Boolean(salida || error)} alLimpiar={() => { setSalida(null); setError('') }} />
    </MarcoHotel>
  )
}
