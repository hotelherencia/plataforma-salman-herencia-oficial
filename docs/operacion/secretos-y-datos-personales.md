# Secretos y datos personales: controles

**Requisito.** Ninguna clave, número de tarjeta ni dato personal innecesario
queda en el código, en los registros del sistema ni en lo que se envía a un
asistente de inteligencia artificial. Una revisión automática bloquea
cualquier entrega que contenga una clave.

Cada control se acepta con una prueba que lo ejerce
(`servicio/tests/test_privacidad.py`), no con esta prosa.

## 1. Revisión automática que bloquea

| Capa | Qué hace | Dónde |
|---|---|---|
| GitHub (barrera) | En cada pull request y cada push a `main` corren dos verificaciones: `claves` (gitleaks) y `datos-sensibles` (tarjetas y RUT de personas). | `.github/workflows/revision-secretos.yml` |
| Protección de `main` | Exige PR y que `claves` y `datos-sensibles` pasen antes de fusionar, también para administradores. Activa desde el 2026-12-03; comprobada con el PR #489, que quedó bloqueado por una clave falsa. Vercel y Railway despliegan desde `main`. | Settings → Branches. Detalle: [proteccion-main-y-push-protection.md](proteccion-main-y-push-protection.md) |
| Push protection | GitHub rechaza el `git push` que traiga claves de proveedores conocidos. Gratis por ser repositorio público. Activo desde el 2026-12-03, junto con el escaneo de secretos. | Settings → Code security |
| Hook local (aviso temprano) | Lo mismo antes de cada commit. Se salta con `--no-verify`; por eso la barrera es GitHub. | `.githooks/pre-commit`; activar una vez por clon con `git config core.hooksPath .githooks` y `brew install gitleaks` |

- **Reglas de claves:** las de gitleaks por defecto, más dos propias en
  `.gitleaks.toml`: URL con usuario y clave hacia un host que no es local
  (`DATABASE_URL` de Railway, SMTP, IMAP) y valores literales de variables con
  nombre en castellano (`SMTP_CLAVE=…`, `"clave": "…"`, `CORREO_CLAVE_CIFRADO=…`).
- **Excepciones vigentes** (solo valores públicos por diseño): la clave de
  *sitio* de reCAPTCHA en `front/app/reservar/page.js` y `landing/js/captcha.js`,
  y el vector de prueba del RFC 6238 en `servicio/tests/test_2fa.py`.
- **Datos sensibles:** `scripts/revisar_datos_sensibles.py` marca una tarjeta
  solo si tiene marca conocida y dígito Luhn válido, y un RUT solo si su
  dígito verificador es correcto y el cuerpo es de persona (menos de
  50.000.000). Los números de prueba públicos y los RUT ficticios
  (11.111.111-1, 12.345.678-5, 7.000.013-K) pasan. Una línea legítima se marca
  con `datos-sensibles: permitido` y el motivo. El informe nunca imprime el dato.

**Estado al 2026-12-03 (HECHO DOCUMENTADO):** gitleaks con esta configuración
revisó los 324 commits del historial: sin claves. La revisión de datos
sensibles quedó sin hallazgos tras tapar un RUT generado por la E2E en
`e2e/e2e-funciones-resultados.json`. Desde ahora `rutUnico` genera RUT en el
rango de empresas.

### Si la revisión encuentra una clave real

1. **Rotarla primero** en el proveedor (Google, Railway, buzón, etc.). El
   repositorio es público: si llegó a GitHub, ya está expuesta, aunque luego
   se borre.
2. Cargar el valor nuevo solo en las variables del despliegue (Railway/Vercel).
3. Quitarla del código y volver a subir. Reescribir el historial es opcional
   una vez rotada, y lo decide el propietario.

Nunca se agrega una excepción a `.gitleaks.toml` para destrabar una entrega
con una clave real.

## 2. Registros del sistema

- `servicio/observabilidad.py` no registra cuerpos, cookies, la cabecera
  Authorization ni la query string.
- **Nuevo:** el formateador JSON pasa el mensaje, los campos extra y la traza
  por `privacidad.sanear`. Un error de PostgreSQL (`Key (correo)=(…)`) o de
  un buzón ya no deja correos, teléfonos, RUT, tarjetas ni URL con clave en
  los registros de Railway.
- **Nuevo:** uvicorn arranca con `access_log=False`. Su registro de acceso
  escribía la URL completa, con el `code` y el `state` del inicio de sesión con
  Google. La línea `peticion` de observabilidad lo reemplaza, sin query.
- **Se conservan, por ser necesarios para la seguridad:** la IP, el nombre de
  usuario del actor (no su correo) y la ruta. Sirven para detectar ataques y
  escaladas de privilegio.

## 3. Lo que se envía a la IA

- **Producto (agente y asistente HerencIA):** `privacidad.redactar` quita
  RUT, tarjeta, correo y teléfono antes de guardar y de enviar (NFR-A03). El
  asistente público no envía la pregunta si trae datos personales.
- **Nuevo, última barrera:** `servicio/modelo_http.py` sanea todo mensaje que
  no sea la instrucción del sistema, aunque quien llama olvide hacerlo. A la
  instrucción del sistema solo se le quitan claves: lleva el correo y el
  teléfono del hotel, que sí deben llegar.
- **Excepción justificada (DECISIÓN DEL PROPIETARIO si se quiere cambiar):**
  `servicio/vision.py` envía la imagen o el PDF de la factura de proveedor
  al modelo para leerla. Una imagen no se puede redactar. El RUT y la razón
  social del emisor son el dato que la función necesita.
- **Asistentes de desarrollo:** `.claude/settings.json` impide a Claude Code
  leer `.env` y `.cursor/mcp.json`; `.cursorignore` hace lo mismo en Cursor.
  No se pegan en un chat registros ni volcados de la base sin redactar.

## 4. Código

- `.env` y `.env.*` no se versionan (`.gitignore`; se permite `.env.example`).
  Los secretos viven en las variables de Railway y Vercel.
- Pruebas y E2E usan datos ficticios: dominios `sintetico.cl` y `hotel.cl`,
  RUT generados en el rango de empresas y números de tarjeta de prueba
  públicos.
