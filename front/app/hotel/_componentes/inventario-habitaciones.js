'use client'

import Link from 'next/link'
import { clp } from '../../../lib/api'
import { gestionaRecepcion } from '../../../lib/roles'
import { plural } from '../../../lib/formato'
import { retiroPorFechas, textoRetiro } from '../../../lib/retiro'
import { nombreTipo } from '../../reservar/continuidad'

/**
 * Capa del módulo Hotel — inventario operativo de habitaciones (pura, sin
 * fetch). Toda la fila abre la ficha, donde viven las demás acciones
 * (retiro y reincorporación). La única acción en la lista es «Completar
 * limpieza», y solo en las habitaciones que la tienen pendiente (2026-12-20).
 */

// Retiros: mandan sobre la situación del día.
const ETIQUETA_RETIRO = {
  bloqueada: 'Bloqueada',
  fuera_de_servicio: 'Fuera de servicio',
}

// Situación de hoy según las reservas (`situacion` de GET /hotel/habitaciones): [etiqueta, clase, explicación].
const SITUACION = {
  libre: ['Libre', 'estado-libre', 'Sin huésped ni reserva para esta noche'],
  llega_hoy: ['Llega hoy', 'estado-confirmada', 'Reservada: el huésped llega hoy'],
  llegada_atrasada: ['Llegada atrasada', 'estado-cancelada', 'Reservada: el huésped debió llegar antes de hoy y no se ha registrado su llegada'],
  ocupada: ['Ocupada', 'estado-en_estadia', 'Huésped alojado'],
  sale_hoy: ['Sale hoy', 'estado-finalizada', 'Huésped alojado: su salida es hoy'],
}

/** Lo que muestra la columna Estado: primero los retiros y, si no hay, la situación de hoy. */
function estadoDeHoy(h) {
  const porFechas = h.estado_operativo === 'fuera_de_servicio' ? null : retiroPorFechas(h)
  const retiro = porFechas ? `Retiro ${textoRetiro(porFechas)}` : undefined
  if (porFechas && !porFechas.programado) return ['Retirada', 'estado-cancelada', retiro]
  if (ETIQUETA_RETIRO[h.estado_operativo]) return [ETIQUETA_RETIRO[h.estado_operativo], `estado-${h.estado_operativo}`, retiro]
  // Con una API anterior no llega `situacion`: solo se afirma lo que se sabe (ocupada), nunca «Libre».
  const [etiqueta, clase, explicacion] = SITUACION[h.situacion || h.estado_operativo] || ['—', '', 'Situación de hoy no disponible']
  return [etiqueta, clase, retiro ? `${explicacion}. ${retiro}` : explicacion]
}

const ETIQUETA_PREPARACION = {
  limpia: 'Limpia',
  sucia: 'Sucia',
  en_limpieza: 'En limpieza',
  inspeccionada: 'Inspeccionada',
}

const limpiezaPorCompletar = (h) => Boolean(h.limpieza_pendiente) || h.estado_preparacion === 'sucia'

export function InventarioHabitaciones({ habitaciones, rol, alLimpiar }) {
  const puedeLimpiar = gestionaRecepcion(rol)
  // La columna de acción solo ocupa lugar cuando alguna habitación la necesita.
  const conAccion = puedeLimpiar && habitaciones.some(limpiezaPorCompletar)

  return (
    <>
      <p className="reservas-total">{plural(habitaciones.length, 'habitación', 'habitaciones')}</p>

      <div className="tabla-contenedor" tabIndex={0} role="region" aria-label="Inventario de habitaciones (desliza para ver todas las columnas)">
        <ul className="reservas-lista" role="table" data-con-accion={conAccion ? 'true' : 'false'}>
          <li className="inventario-encabezado" role="row">
            <span role="columnheader">Habitación</span>
            <span role="columnheader">Tipo</span>
            <span role="columnheader">Cap.</span>
            <span role="columnheader">Estado</span>
            <span role="columnheader">Preparación</span>
            <span role="columnheader">Precio hoy</span>
            {conAccion && <span role="columnheader"><span className="sr-only">Limpieza</span></span>}
          </li>
          {habitaciones.map((h) => (
            <FilaHabitacion key={h.habitacion_id} habitacion={h} conAccion={conAccion} alLimpiar={alLimpiar} />
          ))}
        </ul>
      </div>
    </>
  )
}

export function FilaHabitacion({ habitacion: h, conAccion = false, alLimpiar }) {
  const [estado, claseEstado, detalleEstado] = estadoDeHoy(h)
  return (
    <li className="inventario-fila" role="row">
      <span role="cell" className="reserva-id">
        {/* El enlace cubre toda la fila (.inventario-enlace::after): sirve con teclado y permite abrir en otra pestaña. */}
        <Link
          href={`/hotel/habitaciones/${encodeURIComponent(h.habitacion_id)}`}
          className="inventario-enlace"
          title="Abrir ficha: datos, precio, reservas e historial"
        >
          {h.habitacion_id}
        </Link>
      </span>
      <span role="cell" className="reserva-celda inventario-tipo">{nombreTipo(h.tipo)}</span>
      <span role="cell" className="reserva-celda inventario-capacidad">{h.capacidad}</span>
      <span role="cell" className={`reserva-estado ${claseEstado}`} title={detalleEstado}>{estado}</span>
      <span role="cell" className={`reserva-estado preparacion-${h.estado_preparacion}`}>
        {ETIQUETA_PREPARACION[h.estado_preparacion] || h.estado_preparacion}
      </span>
      <span role="cell" className="reserva-tarifa">
        {h.tarifa_vigente_hoy_clp ? `${clp(h.tarifa_vigente_hoy_clp)}/noche` : 'Sin precio hoy'}
      </span>
      {conAccion && (
        <span role="cell" className="inventario-accion">
          {limpiezaPorCompletar(h) && (
            <button
              type="button"
              className="boton-secundario"
              aria-label={`Completar limpieza de ${h.habitacion_id}`}
              onClick={() => alLimpiar(h.habitacion_id)}
            >
              Completar limpieza
            </button>
          )}
        </span>
      )}
    </li>
  )
}

export function InventarioVacio() {
  return (
    <div className="oferta-vacia">
      <p className="oferta-vacia-titulo">Todavía no hay habitaciones</p>
      <p className="oferta-vacia-texto">
        Se agregan en <Link href="/hotel/configuracion?seccion=tipos">Tipos, habitaciones y precios</Link>.
      </p>
    </div>
  )
}
