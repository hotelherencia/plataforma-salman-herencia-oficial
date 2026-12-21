// Requisito 4.1 (#530): camas, baño y equipamiento en la ficha de la habitación.
// Los límites repiten los de la API (servicio/rutas/modelos.py, HabitacionIn).

export const MAX_LARGO_CAMAS = 120
export const MAX_ITEMS_EQUIPAMIENTO = 20
export const MAX_LARGO_ITEM_EQUIPAMIENTO = 40

export const OPCIONES_BANO = [
  { valor: 'privado', etiqueta: 'Privado' },
  { valor: 'compartido', etiqueta: 'Compartido' },
]

export const SIN_REGISTRAR = 'sin registrar'

export function etiquetaBano(bano) {
  return OPCIONES_BANO.find((o) => o.valor === bano)?.etiqueta ?? SIN_REGISTRAR
}

/** Texto de una lista de equipamiento para mostrar o editar ('' si no hay). */
export function textoEquipamiento(lista) {
  return Array.isArray(lista) ? lista.join(', ') : ''
}

/** Lista desde lo escrito (separado por comas o saltos de línea): sin bordes,
 *  sin vacíos y sin repetidos, como la normaliza la API. Vacía → null (borra). */
export function equipamientoDesdeTexto(texto) {
  const vistos = new Set()
  const items = []
  for (const bruto of String(texto ?? '').split(/[,\n]/)) {
    const item = bruto.trim()
    const clave = item.toLocaleLowerCase('es-CL')
    if (!item || vistos.has(clave)) continue
    vistos.add(clave)
    items.push(item)
  }
  return items.length ? items : null
}

/** Valores iniciales del formulario de edición a partir de la ficha. */
export function edicionDesdeFicha(ficha) {
  return {
    tipo: ficha.tipo,
    capacidad: ficha.capacidad,
    camas: ficha.camas ?? '',
    bano: ficha.bano ?? '',
    equipamiento: textoEquipamiento(ficha.equipamiento),
  }
}

/** Error legible antes de enviar, o null. */
export function validarFicha({ camas, equipamiento }) {
  if (String(camas ?? '').trim().length > MAX_LARGO_CAMAS) {
    return `Camas admite hasta ${MAX_LARGO_CAMAS} caracteres.`
  }
  const items = equipamientoDesdeTexto(equipamiento) ?? []
  if (items.length > MAX_ITEMS_EQUIPAMIENTO) {
    return `El equipamiento admite hasta ${MAX_ITEMS_EQUIPAMIENTO} elementos.`
  }
  const largo = items.find((i) => i.length > MAX_LARGO_ITEM_EQUIPAMIENTO)
  if (largo) {
    return `Cada elemento del equipamiento admite hasta ${MAX_LARGO_ITEM_EQUIPAMIENTO} caracteres («${largo.slice(0, 20)}…»).`
  }
  return null
}

/** Cuerpo del PUT: envía siempre los tres campos; vacío = null (borra el dato). */
export function cuerpoEdicion(edicion) {
  return {
    tipo: edicion.tipo,
    capacidad: Number(edicion.capacidad),
    camas: String(edicion.camas ?? '').trim() || null,
    bano: edicion.bano || null,
    equipamiento: equipamientoDesdeTexto(edicion.equipamiento),
  }
}
