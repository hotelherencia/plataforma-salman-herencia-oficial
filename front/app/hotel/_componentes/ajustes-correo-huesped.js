'use client'

import { useEffect, useState } from 'react'
import { api, mensajeDeError } from '../../../lib/api'
import { CORREOS_HUESPED, avisoSinBuzon } from '../../../lib/correo-huesped'

const SIN_CONEXION = 'No se pudo conectar con el servidor. Intenta nuevamente en unos minutos.'

/**
 * Correos que la plataforma envía sola al huésped (2026-12-25): confirmación y
 * recordatorio. Nacen apagados; los enciende la administración del hotel.
 */
export default function AjustesCorreoHuesped() {
  const [valor, setValor] = useState(null)
  const [canal, setCanal] = useState(null)
  const [cambios, setCambios] = useState(false)
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState('')
  const [aviso, setAviso] = useState('')

  useEffect(() => {
    api('/hotel/ajustes')
      .then((r) => (r.estado === 200 ? setValor(r.datos.ajustes.correo_huesped) : setError(mensajeDeError(r.datos, r.estado))))
      .catch(() => setError(SIN_CONEXION))
    api('/hotel/avisos/configuracion')
      .then((r) => { if (r.estado === 200) setCanal(r.datos.canal) })
      .catch(() => {})
  }, [])

  async function guardar(e) {
    e.preventDefault()
    setError('')
    setAviso('')
    setOcupado(true)
    try {
      const r = await api('/hotel/ajustes/correo_huesped', {
        metodo: 'PUT',
        cuerpo: { confirmacion: valor.confirmacion, recordatorio: valor.recordatorio },
        claveIdempotencia: `cah-${crypto.randomUUID().slice(0, 12)}`,
      })
      if (r.estado >= 400) setError(mensajeDeError(r.datos, r.estado))
      else {
        setValor(r.datos.valor)
        setCambios(false)
        setAviso('Correos al huésped guardados.')
      }
    } catch {
      setError(SIN_CONEXION)
    } finally {
      setOcupado(false)
    }
  }

  const sinBuzon = canal && avisoSinBuzon(canal, valor)

  return (
    <section className="tarjeta" data-correo-huesped>
      <h2>Correos automáticos al huésped</h2>
      <p className="nota-clave">
        La plataforma los envía sola a las reservas que tienen correo. Cada envío queda en la ficha de la reserva, y si
        uno no sale después de varios intentos aparece en «Lo que necesita atención» del panel.
      </p>
      {!valor && !error && <p className="estado" role="status" aria-busy="true">Cargando…</p>}
      {sinBuzon && <p role="alert" className="alerta">{sinBuzon}</p>}
      {valor && (
        <form className="formulario" onSubmit={guardar}>
          {CORREOS_HUESPED.map(({ id, nombre, descripcion }) => (
            <div key={id} style={{ gridColumn: '1 / -1' }}>
              <label className="campo-check">
                <input type="checkbox" checked={Boolean(valor[id])}
                  onChange={(e) => { setValor({ ...valor, [id]: e.target.checked }); setCambios(true); setAviso('') }} />
                <strong>{nombre}</strong>
              </label>
              <p className="nota-chica">{descripcion}</p>
            </div>
          ))}
          <button type="submit" className="boton-primario" disabled={ocupado || !cambios}>Guardar correos al huésped</button>
        </form>
      )}
      {error && <p role="alert" className="alerta">{error}</p>}
      {aviso && <p role="status" className="aviso-ok">{aviso}</p>}
    </section>
  )
}
