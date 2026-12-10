# Diapositivas de trazabilidad: issue, rama, commit, CI, entrega, despliegue (#14)

Guion de las diapositivas del bloque C de la defensa (ver el
[guion de la defensa](guion-defensa.md)): cómo se llega de una issue a lo que
corre en Render. Cada diapositiva indica el título, los puntos que lleva, qué
se dice (40 s por persona) y qué evidencia se abre en pantalla. Los datos son
reales y se han comprobado con `git` y `gh` el 10/12/2026.

Este fichero es el **contenido** de las diapositivas. El fichero de
presentación (PowerPoint, Google Slides o PDF) hay que montarlo con él; no
está en el repositorio.

## Diapositiva 1. La cadena completa (Juan Pozo)

Título: «De la issue al despliegue: cada cambio deja rastro».

Esquema (para dibujar en la diapositiva):

```mermaid
flowchart LR
    I[Issue #n] --> R[Rama n-descripcion]
    R --> C[Commits con #n]
    C --> CI[CI en cada push]
    CI --> V[Revision en la issue]
    V --> T[Merge en trunk]
    T --> E[Entrega a main y etiqueta]
    E --> D[Despliegue en Render]
```

Qué se dice: «Todo cambio empieza en una issue y se puede seguir hasta el SHA
que está en producción. Lo vamos a ver con una issue real, la #38.»

## Diapositiva 2. Issues y tablero (Juan Pozo, 0:40)

Puntos:

- Cada tarea es una issue con plantilla (funcionalidad, incidencia, tarea) y
  una tabla «Seguimiento»: responsable, revisor sugerido, estimación,
  dependencias y **nombre de la rama**.
- Etiquetas: `tipo:` (feature, bug, refactor, docs, ci), `prioridad:` y `WI:`.
- Hitos: `0.1.0` (seguimiento del 23/11), `0.2.0` (30/11) y
  `1.0.0 — Defensa 14/16 dic`.
- Tablero Kanban: Pendiente, En progreso, En revisión y Hecho (y Bloqueada).
  Primer reparto: 46 issues (decisión D-06, 20/11/2026); hoy llegan a la #61.

Evidencia: tablero `https://github.com/users/jjuanx/projects/2` y la issue
`https://github.com/jjuanx/FutbolHub/issues/38`.

## Diapositiva 3. Ramas y commits (Alejandro, 0:40)

Puntos:

- EGCFlow sin pull requests: `main` (entregas etiquetadas), `trunk`
  (integración) y una rama por issue, `<nº>-<descripción>`, creada desde `trunk`.
- Commits Conventional Commits en español y con la issue al final:
  `feat(dataset): actualizar el deposito y subir la version menor al editar (#38)`.
- Integración con `merge --no-ff`: el commit
  `chore: integrar 38-version-menor en trunk (#38)` deja constancia.
- Una rama de más de una semana sin integrar se justifica en la issue.

Evidencia, en una terminal: `git log --oneline --grep="(#38)" origin/trunk`
muestra `73ed865`, `f1e4f29`, `6a477d5` y `5afbccd`. Política completa en
`CONTRIBUTING.md`, secciones 7, 8 y 10.

## Diapositiva 4. El CI (Nicolás, 0:40)

Puntos: cuatro comprobaciones son obligatorias para desplegar (Commits, Lint,
Pytest y Selenium) y hay otras de apoyo. Se ejecutan en **cada push**, también
en las ramas de tarea (Branch Traceability solo en ellas, y Load a mano):

