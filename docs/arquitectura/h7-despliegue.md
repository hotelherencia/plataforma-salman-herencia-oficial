# Runbook H7 — despliegue Railway + Vercel

**Estado:** REQUISITO PROPUESTO, 2026-10-29 (actualizado 2026-10-30). Preparación
local hecha (`GOOGLE_REDIRECT_URI` configurable, `runtime.txt`, `railway.toml`,
reserva de `$PORT` con `SERVICIO_PUERTO` como prioridad).
**Bloqueante:** cuentas Railway y Vercel del propietario (H7/T1); sin ellas
no hay despliegue. Este documento no toca DNS ni `hotelherencia.cl`.

## H7/T1 — Cuentas (propietario)

1. Crear cuenta en railway.app y en vercel.com (pueden ser login con GitHub
   de `hotelherencia`).
2. Verificar que el repositorio `hotelherencia/plataforma-salman-herencia-oficial`
   queda accesible para el deploy desde cada plataforma.

## H7/T2 — Rama publicada (hecha 2026-10-29)

`main` ya está pusheada en GitHub (commit `54a0fc4` en adelante).

## H7/T3 — Backend en Railway

**Creado por API el 2026-11-02 (orden del propietario: «para crear el
backend y la bd usar RAILWAY_TOKEN»).** El token de `.env` funciona para la
GraphQL pública (backboard.railway.app/graphql/v2) pero el CLI (`whoami`,
`link`, `up`) lo rechaza (`me` no autorizado), así que todo el flujo fue por
API. Estado: proyecto `plataforma-salman-herencia`
(`1283dc6a-ba9a-4abe-a3c0-af7e0547bd2d`), entorno `production`
(`6eb18182-6077-4b6c-90c9-893b2bdbb39f`), dominio público del servicio
`https://servicio-production-a2d7.up.railway.app`.

- Servicio `postgres` (`639f7fc7-f9b2-4781-ac8a-82d2435f1de6`): imagen
  `ghcr.io/railwayapp-templates/postgres-ssl:16` (la imagen propia de
  Railway, migrada el 2026-11-02 desde `postgres:16-alpine` para habilitar
  PITR según su indicación; ojo: la referencia corta `postgres-ssl:16` NO la
  resuelve el builder — hay que usar la ruta GHCR completa). Volumen nuevo
  tras el cambio (el volumen inicial se eliminó: estaba vacío y el cambio
  alpine→Debian choca permisos uid 70/999; hoy sin datos que migrar).
  Deploy SUCCESS. Usuario `postgres` (el tooling de Railway — healthchecks,
  pgBackRest — exige el rol `postgres`; con `plataforma` como superusuario
  fallaban), base `plataforma`, clave generada en el despliegue (vive solo en
  Railway). Ajustes aplicados el 2026-11-02 tras los logs del propietario:
  `PGDATA=/var/lib/postgresql/data/pgdata` (el volumen montado directo trae
  `lost+found` y `initdb` se niega; patrón canónico de la template de
  Railway), y `RAILWAY_VOLUME_NAME`/`RAILWAY_VOLUME_MOUNT_PATH` fijadas a
  mano porque la inyección automática no llegaba al contenedor («volume not
  mounted to the correct path»). Volumen actual `75840ee6-…` (nombre
  `postgres-volume-wDFr`). Queda un `FATAL: role "root" does not exist`
  cosmético de una sonda interna; la base acepta conexiones. El `DATABASE_URL`
  del servicio `servicio` referencia `postgres@${{postgres.RAILWAY_PRIVATE_DOMAIN}}:5432/plataforma`. **`btree_gist` (usado por la
  migración 0003) es extensión contrib estándar y está presente.** PITR aún
  no está activado: todavía falta el click del propietario en la pestaña
  Backups del servicio («Enable PITR»; crea el bucket, fija `WAL_ARCHIVE_*`
  y redeploya; el CLI `railway postgres pitr enable` no es usable con el
  token actual). Costo PITR: storage del bucket + egress (comprimido).
- Servicio `servicio` (`44ea5031-b208-4703-a6a4-7728cbab7882`): **conectado al
  repo GitHub el 2026-11-02** (`serviceConnect` repo
  `hotelherencia/plataforma-salman-herencia-oficial`, rama `main`; la app
  GitHub de Railway quedó instalada en la org pese al aviso de «Sign ups are
  currently disabled», una página transitoria del flujo). Auto-deploy en cada
  push. **Backend EN VIVO el 2026-11-02** (deploy `251205a6`): migraciones
  corridas, admin sembrado desde env, `/salud` → 200
  (`{"estado":"ok","nucleo":"cargado","hotel":"cargado"}`) y `POST /sesion`
  con el admin → 200 con cookie `sid` contra el PostgreSQL Railway — circuito
  completo API↔BD por red privada. Incidentes de la puesta en marcha: primer
  deploy con `DATABASE_URL` de usuario viejo tras recrear el clúster
  (corregido); freno de arranque por `ADMIN_*` ausentes (resuelto al fijarlos);
  un deploy quedó en NEEDS_APPROVAL por la política post-incidente
  (`deploymentApprove` por API). Variables fijadas (las no-secretas):
  `DATABASE_URL` por referencia
  interna `postgresql://postgres:${{postgres.POSTGRES_PASSWORD}}@${{postgres.RAILWAY_PRIVATE_DOMAIN}}:5432/plataforma`
  `COOKIE_SEGURA=1`, `SESSION_HORAS=12`, `SERVICIO_HOST=0.0.0.0`,
  `FRONT_URL`/`ORIGEN_FRONT` = front canónico de Vercel,
  `GOOGLE_REDIRECT_URI=https://servicio-production-a2d7.up.railway.app/auth/google/callback`.
  Pendientes del propietario (secretos, no se copian desde `.env`):
  `ADMIN_USUARIO`, `ADMIN_CLAVE`, `ADMIN_EMAIL`, `GOOGLE_CLIENT_ID`,
  `GOOGLE_CLIENT_SECRET` (ayuda: `scripts/mapear_variables_despliegue.py`).
