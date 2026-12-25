# Protección de `main` y push protection

Al 2026-12-03. Activados en GitHub con la cuenta `hotelherencia`, administradora del repositorio. Contexto y
reglas de las revisiones: [secretos-y-datos-personales.md](secretos-y-datos-personales.md).

Son dos ajustes de GitHub que trabajan en momentos distintos. Proteger `main` controla qué puede entrar a esa
rama. El push protection controla qué se puede subir a GitHub, a cualquier rama.

## Proteger `main`

`main` es la rama desde la que Vercel y Railway despliegan: lo que entra ahí llega a producción. Tiene una
regla de protección en GitHub con estas condiciones:

1. **Nadie puede empujar directo a `main`.** Un `git push origin main` es rechazado. Todo cambio entra por un
   pull request (PR).
2. **El PR solo se puede fusionar si pasan las dos revisiones automáticas:**
   - `claves` (gitleaks), que busca claves;
   - `datos-sensibles`, que busca tarjetas y RUT de personas.

   Si una falla, el botón de fusionar queda bloqueado.
3. **Vale para todos,** incluida la cuenta administradora `hotelherencia`. Nadie se la salta.
4. **No exige aprobación de otra persona.** Se puede fusionar el propio PR si las revisiones pasan.
5. **No se puede reescribir el historial de `main`** (force push) **ni borrar la rama.**

Antes de esto, las revisiones solo marcaban en rojo: igual se podía fusionar, o empujar directo sin pasar por
ellas.

Comprobado el 2026-12-03 con el PR #489, desechable: una clave falsa (`SMTP_CLAVE=` con un valor aleatorio)
hizo fallar `claves` y GitHub dejó la fusión bloqueada. Se cerró sin fusionar.

## Push protection

Es una función de GitHub, separada de nuestras revisiones, que actúa en el momento de subir:

- **Escaneo de secretos:** GitHub revisa todo el repositorio, historial incluido, en busca de claves de
  servicios conocidos (Google, OpenAI, AWS, GitHub, Slack, etc.). Si encuentra una, crea una alerta en la
  pestaña Security.
- **Push protection:** si un `git push` a cualquier rama trae una de esas claves, GitHub lo rechaza antes de
  que la clave quede en el servidor.

Esto importa porque el repositorio es público. Proteger `main` impide que una clave llegue a producción, pero
una clave subida a una rama de trabajo ya quedaría visible para cualquiera, aunque nunca se fusione. El push
protection la frena antes.

Se puede saltar a propósito si es un falso positivo: GitHub pide un motivo y lo deja registrado. Además, solo
reconoce formatos de servicios conocidos; las reglas propias del proyecto, como `SMTP_CLAVE=…` o las URL con
clave, solo las revisa `claves` en el PR.

## Las capas juntas

| Capa | Cuándo actúa | ¿Se puede saltar? |
|---|---|---|
| Hook local (`.githooks/pre-commit`) | Antes de cada commit, en el equipo de quien trabaja | Sí, con `--no-verify` |
| Push protection | Al hacer `git push` a cualquier rama | Solo dando un motivo, que queda registrado |
| Revisiones `claves` y `datos-sensibles` | En cada PR | No: son obligatorias para fusionar |
| Protección de `main` | Al fusionar en `main` | No, ni siquiera la cuenta administradora |

## Qué cambia en el día a día

Ya no se trabaja directo sobre `main`:

1. Crear una rama.
2. Subir los cambios.
3. Abrir un PR y esperar las revisiones (tardan unos 10 segundos).
4. Fusionar.

Un arreglo urgente sigue el mismo camino. Para deshacer estos ajustes: la regla de `main` está en
Settings → Branches y el push protection en Settings → Code security.
