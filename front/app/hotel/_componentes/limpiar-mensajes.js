'use client'

/**
 * Quita de la pantalla el resultado o el error de la última operación; solo aparece si hay alguno.
 * No renueva la clave de idempotencia a propósito: tras un corte de red, la clave conservada es lo
 * que evita registrar dos veces la misma operación (spec-front-v1 «Idempotencia en el cliente»).
 */
export function LimpiarMensajes({ visible, alLimpiar }) {
  if (!visible) return null
  return (
    <button type="button" className="boton-secundario" onClick={alLimpiar}>Limpiar mensajes</button>
  )
}
