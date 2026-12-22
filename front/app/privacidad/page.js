import Link from 'next/link'

export const metadata = {
  title: 'Política de tratamiento | Hotel Herencia',
  description: 'Cómo Hotel Herencia trata los datos que envías al consultar o solicitar alojamiento.',
  robots: { index: false, follow: false, nocache: true, noarchive: true },
}

export default function Privacidad() {
  return (
    <main className="pagina pagina-publica politica-texto">
      <header className="pagina-cabecera">
        <h1>Tratamos tus datos para responder lo que nos pides</h1>
      </header>
      <p>Versión 2026-11-10-aviso-02.</p>

      <h2>Quién responde</h2>
      <p>El responsable es Herencia SpA, RUT 76.707.504-9, con domicilio en 5 de Abril 441, oficina 3, Chillán, Región de Ñuble. En el sitio nos presentamos como Hotel Herencia, en Diego de Almagro 751, Chillán. Para ejercer tus derechos dirígete a ese domicilio o llama o escribe por WhatsApp al +56 9 5649 1501.</p>

      <h2>Para qué los usamos</h2>
      <p>Usamos tu nombre, tu correo y tu teléfono para responder la consulta. Las fechas y el número de personas los usamos para armar la solicitud de alojamiento. Si recepción confirma esa solicitud, usamos esos datos para gestionar la estadía y contactarte por el medio que indicaste. En la página de solicitud pedimos además tu RUT o pasaporte, para identificar al titular de la reserva. Además, solo si lo autorizas, usamos tu correo para enviarte novedades de promociones durante la estadía.</p>

      <h2>Por qué podemos tratarlos</h2>
      <p>Nos los entregas para que te respondamos y para preparar una posible estadía. Esa es una medida previa al contrato que tú pides. La estadía, solo si recepción la confirma, se gestiona para cumplir ese contrato. El envío no queda trabado por una casilla. Las promociones por correo se basan en tu consentimiento, que puedes retirar cuando quieras por los mismos medios.</p>

      <h2>Qué pasa si no los entregas</h2>
      <p>Sin nombre, correo y teléfono no podemos responder por este formulario. Puedes llamar o escribir por WhatsApp al hotel. Esos mensajes no pasan por este envío. El mensaje del formulario es voluntario.</p>

      <h2>A quién llegan</h2>
      <p>Llegan a la recepción del hotel. El sitio y el formulario los alojan un proveedor de hosting y el servicio que recibe el envío. Google reCAPTCHA puntúa el envío para limitar abusos: en la consulta la acción se llama consulta y en la solicitud se llama reserva. El país donde cada uno trata los datos no está determinado en este sistema.</p>

      <h2>Cuánto tiempo</h2>
      <p>Los guardamos mientras respondemos la consulta. Si recepción confirma la estadía, los guardamos durante esa estadía y hasta cerrar la cuenta de esa estadía. Después se suprimen o se anonimizan, salvo los datos que la ley tributaria obliga a conservar en los documentos de venta (boletas y facturas), que guardamos por el plazo legal. El correo para promociones lo usamos hasta que retires tu consentimiento o termine la estadía. Si la solicitud no sigue adelante, no los conservamos para otra finalidad.</p>

      <h2>Tus derechos</h2>
      <p>Puedes pedir acceso, rectificación, supresión, oposición, portabilidad y bloqueo, en los términos vigentes el día en que escribas, por el domicilio o el teléfono de arriba. Hasta el 30 de noviembre de 2026 la ley vigente habla de información, modificación, eliminación y bloqueo. Desde el 1 de diciembre de 2026 la ley reformada nombra los seis.</p>

      <h2>Qué no debes escribir</h2>
      <p>El formulario de consulta no pide RUT ni documento; la página de solicitud pide RUT o pasaporte solo en su campo propio. Ninguno de los dos pide datos de salud ni tarjeta. No los escribas en el mensaje. Si los escribes, quedan guardados en la consulta.</p>

      <h2>Qué decide una máquina</h2>
      <p>reCAPTCHA asigna un puntaje y puede impedir el envío. La reserva no se confirma sola. Recepción revisa la solicitud y te contacta. Puedes pedir que una persona revise ese resultado por el domicilio o el teléfono de arriba.</p>

      <p>Teléfono y WhatsApp del hotel son otra vía para hablar con recepción. Esta política cubre el formulario y la página de solicitud.</p>

      <h2 id="cookies">Cookies y preferencias de consentimiento (Ley 21.719)</h2>
      <p>Las cookies o almacenamientos esenciales permiten proteger los formularios contra abuso (reCAPTCHA) y conservar temporalmente tu referencia de consulta cuando eliges continuar a reservar. La analítica opcional permanece desactivada salvo que la autorices expresamente en el aviso de cookies.</p>
      <p><Link href="/reservar">Volver a la solicitud</Link></p>
    </main>
  )
}
