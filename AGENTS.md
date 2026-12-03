# Instrucciones del proyecto

**Fase (desde 2026-10-28): construcción V1 de la plataforma.** Ya no es solo
ingeniería documental: se construyen tres artefactos que se aceptan juntos —
front en Vercel, contrato API y backend en Railway — según
`docs/arquitectura/spec-front-v1.md`, `docs/arquitectura/spec-api-v1.md` y
`docs/arquitectura/spec-backend-v1.md`, que son la especificación gobernante.
Sustituyen al «destino» de `docs/arquitectura/plataforma.md`; ADR-001 y
`specs/*/plan.md` quedan como histórico no ejecutado. El hotel es el primer
módulo; cafetería, inmobiliaria y constructora quedan nombradas y fuera de
esta versión.

## Reglas que se mantienen

- Documentación de negocio en castellano. Toda decisión nueva lleva fuente o
  se marca como propuesta; distinguir HECHO DOCUMENTADO, REQUISITO PROPUESTO,
  DECISIÓN PENDIENTE y SUPUESTO.
- **Sin sistemas externos reales:** Webpay, Mercado Pago, SII, Booking,
  Airbnb y WhatsApp existen solo como puertos; sin adaptador responden «no
  configurado» y la API devuelve 503 con estado pendiente. Nada de pagos,
  facturación, envíos ni cambios en cuentas reales sin autorización
  específica.
- **El repositorio no lleva `.env`.** Secretos y `DATABASE_URL` viven en
  variables del despliegue (Railway/Vercel).
- **Ninguna clave, tarjeta ni dato personal innecesario** en el código, los
  registros ni lo que se envía a una IA (`docs/operacion/secretos-y-datos-personales.md`).
  La revisión `claves` + `datos-sensibles` (`.github/workflows/revision-secretos.yml`)
  bloquea la entrega; en cada clon, `git config core.hooksPath .githooks`. Una
  clave detectada se rota antes de cualquier otra cosa; jamás se «permite» en
  `.gitleaks.toml`. Textos hacia el modelo y registros pasan por `servicio/privacidad.py`.
- **Antes de desplegar o diagnosticar, revisar siempre la configuración
  efectiva** (orden del propietario, 2026-10-30): las claves que lee
  `servicio/configuracion.py` (`cargar_desde_entorno`) se reconcilian contra
  `.env` local y contra las variables del despliegue — mismas claves, valores
  del entorno que corresponda (`GOOGLE_REDIRECT_URI`, `DATABASE_URL`,
  `FRONT_URL`/`ORIGEN_FRONT` difieren entre local y producción). El agente no
  lee valores de `.env` (política de secretos): reconcilia claves y presencia,
  jamás contenido, y nunca los copia tal cual al despliegue.
- **Identidad Git obligatoria en los repos de `github.com/hotelherencia`**
  (orden reiterada del propietario, 2026-10-30): todo commit se hace siempre
  como `Herencia Construccion <hotelherenciacl@gmail.com>`, porque Vercel
  (Hobby) bloquea el deployment de cualquier otro autor. La máquina lo
  garantiza sola: `includeIf` en `~/.gitconfig` de Windows y de WSL
  (`hasconfig:remote.*.url:https://github.com/hotelherencia/**` →
  `~/.gitconfig-herencia`). En un entorno nuevo sin esa regla, fijar
  `git config user.email "hotelherenciacl@gmail.com"` en el clone antes de
  commitear. `construccion@herencia.local` queda vetado; solo existe en
  histórico anterior al 2026-10-30 y en un stash local de respaldo.
- **La especificación se cumple con hechos, no con prosa:** cada pieza se
  acepta con pruebas que la ejercen (HTTP contra el contrato, persistencia
  tras reinicio, reglas de sesión e idempotencia).
- Los módulos en memoria (`core/incremento1`, `verticales/*/incremento1`)
  son la especificación ejecutable del dominio: el servicio los importa y sus
  pruebas (181) no se rompen.
- El stack es el que el proceso ejecuta (Python + FastAPI + PostgreSQL 17;
  Next.js en el front). No elegir stack en prosa: se fija en código y en las
  tres specs.
- **Backlog reactivado (2026-10-28).** El tablero vive de la construcción V1:
  gobierna `backlog/v1/` (4 épicas: contrato API, backend, front y despliegue
  H7). El corpus documental de ciclos previos quedó cerrado en el tablero;
  no volver a abrir sus ítems salvo orden del propietario. El dictamen de
  plataforma (`docs/arquitectura/evaluacion-bases.md`) sigue siendo la
  escalera de verificación por filas.
- **Git y despliegue.** H1 a H6 corren en local: sin pull request y sin
  despliegue. El propietario ordenó versionar y publicar en GitHub el avance
  (commit/push del 2026-10-28 con H1–H3). La derogación plena queda en H7,
  que es el hito que publica la rama de trabajo y despliega Railway y Vercel.
  H7 no empieza hasta que existan las cuentas; no están verificadas.
