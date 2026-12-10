# Guion de la defensa y reparto de quién explica qué (#14)

La defensa es el 14 o el 16 de diciembre de 2026. La nota es individual y la
defensa puede incluir preguntas individuales: cada miembro tiene que explicar
su WI, su código y el proceso del equipo (acta, sección 6, norma 6: quien
entrega sabe explicar todo lo que entrega, también lo generado con IA).

Este documento fija el orden de la defensa, el reparto y las preguntas
probables. La parte técnica de pantalla está en el
[guion de la demo](guion-demo.md), la preparación en el
[checklist](checklist-demo.md) y las diapositivas de trazabilidad en
[trazabilidad](trazabilidad.md).

## 1. Estructura y tiempos

El reparto del vídeo se usa tal cual como bloque de demo (9:30). No consta en
el repositorio cuánto dura la defensa de cada equipo: la estructura de abajo es
una **propuesta de 15:00 más preguntas**, a ajustar cuando el tutor confirme
el tiempo.

| Bloque | Quién | Duración | Acumulado |
|---|---|---|---|
| A. Apertura: qué es FutbolHub, qué se entrega (1.0.0), cómo está organizada la defensa | Juan Pozo | 1:00 | 1:00 |
| B. Demo, seis tramos de 1:35 (ver apartado 2) | Los seis | 9:30 | 10:30 |
| C. Del issue al despliegue (trazabilidad), seis intervenciones de 0:40 | Los seis | 4:00 | 14:30 |
| D. Cierre | Juan Pozo | 0:30 | 15:00 |
| E. Preguntas individuales | Todos | lo que indique el tutor | |

Comprobación de sumas: 6 x 1:35 = 9:30 (6 x 95 s = 570 s); 6 x 0:40 = 4:00;
1:00 + 9:30 + 4:00 + 0:30 = 15:00.

Si hay menos tiempo (de menos a más importante):

1. Bloque C a 0:20 por persona (2:00): una frase y una pantalla cada uno.
   Total 13:00.
2. Bloque A a 0:30. Total 12:30.
3. Demo con los recortes del apartado 2 del guion de la demo.
4. Si aun así no cabe, pedir al tutor que el bloque B sea el vídeo grabado y
   que el equipo defienda en directo solo C, D y las preguntas.

Si hay más tiempo, se amplía la demo en directo en Render (no el reparto) y se
deja más tiempo para preguntas.

## 2. Reparto de la demo (el acordado para el vídeo)

| # | Quién | Tramo | Qué se enseña | Frase clave |
|---|---|---|---|---|
| 1 | Juan María | 0:00 a 1:35 | Subir un dataset de fútbol y versionado menor (WI newdataset y versionado menor) | «Corregir metadatos no cambia el DOI: sube la versión menor y queda registrado quién cambió qué» |
| 2 | Manuel | 1:35 a 3:10 | Fakenodo y tendencias (WI fakenodo y tendencias) | «Fakenodo simula la API de Zenodo dentro de la app; cambiar a Zenodo real es una variable» |
| 3 | Nicolás | 3:10 a 4:45 | Subir desde ZIP y GitHub | «El ZIP está protegido frente a zip slip y zip bomb, y el usuario ve por qué se rechaza cada fichero» |
| 4 | Alejandro | 4:45 a 6:20 | Versionado mayor | «Ficheros nuevos implican DOI nuevo; el DOI de concepto agrupa todas las versiones» |
| 5 | Roberto | 6:20 a 7:55 | Búsqueda avanzada | «Las búsquedas se pueden compartir porque los filtros van en la URL» |
| 6 | Juan Pozo | 7:55 a 9:30 | Contador de descargas y cierre | «Las descargas se registran y se exponen por API; son los datos que usa el ranking de tendencias». Frase final: «Todo está integrado, probado en el CI y desplegado en Render» |

Frase de entrada de la demo (Juan María, 0:00): «FutbolHub es un repositorio de
datasets de resultados de fútbol con DOI».

