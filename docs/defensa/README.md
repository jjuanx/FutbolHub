# Preparación de la defensa (#14)

Material para preparar la defensa del 14 o el 16 de diciembre de 2026 y el
vídeo de la demo. Responsable: Juan Pozo. Revisor sugerido: Roberto.

La nota es individual y la defensa puede incluir preguntas individuales:
cada miembro explica su WI y el proceso del equipo.

## Ficheros

| Fichero | Para qué |
|---|---|
| [guion-defensa.md](guion-defensa.md) | Estructura y tiempos de la defensa, **reparto de quién explica qué**, guion hablado, preguntas individuales probables y discrepancias a revisar con el equipo |
| [guion-demo.md](guion-demo.md) | Demo de 9:30 en seis tramos: orden de pantallas, rutas, frases clave, estado de cada funcionalidad y plan B |
| [checklist-demo.md](checklist-demo.md) | Preparación: entorno, `.env`, usuarios, datos, ficheros de la demo (CSV correcto e incorrecto, ZIP con fichero roto y ruta peligrosa), comprobaciones por miembro, fallos y registro del ensayo |
| [trazabilidad.md](trazabilidad.md) | Contenido de las diapositivas de trazabilidad: issue, rama, commit, CI, revisión, entrega y despliegue, con un caso real (#38) |

## Resumen del reparto (el acordado para el vídeo)

| # | Quién | Tramo | Tema |
|---|---|---|---|
| 1 | Juan María | 0:00 a 1:35 | Subir un dataset de fútbol y versionado menor |
| 2 | Manuel | 1:35 a 3:10 | Fakenodo y tendencias |
| 3 | Nicolás | 3:10 a 4:45 | Subir desde ZIP y GitHub |
| 4 | Alejandro | 4:45 a 6:20 | Versionado mayor |
| 5 | Roberto | 6:20 a 7:55 | Búsqueda avanzada |
| 6 | Juan Pozo | 7:55 a 9:30 | Contador de descargas y cierre |

Seis tramos de 1:35 suman 9:30. Para la defensa se propone añadir una
apertura de 1:00, un bloque de trazabilidad de 4:00 (cada miembro 0:40) y un
cierre de 0:30: 15:00 en total, más preguntas. La duración real de la defensa
no consta en el repositorio y hay que confirmarla con el tutor.

## Estado de #14

| Tarea o criterio de la issue | Estado |
|---|---|
| Guion de la demo sobre la versión de Render | Hecho en esta rama, con el plan B local (Fakenodo no existe en Render) |
| Diapositivas sobre trazabilidad | **Contenido** hecho en `trazabilidad.md`; falta montar el fichero de la presentación |
| Reparto del tiempo por miembro | Hecho (`guion-defensa.md`) |
| Ensayo con todo el equipo la semana anterior | **Pendiente.** La defensa es en cuatro días: se propone el 11/12 (técnico) y el 13/12 (completo y cronometrado) |
| Ensayo completo registrado en el diario | **Pendiente**; plantilla en el apartado 6 del checklist |
| Revisión de otro miembro registrada y CI en verde | **Pendiente** de revisión; no se integra hasta tenerla |

## Qué está listo y qué no (10/12/2026)

La demo se apoya en `trunk`, pero Render sirve hoy la **0.2.0** (`fc64fb2`).
Hasta que no se cierre la entrega 1.0.0 (#13), la frase «todo está integrado,
probado en el CI y desplegado en Render» no es cierta. Detalle por
funcionalidad en el apartado 1 del [guion de la demo](guion-demo.md).

Pendientes que afectan a la demo y se enseñan solo si están integrados a fecha
de la grabación: #36 (historial de versiones, aprobada y sin integrar) y #61
(aviso de subida parcial, con cambios solicitados). Cada tramo propone su plan
B. La #22 (descarga CSV y exportación a JSON) ya está en `trunk` (`92a9ba5`),
pero no en Render.

Las discrepancias entre el reparto acordado y el código (números de WI,
Fakenodo en Render, ZIP todo o nada, ranking solo por descargas, contador
único por navegador, ensayo con una semana de antelación) están en el apartado 7 del
[guion de la defensa](guion-defensa.md) para decidirlas con el equipo.

## Cómo se ha comprobado

- Rutas, botones, mensajes y límites, leídos en el código de `origin/trunk` y
  contrastados con las pruebas del repositorio.
- Estado de las issues y revisiones con `gh issue list --state all` y
  `gh issue view`; integración en `trunk` y en la 0.2.0 con `git`.
- Render, solo con peticiones `GET` públicas (`/health`, `/fakenodo/health`,
  `/api/v1/datasets/`): no se ha creado ni modificado ningún dato.
- Los CSV de la demo (con error y correctos) se validaron con
  `app/features/dataset/csv_validator.py`.
- **No se ha ejecutado la aplicación** ni los pasos de pantalla: hay que
  recorrerlos en el ensayo. En particular, los dos ZIP y la importación de
  GitHub, que se han deducido del código y de sus pruebas.