| Workflow | Qué comprueba |
|---|---|
| Commits Syntax Checker | Conventional Commits en cada commit |
| Branch Traceability | El nombre de la rama empieza por el número de la issue y cada commit lleva `(#n)` |
| Python Lint | flake8, black e isort |
| Pytest | Pruebas con MariaDB; cobertura mínima del 93 % |
| Selenium | Pruebas de navegador (#53) |
| Workflow Scripts | Pruebas de los scripts de GitHub Actions (cuando cambian) |
| Closed Issue Review | Reabre la issue si se cierra sin una revisión válida (#47) |
| Load Tests (Locust) | Carga, a mano (#55) |

Evidencia: pestaña Actions de la rama `38-version-menor`
(`https://github.com/jjuanx/FutbolHub/actions?query=branch%3A38-version-menor`):
en `73ed865` Pytest falló (`.../actions/runs/47151315964`) y en `6a477d5` todo
pasó (`.../actions/runs/47376187912`).

## Diapositiva 5. La revisión sin pull requests (Nicolás, mismo turno)

Puntos:

- Autor: pasa la issue a «En revisión» y asigna al revisor.
- Revisor distinto del autor (no puede revisar quien haya hecho commits):
  checklist de CONTRIBUTING y comentario `## Revisión de <rama>` con
  **✅ Aprobado** o **❌ Cambios solicitados**.
- Si pide cambios: el autor corrige y responde `## Cambios aplicados` con el
  commit (decisión D-11, #50).
- `CI_issue_closed.yml` reabre la issue si no hay una revisión válida.

Caso real, #38 (4/12/2026): Manuel pidió cambios (3 puntos: token en los logs,
test de edición, código 502); Juan María respondió con `6a477d5`. El CI reabrió
la issue una vez al intentar cerrarla porque la última revisión era «❌»:
#50 recoge cómo tratar ese caso. **Evidencia:** los comentarios de la #38.

## Diapositiva 6. Entrega y etiquetado (Alejandro, mismo turno)

Puntos:

- `main` solo recibe estados estables de `trunk` con el CI en verde, con
  merge, etiqueta `X.Y.Z` y release.
- 0.1.0: etiqueta sobre `94fe910`, release del 22/11/2026.
- 0.2.0: etiqueta sobre `fc64fb2`, release del 04/12/2026 (decisión D-12; salió
  con retraso respecto al 30/11 por depender de #8 y #9).
- 1.0.0: issue #13, pendiente. Antes de entregar se comprueba que `trunk`
  contiene todo `main`.

Evidencia: `https://github.com/jjuanx/FutbolHub/releases` (0.1.0 y 0.2.0). La
#38 está en la 0.2.0: `git merge-base --is-ancestor 5afbccd 0.2.0` termina con
éxito. Las #22, #35 y #43 a #46 no están en la 0.2.0 y llegan con la 1.0.0.

## Diapositiva 7. Despliegue continuo (Manuel, 0:40)

Puntos:

- Render con `Dockerfile.render` y MariaDB externa en filess.io; Auto-Deploy en
  Off.
- `CD_render.yml` se lanza al terminar el CI de un push a `main`. Exige que los
  **cuatro** (Commits, Lint, Pytest y Selenium) estén en verde para **el mismo
  SHA** y que ese SHA siga siendo la punta de `main`.
- Entonces hace `POST` al hook de Render con `ref=<SHA>` y consulta `/health`
  cada 10 s hasta 15 min, exigiendo `status: ok` y **el SHA exacto**.
- Si algo falla, el job queda rojo y abre una incidencia con la etapa que falló.

Caso real, #59 (4/12/2026): el CD de `fc64fb2` falló por falta del secreto
`RENDER_DEPLOY_HOOK_URL` y abrió la incidencia; el 06/12 se añadió el secreto, se
reejecutó el run `47383868852` en verde («Despliegue verificado: fc64fb2») y
`/health` devuelve ese commit.

Evidencia: `https://futbolhub.onrender.com/health` (hoy
`{"commit":"fc64fb2ba0b1a4405b71e515b276a5ad1d9dcb5f","status":"ok"}`) y la
ejecución de «Deploy on Render».

## Diapositiva 8. Incidencias (Juan María, 0:40)

Puntos:

- Plantilla de incidencia y etiqueta `tipo: bug`; la issue enlaza la que la
  causa.
- Casos reales: #49 (el CI aceptaba como revisión una plantilla dentro de un
  bloque de código), #59 (fallo de despliegue), #60 (la API daba 404 con
  datasets de fútbol; salió de la revisión de #16) y #61 (subida parcial sin
  aviso y con borrador huérfano en Zenodo).
- Una incidencia termina como cualquier issue: rama, revisión en la issue, CI
  y merge.

Evidencia: #60 (`.../issues/60`) y #59 (`.../issues/59`).

## Diapositiva 9. Diario y decisiones (Roberto, 0:40)

Puntos:

- La wiki es el diario: actas de reunión, decisiones justificadas D-01 a D-13
  e incumplimientos; el espejo versionado está en `docs/wiki/`.
- Cada decisión enlaza su issue: D-08 (entrega 0.1.0, #11), D-12 (0.2.0, #12),
  D-10 (MariaDB 10.7.4, #51), D-11 (cambios aplicados, #50), D-13 (retirada del
  CD heredado, #58).
- Documentos de apoyo por feature en `docs/` (Fakenodo, ranking de tendencias,
  Render, CD, protección de ramas) y la guía de búsqueda en la wiki.

Evidencia: `docs/wiki/Home.md` y `docs/wiki/Decisiones.md`.

## Diapositiva 10. Qué queda abierto (Juan Pozo, cierre)

No es obligatoria, pero da credibilidad: se dice qué está sin terminar.
Abiertas el 10/12/2026: #13 (entrega 1.0.0), #14 (esta preparación), #36
(historial de versiones, aprobada y sin integrar), #50, #51 y #52 (proceso y
MariaDB/TLS), #56 (protección de ramas), #57 (pruebas por miembro) y #61
(subida parcial, con cambios solicitados). Actualizar la lista el día de la defensa
con `gh issue list --state open`.

## Cómo está contado en 4:00

| Turno | Diapositivas | Quién |
|---|---|---|
| 0:00 a 0:40 | 1 y 2 | Juan Pozo |
| 0:40 a 1:20 | 3 y 6 | Alejandro |
| 1:20 a 2:00 | 4 y 5 | Nicolás |
| 2:00 a 2:40 | 7 | Manuel |
| 2:40 a 3:20 | 8 | Juan María |
| 3:20 a 4:00 | 9 | Roberto |

La diapositiva 10 la dice Juan Pozo en el cierre (bloque D), dentro de sus
0:30.