Los números de WI de los títulos del reparto (#195, #211, #182, #196, #194,
#214, #178, #177) son los del repositorio de la asignatura, no issues de
FutbolHub. En voz alta y en pantalla se usan las issues del equipo (apartado 3).

## 3. Quién explica qué: WI, issues, código y proceso

Cada fila reúne lo que esa persona debe saber explicar en las preguntas
individuales. Las issues son las que tienen a esa persona como responsable o
asignada el 10/12/2026 (`gh issue list --assignee <usuario> --state all`).
«Sin integrar», «cambios solicitados», «en revisión» o «abierta» significa que
no está en `trunk`.

| Miembro | Rol transversal | WI de la demo | Issues del WI | Otras issues suyas | Código y ficheros que debe saber |
|---|---|---|---|---|---|
| Juan Pozo (@jjuanx) | Project Manager | Contador de descargas (WI 214); coordina newdataset | #43, #44 (#60, de Nicolás, arregló la API para fútbol) | #1 tablero, #15 dominio, #16 modelo `BaseDataset`, #22 descarga CSV y JSON, #37 editar metadatos, #50, #51, #57 (en revisión), #59 | `DSDownloadRecordService`, `DSStatsService`, `app/features/dataset/api.py`, `models.py`, `scripts/github/` |
| Juan María (@juanitomsp) | Responsable de incidencias | Versionado menor (WI 195); subida de datasets | #37, #38, #39 | #2 plantillas, #18, #24, #25, #26 a #29 | `update_metadata`, `_update_deposition`, `_record_changes`, `EditDataSetForm`, `MetadataChange`, `csv_validator.py` |
| Manuel (@Madunguin) | DevOps | Fakenodo (WI 177) y tendencias (WI 211) | #26 a #29, #45, #46 | #7 a #10 y #58 (CD y Render), #24, #38, #39, #56 (abierta) | `app/features/fakenodo/`, `app/features/zenodo/settings.py`, `trending.py`, `CD_render.yml`, `render.yaml`, `Dockerfile.render` |
| Nicolás (@Nicopm0905) | Responsable de calidad | ZIP y GitHub (WI 182) | #30, #31, #32 | #5 criterios de revisión, #6 y #53 y #47 (CI), #17, #18, #36 (aprobada, sin integrar), #60, #61 (cambios solicitados) | `save_temp_zip`, `_read_zip_csv_files`, `_is_unsafe_zip_path`, `github_import.py`, `CI_*.yml` |
| Alejandro (@alepm03) | Gestión de la configuración | Versionado mayor (WI 196) | #33, #34, #35, #36 (aprobada, sin integrar), #61 (cambios solicitados) | #4 CONTRIBUTING, #8, #12 y #13 (entregas), #20, #54, #57 | `versioning.py`, `storage.py`, `DSMetaData` (versión y concepto), `CONTRIBUTING.md` |
| Roberto (@RobertoRoloG) | Documentación | Búsqueda avanzada (WI 194) | #40, #41, #42 | #3 wiki y diario, #19 clasificación, #21 filtros de dominio, #55 pruebas de carga | `app/features/explore/`, `standings.py`, `docs/wiki/` |

Contribuciones compartidas que se aclaran en cuanto se pregunten: #17 y #18
(Nicolás y Juan Pozo, y Nicolás y Juan María), #24 (Manuel y Juan María),
#25 (Juan Pozo y Juan María), #36 y #61 (Alejandro y Nicolás).

## 4. Guion hablado de cada bloque

### A. Apertura (Juan Pozo, 1:00)

1. «Somos el equipo FutbolHub: un fork de UVLHub para otro tipo de dato, los
   resultados de fútbol en CSV, con DOI y con los principios de la Ciencia
   Abierta.» (Proyecto de EGC, 2026-27.)
2. «Esta es la versión 1.0.0, que está desplegada en Render.» Enseñar `/health`
   con el SHA de la 1.0.0 (solo si es cierto; si no, ver el apartado 6).
3. «Cada uno enseña un WI y luego explicamos juntos cómo lo hemos organizado, del issue al despliegue.»

### B. Demo (los seis, 9:30)

Ver el [guion de la demo](guion-demo.md). Cada miembro habla solo en su tramo y
dice su frase clave. El resto no interviene en el tramo ajeno; el que graba o
comparte pantalla no cambia de ventana sin avisar.

### C. Del issue al despliegue (los seis, 4:00)

Cada miembro explica la parte de la cadena que corresponde a su rol. Las
diapositivas y las pantallas de apoyo están en [trazabilidad](trazabilidad.md).

| Orden | Quién | Qué explica (0:40) | Pantalla |
|---|---|---|---|
| 1 | Juan Pozo | La issue y el tablero: plantilla, tabla «Seguimiento», etiquetas `tipo:`, `prioridad:` y `WI:`, hitos 0.1.0, 0.2.0 y 1.0.0, estados Pendiente, En progreso, En revisión y Hecho | Tablero `https://github.com/users/jjuanx/projects/2` e issue #38 |
| 2 | Alejandro | Ramas EGCFlow, Conventional Commits con `(#n)`, integración sin pull requests con `merge --no-ff`, etiqueta y release | Ramas, `git log` de #38, release 0.2.0 |
| 3 | Nicolás | El CI: commits, trazabilidad de la rama, lint, pytest con cobertura mínima del 93 %, Selenium; la revisión en la issue y `CI_issue_closed` | Pestaña Actions y revisión de #38 |
| 4 | Manuel | El CD: `CD_render.yml` exige los cuatro CI en verde para el mismo SHA de `main`, llama al hook de Render y comprueba `/health` con el SHA exacto | Ejecución de «Deploy on Render» y `/health` |
| 5 | Juan María | Las incidencias: plantilla, etiqueta `tipo: bug` y casos reales (#49, #59, #60, #61) | #59 y #60 |
| 6 | Roberto | El diario y las decisiones: wiki, actas, decisiones D-01 a D-13 y registro de incumplimientos | `docs/wiki/Home.md` o la wiki |

### D. Cierre (Juan Pozo, 0:30)

Tres ideas: qué hace FutbolHub (datasets de fútbol con DOI, versionado, ZIP y
GitHub, búsqueda, estadísticas); cómo se trabajó (cada cambio trazado de la
issue al despliegue); y qué queda abierto con honestidad (apartado «Qué está
listo y qué no» del [README](README.md) y diapositiva 10 de trazabilidad). Terminar con la frase final del tramo 6 si no se ha
dicho ya.

## 5. Preguntas individuales probables

Respuestas cortas para no quedarse en blanco. Para cada una hay que saber
abrir el código.

### Juan Pozo

- **¿Cuenta dos veces una descarga el mismo usuario?** No. Se registra una por
  (usuario o anónimo, dataset, cookie del navegador); `record_download` busca antes
  de crear. Por eso en la demo se usa una ventana de incógnito.
- **¿Qué devuelve `/api/v1/datasets/<id>/stats`?** Totales y desglose por mes de
  descargas y visitas únicas (`summarise_by_month`).
- **¿Qué descarga un dataset de fútbol?** «Descargar CSV» (ZIP con los CSV
  originales) y «Exportar JSON» (metadatos, partidos y clasificación, calculada
  por `StandingsService`) (#22). Las dos cuentan como descarga.
- **¿Por qué la API no crea ni borra datasets?** No tiene autenticación, así que
  es de solo lectura (#60).
- **¿Qué es `BaseDataset`?** La clase común (herencia en una sola tabla,
  `data_set`) de los datasets UVL y de fútbol (#16).
- **¿Cómo se organiza el equipo?** Tablero, hitos y reparto de #1; EGCFlow
  (#4); revisión sin pull requests con un revisor distinto del autor.

### Juan María

- **¿Qué pasa al editar un título?** `update_metadata` guarda los cambios,
  `_update_deposition` actualiza el depósito en Zenodo/Fakenodo (editar,
  actualizar, publicar) y sube la versión menor; el DOI no cambia. Se anota
  cada campo en `MetadataChange`.
- **¿Y si el depósito falla?** No se guarda nada y la ruta devuelve 502 con un
  mensaje genérico; en la edición el token no se escribe en los logs (revisión
  de #38). En la subida UVL queda un caso que sí lo registra, pedido en la
  revisión de #61 y pendiente de corregir.
- **¿Quién puede editar?** Solo el propietario (403 si no).
- **¿Qué valida el CSV?** Cabecera exacta, celdas vacías y tipos, goles no
  negativos, equipo distinto de sí mismo, un partido por equipo y jornada, sin
  duplicados y fechas dentro de la temporada.

### Manuel

- **¿Por qué Fakenodo es una feature de desarrollo?** Es un simulador que
  comparte el entorno Docker; vive en `features_dev` y no se activa en producción
  (#26). Guarda depósitos y ficheros en SQLite.
- **¿Cómo se cambia a Zenodo?** `ZENODO_API_URL` (y, para Zenodo real,
  `ZENODO_ACCESS_TOKEN` aparte). Sin la variable, en producción se usa Zenodo y
  fuera, el sandbox.
- **¿Cómo se calcula el ranking?** Ventana móvil de 7 o 30 días en UTC,
  descargas únicas, solo datasets con DOI, desempate por id (#45).
- **¿Cuándo se despliega en Render?** Solo al llevar un SHA a `main` con los
  cuatro CI (commits, lint, pytest y Selenium) en verde; después se espera que
  `/health` muestre ese SHA exacto (#9).
- **¿Qué falló en el despliegue de 0.2.0?** Faltaba el secreto
  `RENDER_DEPLOY_HOOK_URL` en GitHub; el CD abrió la incidencia #59 y se reejecutó
  en verde.

### Nicolás

- **¿Qué es zip slip y cómo se evita?** Una entrada con `..`, ruta absoluta,
  `C:` o `\` que saldría de la carpeta al extraer. `_is_unsafe_zip_path` la
  rechaza; además nunca se extrae por ruta: de cada CSV validado solo se escribe
  su nombre base en la carpeta temporal del usuario.
- **¿Y zip bomb?** Límites sobre lo que realmente se lee: 20 MB de ZIP, 100
  entradas, 10 MB por CSV y 50 MB descomprimidos.
- **¿Qué pasa si un CSV del ZIP está roto?** Se rechaza todo el ZIP; el informe
  marca cada fichero (importado, ignorado, rechazado o no importado) con su motivo.
- **¿Cómo evita la importación de GitHub el SSRF?** El host está fijo
  (`codeload.github.com` y `api.github.com`); el usuario solo elige propietario,
  repositorio, rama y carpeta, validados con expresiones regulares.
- **¿Qué pruebas y qué CI?** Cobertura mínima del 93 % en `CI_pytest.yml`,
  Selenium en el CI (#53), carga con Locust manual (#55).

### Alejandro

- **¿Cómo se modelan las versiones?** Cada versión mayor es una fila de
  dataset con su depósito, DOI y carpeta de ficheros (`v<N>/`); todas comparten
  el concepto (`concept_rec_id` y `dataset_concept_doi`). Hay una restricción
  única por (concepto, versión mayor).
- **¿Qué hace «New version»?** Valida los ficheros, abre `newversion` en
  Fakenodo, quita y sube los ficheros que cambian, publica y solo entonces guarda
  la fila y los ficheros; si algo falla se descarta el borrador.
- **¿Se puede versionar cualquier dataset?** No: el último de su concepto, de
  fútbol, publicado y del propietario.
- **¿Qué es el DOI de concepto?** El que agrupa todas las versiones; en #36 pasa
  a abrir la última.
- **¿Cómo se integra una rama?** Rama de tarea desde `trunk`, revisión en la
  issue, `git merge --no-ff` con el mensaje `chore: integrar <rama> en trunk (#n)`,
  rama borrada e issue cerrada con el commit (CONTRIBUTING, sección 10).

### Roberto

- **¿Cómo funciona la búsqueda por URL?** `GET /explore` lee los parámetros
  (`query`, `tags`, `author`, `date_from`, `date_to`, `competition`, `season`,
  `country`, `team`, `min_matches`, `max_matches`, `min_teams`, `max_teams`,
  `publication_type`, `sorting`); el navegador actualiza la URL con
  `history.replaceState` y la restaura al abrirla.
- **¿Se puede obtener JSON?** Sí, con `format=json` o la cabecera `Accept`.
- **¿Es sensible a tildes y mayúsculas?** No; la comparación las normaliza.
- **¿Cómo se calcula la clasificación?** `StandingsService` (#19) a partir de los
  CSV: 3 puntos por victoria y 1 por empate, con desempates por diferencia de
  goles, goles a favor y nombre (`standings.py`).
- **¿Qué hay en la wiki?** Actas, decisiones D-01 a D-13 e incumplimientos.

## 6. Qué decir si algo no está listo

| Si en la defensa... | Decir | Plan |
|---|---|---|
| Render sigue en 0.2.0 | «Render tiene la 0.2.0; la 1.0.0 está pendiente de #13» y no decir «todo está desplegado» | Enseñar `/health` con el SHA real y la release 0.2.0; demo en local |
| #36 sigue sin integrar | «El historial de versiones está aprobado y pendiente de integrar» | Enseñar los DOI antiguos abriendo su versión |
| #61 sigue sin integrar | No hace falta mencionarlo en la demo | Si preguntan, explicarlo |
| #57 y #56 abiertas | Decirlo con su estado | Enseñar el CI de `main` en verde |

## 7. Discrepancias a revisar con el equipo

Cosas del reparto o de la issue que **no casan con el código o con las issues**
a fecha 10/12/2026. No se han corregido en silencio: el guion usa lo que hace
el código y aquí se dejan para decidir.

1. **Números de WI.** El reparto cita #195, #211, #182, #196, #194, #214 (y
   #178, #177 en el acta). Son números del repositorio de la asignatura; las
   issues de FutbolHub son #1 a #61. Propuesta: hablar de «versionado menor»,
   «tendencias» y las issues propias (#37 a #39, #45 y #46...).
2. **Render no está en la 1.0.0.** `https://futbolhub.onrender.com/health` da
   `fc64fb2` (0.2.0). Faltan en Render #20, #22, #24, #31, #32, #34, #35, #43 a #46
   y #60. La frase final del tramo 6 solo es cierta cuando se cierre #13 y el
   SHA de `/health` sea el de la 1.0.0.
3. **Fakenodo no está en Render.** `features_prod` está vacío y
   `/fakenodo/health` da 404 en Render. El tramo 2 solo se puede hacer en local
   o en el vídeo. `render.yaml` tampoco define `ZENODO_API_URL` ni
   `ZENODO_ACCESS_TOKEN`: está sin verificar que Render publique datasets con
   DOI (afecta a los tramos 1 y 4). Es una decisión de DevOps y queda como
   comentario en #14, no se resuelve aquí.
4. **Base de datos de Render vacía y ficheros efímeros.** El entrypoint de
   Render no siembra datos y los ficheros subidos no sobreviven a un
   despliegue (plan gratuito): los datos de la demo se crean a mano después
   del último despliegue.
5. **Tramo 3, «importados y rechazados» en un ZIP.** Con un CSV roto o una ruta
   peligrosa se rechaza **todo** el ZIP (los válidos salen como «Not imported»).
   Los «Imported» solo se ven con un ZIP sin problemas. El guion usa dos ZIP.
6. **Tramo 2, «por descargas o visitas».** La portada ordena solo por descargas
   y solo permite elegir semana o mes; las visitas se muestran pero no se
   pueden elegir como orden (el servicio sí admite `views`). Y «sin token» vale
   solo para Fakenodo: con Zenodo real hace falta `ZENODO_ACCESS_TOKEN`.
7. **Tramo 1, el aviso y `v1.1`.** Tras guardar se vuelve a «My datasets» con
   «Dataset metadata updated.»; la versión `v1.1` y el historial están en la
   página del dataset. Los datasets sembrados no suben de versión (no tienen
   depósito): hay que usar el subido en directo.
8. **Tramo 4, «una jornada más».** Los CSV de ejemplo traen temporadas
   completas (ida y vuelta). Se propone subir la ida (jornadas 1 a 19) y
   añadir la vuelta (20 a 38) como v2.0. #36 está aprobada sin integrar y #61
   tiene cambios solicitados; #34 y #35 están en `trunk` pero no en la 0.2.0.
9. **Tramo 6, «descargar» y «/api/…».** El contador cuenta descargas únicas por
   navegador: ZIP y JSON seguidos suman una sola. «Descargar CSV» y «Exportar
   JSON» (#22) están en `trunk` pero no en la 0.2.0, así que Render muestra
   todavía «Download all». La ruta de la API es `/api/v1/datasets/<id>/stats`.
10. **Ensayo «la semana anterior».** Se pide en #14, pero hoy es 10/12 y la
    defensa es el 14/12 (o el 16/12): ya no hay semana. Propuesta: ensayo
    técnico el 11/12 y completo y cronometrado el 13/12.
11. **Diapositivas.** #14 pide diapositivas. Esta rama entrega el guion de las
    diapositivas y su contenido (`trazabilidad.md`), no el fichero de
    presentación montado.
12. **Duración de la defensa.** No consta en el repositorio. Los 15:00 son una
    propuesta.