- **Bloqueante restante:** conectar el repo GitHub. `serviceConnect` respondió
  «User does not have access to the repo» porque la app GitHub de Railway no
  está instalada en la org `hotelherencia`. El propietario la instala desde
  el dashboard del proyecto (New → GitHub Repo → autorizar) y con
  `serviceConnect(input: {repo: "hotelherencia/plataforma-salman-herencia-oficial", branch: "main"})`
  queda auto-deploy en cada push (el `railway.toml` de la raíz gobierna
  build/start; Nixpacks instala desde `requirements.txt`, que incluye
  `servicio/requirements.txt`). Alternativa sin app: imagen Docker en GHCR
  (decisión del propietario por la exposición del paquete).
- **Incidente Railway del 2026-10-21 (contexto del token):** Railway tuvo un
  incidente de plataforma el 2026-10-21 (deploys pausados, workspaces en
  «Limited Access»; aviso posterior: «fix is out, monitoring» — el mismo que
  el propietario vio en Vercel). La respuesta al incidente **revocó tokens y
  sesiones** ([nota de recuperación de Railway](https://station.railway.com/questions/workspace-stuck-on-limited-access-dep-ce16a96e)).
  Eso explica el comportamiento del `RAILWAY_TOKEN` actual: la GraphQL
  pública funciona (todo el alta del 2026-11-02 se hizo así), pero `me` y el
  CLI lo rechazan («Invalid RAILWAY_TOKEN»). No es bloqueante: se opera por
  API; si algún día se necesita el CLI, crear un token nuevo en el dashboard
  (los creados tras el incidente deberían tener acceso completo). Nuestro
  proyecto se creó después del incidente y el deploy de postgres salió
  SUCCESS: el workspace no está en pausa de deploys. Evaluación de riesgo
  2026-11-02: sin impacto en datos (BD vacía, creada post-incidente); riesgo
  npm verificado limpio (front solo depende de next/react/react-dom; el
  lockfile no contiene chalk/debug/ansi-styles/strip-ansi/wrap-ansi/
  supports-color); riesgo real vigente: rotación de secretos pendiente del
  2026-10-30 (VERCEL_TOKEN, clave Gmail, ADMIN_CLAVE productiva).
- **Variables Railway → Vercel (pendiente del propietario):** Vercel
  (serverless) no entra a la red privada de Railway, así que el PostgreSQL
  necesita TCP proxy público: dashboard → servicio `postgres` → Connect/Data
  → «Public network» → agregar proxy TCP del puerto 5432 (la API pública solo
  expone `tcpProxyDelete`, no la creación). Con el host:port público, el
  propietario rescata la URL de conexión del mismo panel y la entrega al
  agente, que la fija como `DATABASE_URL` del proyecto Vercel `-ag24` vía API
  REST (sin reimprimirla) y verifica que `/api/sesion` deja de responder 503
  «base de datos no configurada». Las demás variables de `-ag24`
  (`ADMIN_*`, `GOOGLE_CLIENT_*`, etc.) siguen fijadas desde el 2026-10-30.

Flujo original del runbook (referencia, previo a la creación por API):

1. **New Project → Deploy from GitHub** → elegir el repo → servicio único
   (el `railway.toml` define `python -m servicio` y healthcheck `/readiness` desde 2026-11-16; antes `/salud`).
2. **PostgreSQL**: `New → Database → PostgreSQL`; copiar la URL interna que
   Railway genera (`DATABASE_URL`) y asignarla al servicio.
3. **Variables del servicio** (valores reales nunca en el repo):

   | Variable | Origen |
   |---|---|
   | `DATABASE_URL` | Postgres interno de Railway |
   | `ADMIN_USUARIO` / `ADMIN_CLAVE` | credenciales del admin inicial |
   | `ADMIN_EMAIL` | Gmail con que entrará por Google |
   | `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Cloud Console |
   | `GOOGLE_REDIRECT_URI` | `https://<tu-dominio-api>/auth/google/callback` |
   | `FRONT_URL` | URL del front en Vercel |
   | `ORIGEN_FRONT` | misma URL del front (CORS) |
   | `COOKIE_SEGURA` | `1` (cookie Secure + SameSite=None entre orígenes) |
   | `SERVICIO_HOST` | `0.0.0.0` |
   | `GOOGLE_ADMIN_EXIGE_MFA` | opcional, **no definir** por ahora. `1` = modo estricto: el administrador sin TOTP no entra con Google (`mfa_requerido`). Sin definir: entra para activar su 2FA con aviso persistente. Con TOTP activo el código se pide siempre |
   | `SERVICIO_PUERTO` | opcional: el código reserva `$PORT` (Railway lo inyecta); `SERVICIO_PUERTO` manda si se define |

4. **Login con Google en producción**: en Cloud Console, agregar la URI
   `GOOGLE_REDIRECT_URI` productiva al cliente web (la local sigue para dev)
   y en «Dominios autorizados» incluir `hotelherencia.cl` si el front vive
   en un subdominio.
5. Verificar: `GET https://<api>/salud` → 200 y `GET /auth/google/estado`
   → `{"configurado":true}`.

## H7/T4 — Front en Vercel

1. **New Project → Import GitHub** → el mismo repo, root `front/`.
2. **Variable de build**: `API_BASE_URL=https://<api-de-railway>` (se inyecta
   en `npm run build`; sin ella el build falla).
3. Build por defecto `next build`, output del framework auto-detectado.
4. Verificar: abrir la URL de Vercel → `/login` muestra el botón de Google
   (el backend responde `configurado: true`) y entrar completa el circuito
   Vercel ↔ Railway con la cookie cross-site.

## H7/T4b — Variante: todo en Vercel (REQUISITO PROPUESTO, 2026-10-30)

Preparación local hecha, pendiente de confirmación del propietario porque
**sustituye a H7/T3 (Railway)**: un solo proyecto Vercel con dos *services*
(`vercel.json` en la raíz): `front` (Next.js) y `servicio` (FastAPI,
`entrypoint: api_vercel:app`). El rewrite `/api/(.*)` expone la API
bajo el mismo dominio; el front se compila con `API_BASE_URL=/api` y las
llamadas del navegador son mismo-origen (sin CORS; cookie `Secure` con
`SameSite=None` sigue sirviendo). El entrypoint quita el prefijo `/api` antes
de enrutar; ninguna ruta del API cambia. `GOOGLE_REDIRECT_URI` sería
`https://<dominio>/api/auth/google/callback`.

Variables del proyecto (compartidas entre services): las de H7/T3 menos
`SERVICIO_HOST`/`SERVICIO_PUERTO`/`ORIGEN_FRONT`, más `API_BASE_URL=/api`
(variable de build del front) y `DATABASE_URL` de PostgreSQL externo
(Vercel Postgres/Neon/u otro; sin él la variante no arranca).

Verificado en local (2026-10-30): entrypoint sirve `/api/salud` y
`/api/auth/google/estado`; build del front con `API_BASE_URL=/api`; suite
commiteada del servicio 42/42 contra una base fresca.

**Builds en Vercel (2026-10-30).** El de `4905942` falló con
`FASTAPI_ENTRYPOINT_NOT_FOUND`: el CLI no lee el `entrypoint` de `services`
en `vercel.json`. El de `478306a` (15:14) volvió a fallar: `pyproject.toml`
tenía `entrypoint = "api/index.py"`, una ruta, y el CLI 65.4.0 solo acepta
`modulo:variable`. El mensaje pidió `[tool.vercel] entrypoint = "api_vercel:app"`.
Corrección: `api_vercel.py` en la raíz reexporta `servicio.api_vercel.app` y
el `pyproject.toml` de la raíz declara esa clave. Si la raíz del proyecto es
`servicio/` (`-ag24`), `servicio/pyproject.toml` declara lo mismo y
`servicio/api_vercel.py` inserta la raíz del repo en `sys.path`. Ninguno de
los dos `pyproject.toml` afecta a pip ni a Railway.

**Despliegue real (2026-10-30, tarde) — regla del autor y estado actual.**

- Regla del autor (plan Hobby): el proyecto Vercel solo despliega commits cuyo
  email de autor se mapee a la cuenta GitHub dueña del proyecto. Comprobado este
  día: `hotelherenciacl@gmail.com` (cuenta `hotelherencia`) → build OK;
  `construccion@herencia.local` (sin cuenta GitHub) → bloqueado («commit author
  email is not valid»); `herrera.jara.cristobal@gmail.com` (cuenta `cherrera0001`,
  no es la dueña) → bloqueado. El repo quedó con `git config user.email
  "hotelherenciacl@gmail.com"` (local al repo). Comando para verificar a qué
  cuenta mapea un email: `gh api repos/hotelherencia/plataforma-salman-herencia-oficial/commits/<sha> --jq '.author.login'`.
- Tres proyectos Vercel quedaron conectados al mismo repo (cada push dispara los
  tres; el estado de cada uno se ve rápido con `gh api repos/.../commits/<sha>/status`):
  1. `dev-2ddb/plataforma-salman-herencia-oficial` — **canónico**. Build de
     `478306a` completado; el dominio sirve el front (Next da 404 en `/api/*`):
     el proyecto quedó como front-only (framework Next.js, root `front/`, ajuste
     del propietario en el dashboard).
  2. `dev-2ddb/plataforma-salman-herencia-oficial-ag24` — falla. Pendiente:
     revisar logs (`npx vercel inspect dpl_A2EcuvDYdaibsdqGb6NPzkNwyx53 --logs`
     con la cuenta dev-2ddb) o eliminar el proyecto.
  3. `cherrera0001s-projects/plataforma-salman-herencia-oficial-main` — proyecto
     fantasma creado al linkear localmente (`vercel link`); bloquea pushes y
     ensucia el estado. Eliminar.
- `API_BASE_URL=/api` se fijó por CLI por error en el proyecto (3) y fue
  eliminada el mismo día. La variable correcta depende de la decisión pendiente:
  **T4** (front en Vercel + API en Railway → `API_BASE_URL=https://<railway>`,
  ver H7/T3) o **T4b** (todo en Vercel → reconfigurar el proyecto canónico para
  que construya desde la raíz del repo, donde `vercel.json` con `services` +
  `api_vercel:app` en `pyproject.toml` gobiernan; entonces `API_BASE_URL=/api` y
  `DATABASE_URL` de PostgreSQL externo — sin él el servicio arranca en memoria y
  no persiste —, más `ADMIN_USUARIO`/`ADMIN_CLAVE`/`ADMIN_EMAIL` y
  `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` en el dashboard).
- Pendiente menor: decidir si la siembra de `HAB-SINT-101..103` al arrancar tiene
  sentido en producción (hoy `sembrar_habitaciones` sigue corriendo).

## H7/T5 — Revisión de configuración (regla permanente, 2026-10-30)

**Método probado el 2026-11-02 para operar la consola de Google cuando el
propietario no logra alinearse en la UI** (HECHO DOCUMENTADO, pedido del
propietario): Google Cloud SDK (`winget install Google.CloudSDK`) +
`gcloud auth login` para sesión con alcance cloud-platform; las APIs de
administración de clientes OAuth están apagadas (IAP OAuth Admin APIs
retiradas en 2026 y exigen organización), así que la edición del cliente se
hace **automatizando el navegador**: Playwright para Python en Windows
(`pip install playwright` + `playwright install chromium`; con Google el
login hay que usar `channel="chrome"` —el Chromium de Playwright es
rechazado como «navegador no seguro»—, `launch_persistent_context` para
conservar la sesión entre pasos y credenciales leídas desde `.env` dentro
del proceso, jamás impresas). El propietario completa el sign-in si Google
lo exige; el agente hace el resto (reconocer la página con volcado de
botones/enlaces y capturas, luego editar-guardar).

**Caso resuelto con este método (2026-11-02): el `redirect_uri_mismatch` del
login con Google.** La causa nunca fue la app: el cliente «Plataforma Herencia
Login» (`1093725761252-…`) tenía como URIs de redirección solo
`localhost:8080/…`, un dominio personalizado con typo (`plataforma.
hotelherrencia.cl/…`, doble r) y la del backend Railway — la URI que la app
envía en producción (`…vercel.app/api/auth/google/callback`) **nunca** estaba
registrada (los «orígenes de JavaScript» sí incluían el dominio del front, lo
que confundía la revisión manual). Las pruebas con `curl` daban 302 porque ese
cliente sin sesión solo pasa validación sintáctica; el navegador con sesión de
Google sí atraviesa la política y fallaba. Se agregó la URI exacta desde la
propia consola (la UI nueva de Google Auth Platform es un formulario editable
en línea: sección «URIs de redireccionamiento autorizados», botón «Agregar
URI»; ojo, los campos son `input[type=text]` y el foco hace scroll del valor
largo — verificar `input_value()` antes de guardar). Tras el guardado, el
authorize devuelve la pantalla de cuenta de Google. El último paso (ingresar
la contraseña de Google) lo bloquea Google ante automatización
(`/v3/signin/rejected`) — lo completa el humano en su navegador. La consola
advierte: la configuración puede tardar de 5 minutos a algunas horas en
aplicarse. Pendiente decisión del propietario: corregir el dominio con typo
cuando active `plataforma.hotelherencia.cl`.

**Auditoría de seguridad y E2E en producción (2026-11-02, commit `8780cc0`):**
rate limit de login roto en producción — los proxies de borde de Railway rotan
la IP vista y el contador en memoria por (ip, usuario) nunca llegaba a 5 (14
intentos sin 429). Fix: `FrenoDeLogins` ganó contador por usuario
(`bloqueado_usuario`/`registrar_fallo_usuario`/`reiniciar_usuario`), cableado
en `POST /sesion`; la prueba `test_freno_por_usuario_no_depende_de_la_ip` pasa
y la suite bajó de 21 a 20 fallos (resto preexistente del adaptador ADP).
Batería E2E en vivo verificada: freno 401×5→429; cookie `sid` con
`HttpOnly; SameSite=none; Secure`; CORS solo con origen del front (preflight y
con credenciales); cabeceras `nosniff`/`DENY`/`no-referrer`; 401 en endpoints
protegidos sin sesión; circuito autenticado 200 en `/sesion`, `/hotel/oferta`
(con params), `/hotel/caja?fecha`, `/hotel/reservas`, `/usuarios`,
`/auth/google/estado`. Límite del freno: en memoria por proceso (reinicia con
redeploy; ventana 5 min). Hardening pendiente (propietario): límite de gasto
mensual en Railway (Usage/Billing), TOTP del admin (`POST /cuenta/2fa`),
rotación de secretos.

Pedido del propietario: revisar siempre la configuración efectiva contra
`.env` antes de desplegar o diagnosticar. Auditoría del 2026-10-30
(presencia, no valores):

- `.env` local define: `DATABASE_URL`, `GOOGLE_CLIENT_ID`,
  `GOOGLE_CLIENT_SECRET`, `ADMIN_USUARIO`, `ADMIN_CLAVE`, `ADMIN_EMAIL`,
  `ORIGEN_FRONT`, `COOKIE_SEGURA=1`, `SESSION_HORAS=12`. `GOOGLE_REDIRECT_URI`
  y `FRONT_URL` siguen apuntando a `localhost`.
- GitHub Actions: sin secrets ni variables. Proyecto Vercel canónico: sin
  variables configuradas (pendiente según decisión T4/T4b).
- Valores que deben cambiar en producción respecto de `.env` local:
  `DATABASE_URL` (la del proveedor elegido), `GOOGLE_REDIRECT_URI`
  (`https://<dominio>/auth/google/callback` en T4; `.../api/auth/...` en T4b
  y hay que registrarla en Cloud Console), `FRONT_URL`/`ORIGEN_FRONT` (URL de
  Vercel; sin efecto en T4b) y `SERVICIO_HOST=0.0.0.0` en Railway (T4).
  `ADMIN_*` y `GOOGLE_CLIENT_*` pueden reutilizarse; la clave del admin
  inicial conviene rotarla tras el primer login en producción.
- Observación local (sin verificar): con `COOKIE_SEGURA=1` sobre
  `http://localhost` el navegador puede rechazar la cookie (Secure sin https);
  si el login local falla tras ese cambio, probar con `COOKIE_SEGURA=0`.
- Acelerador (2026-10-30): `scripts/mapear_variables_despliegue.py` lee el
  `.env` en la máquina del propietario y imprime los pares CLAVE=valor listos
  para el dashboard (marca lo que parece local). El agente no lo ejecuta sobre
  el `.env` real (política de secretos); lo corre el propietario:
  `python scripts/mapear_variables_despliegue.py t4b --dominio https://<dominio>`
  o `... t4 --railway https://<api> --front https://<front>`.

## H7/T4c — Backend en Vercel (decisión operativa, 2026-10-30, a ratificar)

Con el token del equipo (vive en `.env`, se usa sourced, nunca en el repo) se
inspeccionó `dev-2ddb`. **Topología final (limpieza hecha el 2026-10-30):** dos
proyectos — `plataforma-salman-herencia-oficial` (front: Next.js, root
`front/`) y `plataforma-salman-herencia-oficial-ag24` (API/backend: FastAPI,
root = raíz del repo). Se eliminaron los duplicados `-3lgt`,
`plataforma-salman-herencia` y el proyecto fantasma
`cherrera0001s-projects/plataforma-salman-herencia-oficial-main`.

Decisión operativa: backend en Vercel en `-ag24` (forma T4 con API en Vercel
en lugar de Railway, porque no requiere cuentas nuevas):

- `-ag24` quedó con `rootDirectory` = raíz del repo (antes `servicio/`, cuyo
  bundle no incluía `core/` → 500). Confirmado: el `vercel.json` de la raíz
  SÍ se honra — el front sirve en `/` y el API en `/api/*` (servicio
  FastAPI). Entrypoint `api.index:app` (pyproject de la raíz); `api_vercel:app`
  solo resuelve con raíz `servicio/` (servicio/pyproject.toml), no desde la
  raíz. Con un pyproject presente el build instala dependencias desde
  `[project].dependencies`: sin esa tabla la función falla en runtime con
  `ModuleNotFoundError` (psycopg, 2026-10-30); ambos pyproject la llevan.
  Además el equipo tenía Vercel Authentication (`all_except_custom_domains`)
  y había que desactivarlo en `-ag24` para exponer el API. URL pública:
  `https://plataforma-salman-herencia-oficial-delta.vercel.app` (rutas del
  API bajo `/api/…`; el wrapper también acepta rutas directas).
- Variables de producción fijadas en `-ag24` (vía API REST, 201):
  `ADMIN_USUARIO`, `ADMIN_CLAVE`, `ADMIN_EMAIL`, `GOOGLE_CLIENT_ID`,
  `GOOGLE_CLIENT_SECRET`,
  `GOOGLE_REDIRECT_URI=https://plataforma-salman-herencia-oficial-delta.vercel.app/api/auth/google/callback`
  (verificado en producción el 2026-11-02: la app envía a Google la variante
  con prefijo `/api`; el `redirect_uri_mismatch` se resuelve registrando
  exactamente esa URI en Cloud Console),
  `COOKIE_SEGURA=1`, `SESSION_HORAS=12` y `ORIGEN_FRONT`/`FRONT_URL` = URL
  del front canónico. Falta `DATABASE_URL` externo (ver H7/T5): sin él los
  endpoints con persistencia responden **503 «base de datos no
  configurada»** (fix del 2026-10-30 en `_conexion`; antes era un 500 por
  `AttributeError`), y con él el API persiste de verdad.
- Front canónico: `API_BASE_URL` (build) =
  `https://plataforma-salman-herencia-oficial-delta.vercel.app`; exige
  rebuild, se dispara con el push.

Pendiente del propietario: registrar la URI de redirección productiva en
Google Cloud Console (sin eso el login con Google falla en el consentimiento);
aprovisionar PostgreSQL externo y fijar `DATABASE_URL` en `-ag24`; **rotar
`VERCEL_TOKEN` y la clave de aplicación de Gmail** (se expusieron en chat el
2026-10-30) y regenerar `ADMIN_CLAVE` en producción.

## Cierre del día 2026-11-02

HECHO DOCUMENTADO. Día de puesta en producción real de la V1 (18 commits):

- **Backend Railway completo** (orden del propietario, `RAILWAY_TOKEN`): proyecto,
  PostgreSQL 16 (imagen Railway `postgres-ssl`, volumen, PITR activo por el
  propietario), servicio conectado al repo con auto-deploy, dominio público,
  variables (incl. `ADMIN_*` fijados por el propietario vía chat). Issue #254
  cerrada; login admin 200 con sesión real verificado.
- **Topología final mismo-origen**: el proyecto API de Vercel (`-ag24`) fue
  eliminado del equipo; el front consume `/api/*` con rewrite a Railway (adiós
  CORS y cookies de terceros, que bloqueaban el login en Chrome).
- **Google OAuth operativo**: la causa del `redirect_uri_mismatch` nunca fue la
  app — la URI de redirección productiva no estaba registrada en el cliente
  (la consola tenía solo localhost, un dominio con typo `hotelherrencia` y la
  de Railway). Se agregó la URI exacta automatizando la consola (método nuevo
  documentado arriba); el flujo ya llega a la pantalla de cuenta de Google.
  Prueba final con credenciales reales pendiente del propietario en su
  navegador (Google rechaza la entrada automatizada).
- **Seguridad**: freno de logins por usuario (bug real: los proxies de borde
  rotan la IP; suite 21→20 fallos), CORS estricto, cabeceras, cookie
  `HttpOnly;Secure;SameSite=None`, validación de campos obligatorios en 6
  formularios (un ID vacío producía 404 crudos).
- **Integración front**: capa de interpretación de respuestas
  (`mensajeDeError`, 404/422/códigos), contrato de errores estandarizado a
  `{"detail": …}` en 16 respuestas del backend, confirmaciones legibles con
  detalle plegable y resumen por tipo de operación.
- **Tablero**: #251 (historia H7) y #217 (épica despliegue) cerradas con
  evidencia; #275 creada (rotación de secretos); los 12 T-DEC siguen abiertos
  como «Decisión humana» del propietario.
- **Documentación nueva**: `docs/funcional/` (arquitectura, flujos, dominio —
  cómo funciona la app).
- **Incidente Railway 2026-10-21** contextualizado: revocación de tokens/sesiones
  (explica el comportamiento del `RAILWAY_TOKEN`: GraphQL sí, CLI no).

Pendiente al cierre: rotación de secretos (#275), prueba de «Entrar con Google»
en navegador del propietario (posible aviso «app no verificada» → avanzado →
continuar), corrección del dominio con typo cuando se active
`plataforma.hotelherencia.cl`, límite de gasto mensual en Railway (dashboard),
TOTP del admin, y las 12 decisiones Q-* del propietario.

## Cierre del día 2026-10-30

Avances del día (HECHO DOCUMENTADO):

- **H7 operativo:** front y API/backend desplegados en Vercel (equipo
  `dev-2ddb`); topología final de dos proyectos tras limpiar duplicados
  (`-3lgt`, `plataforma-salman-herencia` y el fantasma de
  `cherrera0001s-projects`). Cada push a `main` reconstruye ambos.
- **Identidad Git obligatoria** `hotelherenciacl@gmail.com` forzada por
  `includeIf` (`hasconfig` por URL del remoto) en Windows y WSL — regla
  Hobby de Vercel: solo despliega el autor dueño del proyecto.
- **Lecciones del build de Vercel:** entrypoint en formato `modulo:variable`
  bajo `[tool.vercel]`; con un `pyproject.toml` presente las dependencias se
  instalan desde `[project]` (sin ella, `ModuleNotFoundError` en runtime);
  el `vercel.json` con `services` sí se honra (front en `/`, API en `/api/*`);
  ojo con Vercel Authentication del equipo; sin `DATABASE_URL`, `_conexion`
  responde 503 (era 500).
- **Variables de producción** fijadas vía API REST en el proyecto API (11,
  incluidas `GOOGLE_CLIENT_*`) y en el front (`API_BASE_URL` con prefijo
  `/api`); Google OAuth `configurado:true` en producción.
- **Adaptador del dominio hotel a PostgreSQL** y backlog ADP versionados
  (`6c54ff9`, trabajo en curso del propietario; suite del servicio: 110 OK y
  21 fallos preexistentes en `test_preh7_seguridad.py`).

Verificado en producción el 2026-10-30: front 200; `/api/salud` 200;
`/api/auth/google/estado` → `configurado:true`; `/api/sesion` → 503 claro
«base de datos no configurada»; builds en verde por push (dos contextos).

Pendiente al cierre: `DATABASE_URL` externo (Neon/Vercel Postgres); registrar
el redirect de Google en Cloud Console; rotación de secretos expuestos en
chat; ratificación del propietario de la decisión «API en Vercel en lugar de
Railway» (H7/T4c).

## Aceptación de H7

Las tres piezas juntas: front de Vercel leyendo solo `API_BASE_URL`, contrato
servido por el backend de Railway, persistencia real en su PostgreSQL;
login usuario/clave+TOTP y login con Google funcionando en producción.

## Compuerta previa al despliegue (orden del propietario, 2026-11-05)

La verificación es **integral y local**, y se corre **antes** de aprobar
cualquier deploy (GitHub Actions quedó descartado como vehículo: bloquea la
construcción; ver #331):

```bash
.venv/bin/python scripts/verificar_local.py
```

Revisa, en orden: estado del repo (specs/contrato/tablero/evidencia), dominio
(5 raíces), servicio (suite completa contra base dedicada creada al vuelo),
unitarios de la landing y build de producción del front. **Solo se aprueba el
deploy con TODO en verde**; en rojo: revisar, evaluar y corregir antes de
desplegar.

## Variables añadidas el 2026-11-18 (épica #368)

- `CORREO_CLAVE_CIFRADO` (obligatoria para #355): clave Fernet que cifra las claves de los buzones de correo. Se creó en Railway el 2026-11-18. Rotarla obliga a reingresar las claves de los buzones.
- Avisos (#353), todas opcionales:
  - `AVISO_CORREO_DESTINO` y `SMTP_*`;
  - `AVISO_WHATSAPP_*` y `WHATSAPP_ACCESS_TOKEN`;
  - `AVISOS_INTERVALO_SEGUNDOS`.
  El buzón de envío configurado en Configuración → «Correo» reemplaza al SMTP de variables.
- `LEADS_VENTANA_NUEVO_DIAS` (#354): por defecto 30.
- `TAREAS_DE_FONDO`: `0` apaga los hilos periódicos. Las apps de prueba no los encienden.

Detalle y estado en `backlog/hallazgos-2026-11-18.md`.

## Operación continua (añadido 2026-11-03, de los issues v1-issue-04/05)

### Aprobación de deploys (Railway, política post-incidente)

Desde el incidente de Railway 2026-10-21, los deploys del servicio quedan en
estado **NEEDS_APPROVAL**: cada push a `main` genera un despliegue que debe
**aprobarse a mano** antes de servir. Procedimiento del propietario:

1. Panel Railway → proyecto `plataforma-salman-herencia` → **Deployments**.
2. El deploy más reciente aparece con el estado pendiente: **Approve** (o
   «Redeploy» si quedó atascado). Tiempo típico de build: 2–8 min.
3. Comprobar el despacho: `curl -s https://servicio-production-a2d7.up.railway.app/salud`
   y, tras una ampliación del contrato,
   `curl -s -o /dev/null -w "%{http_code}" .../hotel/habitaciones` → **401**
   (vivo y exigiendo sesión) en vez de 404 (build viejo).

Mientras el deploy no se aprueba, producción sigue sirviendo el build
anterior: el front nuevo puede llamar endpoints que aún no existen y mostrar
estados vacíos interinos. Esto no es un fallo: es la aprobación pendiente.

### Diagnóstico: la app «no hace nada» en `next dev`

Si en desarrollo local los formularios parecen muertos (al enviar, la URL
queda con `?` y nada ocurre), casi siempre es la **hidratación bloqueada**:
el entorno del desarrollador no deja pasar el WebSocket HMR de Next
(`ws://127.0.0.1:3000/_next/hmr`) y React no llega a hidratar la página
(los `useEffect`/`onSubmit` nunca se conectan). No es un defecto de la app:
así funciona el modo desarrollo tras un proxy que corta `ws://`. Comprobaciones:

- Consola del navegador: errores `WebSocket connection to ... failed`.
- `http://127.0.0.1:8080/salud` del backend debe responder 200 (la API no es
  el problema).
- Contrastar con el **build de producción** (`npm run build && npm run start`):
  ahí no hay HMR y la hidratación es inmediata. La revisión E2E siempre corre
  contra el build de producción por esto.

### Orden de despliegue (V1-ISSUE-18, 2026-11-03)

Vercel publica el front en cada push; Railway espera aprobación a mano. Si
Vercel se adelanta a Railway, el front llamará endpoints que el build viejo
no tiene (`/publico/*`, fichas, indicadores). Por eso el orden correcto al
aprobar un lote que toque ambos artefactos es:

1. **Railway primero**: aprobar el deploy del servicio y verificar que el
   build nuevo sirve:
   - `curl -s https://servicio-production-a2d7.up.railway.app/salud` → 200;
   - `curl -s -o /dev/null -w "%{http_code}" https://servicio-production-a2d7.up.railway.app/publico/disponibilidad?inicio=<futuro>&fin=<futuro+2>&personas=2`
     → **200 u otro 4xx legible** (existe) en vez de 404 (build viejo).
2. **Verificar los empates de tarifas de la migración 0009** (solo lectura;
   la migración rellenó `tarifas.creado_en` en orden físico para desempatar
   la vigencia: si dos tarifas de una misma habitación comparten
   `fecha_desde`, gana la de `creado_en` más reciente — una vigencia podría
   cambiar al aplicarse en producción). Consulta para el propietario o el
   administrador de la base de producción:
   ```sql
   SELECT habitacion_id, fecha_desde, count(*)
   FROM tarifas GROUP BY habitacion_id, fecha_desde HAVING count(*) > 1;
   ```
   Si devuelve filas, decidir cuál tarifa debe quedar vigente (cargar una
   tarifa nueva con la fecha_desde deseada hace que gane la nueva) **antes**
   de seguir.
3. **Vercel después**: el front ya publicado automáticamente encuentra el
   contrato completo en el backend.

### Canal público en producción — checklist previo (V1-ISSUE-26)

El canal `/publico/*` y `/reservar` están construidos y verificados en
local, pero **no deben activarse en producción** hasta que el propietario
complete (todo requiere su decisión o sus datos reales):

- [ ] Deploy Railway del lote actual aprobado (sección anterior).
- [ ] **Empresa real**: titular aportado el 2026-11-10 — razón social
      **Herencia SpA**, RUT **76.707.504-9**, domicilio legal 5 de Abril 441,
      oficina 3, Chillán, Región de Ñuble (misma ficha que la política
      `2026-11-10-aviso-02`). Giro (2026-11-09): inicio 27-02-2017, rubros
      `551001` hoteles y `561000` restaurantes. En Railway hay que fijar
      `EMPRESA_TITULAR=1` (o `EMPRESA_ID=EMP-HERENCIA-001`,
      `EMPRESA_NOMBRE=Herencia SpA`, `EMPRESA_RUT=76.707.504-9`,
      `EMPRESA_ES_SINTETICA=0`) y redesplegar para que `GET /salud` deje de
      devolver `EMP-SINTETICA-001`. La migración `0017_empresa_titular`
      reetiqueta el tenant en la base.
- [ ] **Habitaciones y tarifas reales** (V1-ISSUE-41): la carga documental
      es un **comando puntual** (W16-A02, auditoría 2026-11-16):
      `python scripts/aplicar_documental_desde_env.py [--simular]`. Por
      defecto solo inserta lo que falta: HAB-01..17, tarifas referenciales
      en habitaciones sin tarifa y el paquete documental `doc_*` (migración
      `0018`, consultable en `/hotel/documental/*`). `--retirar-ajenas` da
      de baja lógica las habitaciones fuera de HAB-01..17 (nunca borra
      reservas, pagos ni historial) y `--activar-reales` reactiva solo las
      que dejó fuera la carga B1 (no las retiradas por mantención).
      `INVENTARIO_DOCUMENTAL=1` ya **no** va en el `startCommand` de Railway;
      si se deja en el entorno, el arranque solo hace las altas idempotentes,
      y en Vercel (`VERCEL=1`) no hace nada.

### Migraciones en el arranque (NEW-01, 2026-11-16)

Cada arranque (Railway y cada arranque en frío de Vercel) aplica las
migraciones pendientes, ahora serializadas con `pg_advisory_xact_lock`
(dos instancias simultáneas ya no compiten). Para sacar las migraciones
del arranque en frío de Vercel:

1. Aplicar las migraciones con el comando explícito
   `python -m servicio.migrar` (o `--revisar` para solo listarlas) antes de
   desplegar, o dejar que las aplique Railway en su arranque.
2. Poner `MIGRAR_AL_ARRANCAR=0` en las variables de Vercel. Con eso la
   función solo verifica que no haya pendientes y, si las hay, no arranca
   (error explícito en vez de servir con un esquema viejo).

Railway usa `/readiness` como healthcheck de despliegue (OBS-02): un deploy
sin base o sin `schema_migrations` no pasa a producción.
- [ ] **ORIGEN_LANDING=https://hotelherencia.cl** en las variables de Railway
      (sin ella la landing no tiene CORS hacia `/publico/*`).
- [ ] **Política de respaldo y datos personales** (Q-CORE-03, Ley 21.719):
      las solicitudes guardan nombre y contacto del huésped; definir
      retención y quién los procesa.
- [ ] **CTA de la landing** (v1-issue-25 / V1-ISSUE-42): el enlace a
      `/reservar` debe llevar `ref` tras la consulta; no publicar el CTA
      hacia producción sintética.
- [ ] Freno de abuso vigente (`PUBLICO_MAX_POR_MINUTO`, por defecto 6).
- [ ] **Cuenta administradora nominada** (V1-ISSUE-43): ver sección abajo.
- [ ] **Enlace Google Business Profile / Maps** (V1-ISSUE-44): ver sección abajo.

### Inventario real (V1-ISSUE-41 / #336)

La oferta pública es exactamente lo que hay en `habitaciones` + `tarifas`
con estado vendible. No se inventa el listado en código.

1. El propietario entrega por cada unidad: identificador (p. ej. `HAB-101`),
   tipo, capacidad y tarifa noche (desde, hasta, monto CLP).
2. Un `administrador` entra a `/hotel/habitaciones`, da de alta o edita cada
   unidad (`PUT /hotel/habitaciones/{id}`) y carga la tarifa vigente.
3. Las sintéticas `HAB-SINT-101..103` se sacan de la oferta **sin borrar
   historial**: `POST /hotel/habitaciones/HAB-SINT-10x/servicio` con
   `fuera_de_servicio` y motivo («inventario de prueba») o se les retira la
   tarifa vigente. La siembra al arranque (`sembrar_habitaciones`) solo hace
   `ON CONFLICT DO NOTHING`; no recrea tarifas.
4. Comprobar: `GET /publico/disponibilidad?inicio&fin&personas` no lista
   ningún `HAB-SINT-*`.
5. Bloqueo: sin el listado del propietario esta historia no se cierra. #314
   (razón social/RUT) sigue aparte.

### Cuentas privilegiadas y súper administrador (V1-ISSUE-43 / #338)

**Un solo súper administrador:** la cuenta institucional (`hotelherenciacl@gmail.com`). Nadie crea ni asigna
ese rol por la API (índice único `uq_un_super_admin_por_empresa`). Exige segundo factor activo: sin él solo puede
entrar a `/cuenta` a enrolarlo.

**Primera promoción (una sola vez, en Railway):** definir `SUPER_ADMIN_USUARIO` (nombre de la cuenta de arranque,
con rol `administrador` o `admin_plataforma`) y `SUPER_ADMIN_EMAIL` (el correo institucional, que debe estar vinculado
a esa cuenta). Al arrancar, si no hay súper administrador, esa cuenta lo es. Falla cerrado: sin ambas variables o con
otro correo, no promueve. Después se pueden retirar las variables.

**Segundo factor estricto (#461):** por defecto, administración y dueño sin TOTP activo solo alcanzan `/sesion` y `/cuenta` (para enrolarlo). `MFA_ESTRICTO=0` lo relaja y es solo para desarrollo y pruebas; el súper administrador siempre es estricto. Antes de desplegar este cambio conviene que cada persona haya enrolado su TOTP: quien no lo tenga verá solo «Mi cuenta» hasta activarlo.

**Jerarquía** (`servicio/roles.py`, `RANGO`): súper administrador 100 > dueño 90 > administrador 80 > administrador de
plataforma / de hotel 60 > recepción, caja, aseo 10. Nadie crea, cambia la clave, vincula correo, revoca ni da de baja
una cuenta de rango igual o superior; intentarlo da 403 y deja alerta. El administrador de plataforma solo gobierna
recepción, caja y aseo; el súper administrador crea los administradores y el dueño.

**Todo cambio de rol se valida:** un alta con rol privilegiado y cualquier cambio de rol (`POST /usuarios/{id}/rol`) quedan
pendientes hasta que los aprueba un `admin_hotel` o `administrador` que no sea quien los pidió ni el afectado
(la administradora del hotel, `hotelherencia01@gmail.com` con rol `admin_hotel`, que **no** es súper administradora, los ve y los aprueba en `/hotel/usuarios` y en el panel → «Cambios de rol pendientes»; ahí también ve el listado de usuarios, en solo lectura). Hasta entonces la cuenta nueva está inactiva. Hay dos excepciones,
registradas (`sin_aprobador`) y con alerta: **primer arranque** (la empresa nunca ha tenido un aprobador y el cambio nombra al
primero) y **recuperación** (no queda otro aprobador activo: el súper administrador nombra uno con `RECUPERAR_APROBADOR=1`
en Railway; retirar la variable al terminar). Fuera de esos casos, si falta un segundo aprobador el cambio queda pendiente.

Alta de la administradora del hotel (p. ej. `hotelherencia01@gmail.com`): el súper administrador crea una cuenta
`admin_hotel` con ese correo vinculado (la primera se aplica sin aprobador; las siguientes las valida ella). Entra con
usuario/clave o «Entrar con Google», cambia su clave en `/cuenta` y activa el segundo factor. Evidencia en #338: nombre de
usuario y fecha, sin clave. Una cuenta por persona: el buzón compartido no es una identidad.

### Enlace Maps / Business Profile (V1-ISSUE-44 / #339)

Google Maps no llama a nuestra API. El botón sale del Business Profile.

URL de reserva productiva (actualizada 2026-11-20 al dominio canónico):

`https://plataforma.hotelherencia.cl/reservar?utm_source=google_maps&utm_medium=organic&utm_campaign=perfil_negocio`

Pasos en Google Business Profile (cuenta Google del propietario):
1. Abrir **Google Business Profile** del hotel → **Editar perfil** → **Sitio web** y/o **Reservas** (enlace de reserva).
2. Pegar la URL anterior (sin datos personales en la query; `/reservar` descarta parámetros desconocidos sin mostrar avisos y limpia la URL canónica tras la carga).
3. Guardar y comprobar desde la ficha en Google Maps que el botón abre `/reservar`.
4. **No activar «Reserve with Google»** en esta historia (exige partner certificado y confirmación en línea; V1 mantiene solicitud con aprobación humana, D-PUB-01).

Evidencia para cerrar `#339`: captura de la ficha en Maps o del campo de enlace guardado en Business Profile (sin credenciales de Google). Tenant real (`Herencia SpA`) e inventario real ya están activos.


## Runbook: alta de la cuenta administradora nominada (V1-ISSUE-43 / #338, V1-ISSUE-51 / #352)

Qué es: una cuenta con rol `administrador` a nombre de la dueña o encargada, distinta de la cuenta
inicial del operador, para que nadie comparta la clave inicial. No se crea un rol nuevo.

Roles que existen (`servicio/roles.py`): `administrador` (administración del hotel y de la plataforma),
`admin_hotel` (solo el negocio: precios, habitaciones, reservas, cobros, caja, reportes),
`admin_plataforma` (usuarios, seguridad, ajustes), `recepcion`, `caja` y `aseo`.
Los tres administrativos exigen doble factor.

Pasos (los hace un administrador existente, en producción, con autorización del propietario):

1. Entrar a `/hotel/usuarios` y crear la usuaria con rol `administrador` (o `admin_hotel` si no
   debe gestionar usuarios). Anotar solo el nombre de usuario; la clave inicial se entrega por un
   canal privado y se cambia en el primer ingreso.
2. Para el ingreso con Google (#352): vincular el correo de la persona a `usuarios.email`. El correo
   **no** se escribe en issues ni en este repositorio (Ley 21.719); queda en el acta privada.
3. La usuaria inicia sesión, cambia su clave en `/cuenta` (pide la clave actual) y activa el segundo
   factor (`POST /cuenta/2fa` + activación con el código). Sin 2FA activo el panel avisa el enrolamiento.
4. Verificar: lista y edita habitaciones y tarifas, ve reservas y documento, registra Llegada y Salida,
   ve leads y solicitudes y crea cuentas de recepción y caja.
5. Evidencia en el issue (sin claves ni códigos TOTP): nombre de usuario y fecha de alta. La alta
   queda en la auditoría de la plataforma.

Qué no puede hacer cada rol: `recepcion` y `caja` no crean usuarios ni cambian precios; `aseo` solo
ve Aseo, incidencias, tareas, comunicados, turnos, biblioteca y mantenciones; `admin_hotel` no gestiona
usuarios ni seguridad; `admin_plataforma` no opera el negocio.

## Runbook: enlace de Google Business Profile hacia la reserva (V1-ISSUE-44 / #339)

Google Maps no llama a nuestra API: el enlace sale de la ficha del hotel (Google Business Profile).
V1 no usa «Reserve with Google»; la reserva sigue siendo una solicitud con aprobación humana.

1. En la ficha, campo «Sitio web» y «Enlace de reservas», poner la URL pública de reserva con UTM:
   `https://plataforma.hotelherencia.cl/reservar?utm_source=google_maps&utm_medium=perfil&utm_campaign=ficha`
   (o la landing con su botón hacia `/reservar`). La URL no lleva datos personales.
2. `/reservar` ignora los parámetros `utm_*`; sirven para medir el origen en las analíticas del dominio.
3. Probar desde un celular: abrir la ficha en Maps, tocar el enlace y llegar al formulario con la
   barra de Llegada, Salida y huéspedes.
4. Bloqueo vigente: hace falta el control de la ficha. La solicitud de administración del 16-11-2026
   sigue activa en la cuenta de gestión del hotel y el método de verificación no se ha iniciado.
   Eso lo ejecuta el propietario; no se publican correos ni credenciales de Google.
5. Evidencia: captura de la ficha con el enlace configurado, sin credenciales.
