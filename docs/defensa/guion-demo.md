# Guion de la demo (#14)

Orden de pantallas, tiempos y frases de la demo de FutbolHub. Es la base del
vídeo de 9:30 y también de la demo en directo de la defensa. Las rutas, los
botones y los estados de este guion se han comprobado contra el código de
`trunk` y contra las issues el **10/12/2026**; el estado puede cambiar hasta
la entrega 1.0.0 (#13), así que cada tramo indica qué hay que reconfirmar.

La preparación de datos, usuarios y ficheros está en el
[checklist de la demo](checklist-demo.md). El reparto de quién explica qué, en
el [guion de la defensa](guion-defensa.md).

## 0. Dónde se hace la demo

La issue pide el guion «sobre la versión de Render». Antes de grabar o de
defender hay que confirmar tres cosas, porque de ellas depende qué tramos se
pueden enseñar en Render y cuáles hay que enseñar en local (**plan B**):

| Comprobación | Cómo | Estado el 10/12/2026 |
|---|---|---|
| Render sirve la 1.0.0 | `GET https://futbolhub.onrender.com/health` devuelve `{"commit": "<SHA>", "status": "ok"}`; el SHA debe ser el de la etiqueta `1.0.0` | Sirve `fc64fb2`, que es la **0.2.0**. La 1.0.0 (#13) no está hecha |
| Fakenodo disponible | `GET /fakenodo/health` debe dar 200 | **404**: `fakenodo` está en `features_dev` y `features_prod` está vacío (`pyproject.toml`), así que Render no tiene Fakenodo |
| Render puede publicar datasets con DOI | Subir un dataset de prueba y comprobar que sale en «My datasets» con DOI y no en «Unsynchronized datasets» | **Sin verificar.** `render.yaml` no define `ZENODO_API_URL` ni `ZENODO_ACCESS_TOKEN`; sin la primera, en producción el cliente apunta a `zenodo.org` (`app/features/zenodo/settings.py`). Hay que mirar el panel de Render |

Consecuencias para el guion:

- Los tramos 1, 4 y 6 (subir, versionar, descargar) funcionan en Render solo si
  la tercera comprobación sale bien. Si no, se hacen en local.
- El tramo 2 (Fakenodo) **solo se puede enseñar en local** (o en el vídeo
  grabado en local), nunca en Render.
- Los tramos 3 (ZIP y GitHub) y 5 (búsqueda) no dependen de Zenodo/Fakenodo y se
  pueden enseñar en Render: el ZIP y la importación de GitHub solo guardan
  ficheros temporales del usuario y la búsqueda solo lee datasets.
- La base de datos de Render está **vacía** (`GET /api/v1/datasets/` devuelve
  `{"items": []}` el 10/12) y el entrypoint de Render no ejecuta los seeders:
  los datos hay que crearlos a mano (checklist, apartado 2).

**Actualización del 11/12/2026 (#62, entrega 1.0.1):**
- Render arranca con fakenodo (`features_prod`) y `ZENODO_API_URL` apunta al
  propio servicio, así que lo que se sube recibe DOI y aparece en Explore. El
  tramo 2 y los tramos 1, 4 y 6 se pueden enseñar en Render.
- En cada arranque, Render siembra la base si faltan los usuarios de ejemplo y
  vuelve a copiar los ficheros de los datasets sembrados. Los usuarios
  `user1@example.com` y `user2@example.com` (contraseña `1234`) existen también
  en Render.
- El disco del plan gratuito se borra en cada despliegue y cada vez que el
  servicio se duerme: **lo que se sube en directo se pierde en el siguiente
  reinicio**. No se despliega nada antes de la defensa y el servicio se
  mantiene despierto (checklist, apartado 2.2).

Plan B general: entorno local con Docker (`docker/docker-compose.dev.yml`),
con Fakenodo, usuarios y datos sembrados (`rosemary db:seed`), en
`http://localhost`. Es el entorno del vídeo.

## 1. Estado de lo que se enseña (10/12/2026)

| Funcionalidad | Issues | En `trunk` | En 0.2.0 (lo que corre Render hoy) |
|---|---|---|---|
| Subir CSV de fútbol, validador con fila y motivo, formulario | #17, #18 | Sí | Sí |
| Página del dataset con clasificación y partidos | #19, #20 | Sí | #19 sí, **#20 no** |
| Editar metadatos, versión menor, registro de cambios | #37, #38, #39 | Sí | Sí |
| Sincronizar los CSV con Fakenodo (depósito, ficheros, DOI) | #24 | Sí | **No** |
| Fakenodo y `ZENODO_API_URL` | #26 a #29 | Sí (solo `features_dev`) | Sí (solo dev) |
| Subir ZIP con protección zip slip y zip bomb | #30 | Sí | Sí |
| Importar desde GitHub, informe de importados y rechazados | #31, #32 | Sí | **No** |
| Versionado mayor: modelo, ficheros por versión, nueva versión | #33, #34, #35 | Sí | #33 sí, **#34 y #35 no** |
| Historial de versiones y concept DOI que abre la última | #36 | Sí (`726d7d8`) | No |
| Aviso de subida parcial sin borrador huérfano | #61 | Sí (`ee7e6ab`, 10/12) | **No** |
| Búsqueda avanzada y filtros en la URL | #21, #40, #41, #42 | Sí | Sí |
| Contador de descargas y visitas, API de estadísticas | #43, #44, #60 | Sí | **No** |
| Ranking de tendencias y sección en la portada | #45, #46 | Sí | **No** |
| Descarga en CSV y exportación a JSON | #22 | Sí (`92a9ba5`, 10/12) | **No** |

Lo que esté en la columna `trunk` llegará a Render con la 1.0.0. Lo que esté
«sin integrar» o «cambios solicitados» se enseña **solo si está integrado a fecha de la
grabación**; en cada tramo se indica el plan B.

## 2. Cronograma (9:30)

Seis tramos de 1:35 (95 s) cada uno: 6 x 95 s = 570 s = **9:30**. Los
subtiempos de cada tramo también suman 95 s.

| # | Quién | Tramo | Contenido | Subtiempos (s) |
|---|---|---|---|---|
| 1 | Juan María | 0:00 a 1:35 | Subir un dataset y versión menor | 8 + 22 + 25 + 15 + 25 |
| 2 | Manuel | 1:35 a 3:10 | Fakenodo y tendencias | 35 + 20 + 33 + 7 |
| 3 | Nicolás | 3:10 a 4:45 | ZIP y GitHub | 40 + 15 + 30 + 10 |
| 4 | Alejandro | 4:45 a 6:20 | Versionado mayor | 10 + 15 + 40 + 20 + 10 |
| 5 | Roberto | 6:20 a 7:55 | Búsqueda avanzada | 10 + 30 + 25 + 20 + 10 |
| 6 | Juan Pozo | 7:55 a 9:30 | Contador de descargas y cierre | 25 + 30 + 15 + 25 |

Si algún tramo no cabe, qué recortar (de menos a más importante):

1. Tramo 3: el ZIP correcto (15 s) se cuenta de palabra; se enseña solo el ZIP
   con problemas.
2. Tramo 5: se enseñan los filtros de autor y fechas, no los de métricas.
3. Tramo 2: el `.env` (20 s) pasa a una captura fija de 5 s.
4. Tramo 6: se quita el enlace con tendencias (15 s) y se dice de palabra.
5. Tramo 4: la comprobación del DOI antiguo (20 s) se hace con la imagen
   del DOI anotado, sin navegar.

Se recorta dentro del tramo, nunca se mueven segundos de un miembro a otro: el
reparto acordado no cambia.

## 3. Tramo 1. Juan María (0:00 a 1:35): subir un dataset y versión menor

Funcionalidad: #17, #18 (subida y validador), #37, #38, #39 (editar,
versión menor y registro de cambios). Usuario: el de la demo, con sesión
iniciada. Pestaña inicial: portada.

| Tiempo | Pantalla | Qué se hace | Qué se dice |
|---|---|---|---|
| 0:00 a 0:08 | Portada `/` | Mostrar la portada con la sección «Trending datasets» | «FutbolHub es un repositorio de datasets de resultados de fútbol con DOI» |
| 0:08 a 0:30 | «Upload dataset» (`/dataset/upload`) | En «Dataset type» elegir «Football results (CSV)». Arrastrar `laliga_2024_25_ida_CON_ERROR.csv` al Dropzone | El validador dice la fila y el motivo: «Fila 2 (columna 'goles_local'): Los goles locales no pueden ser negativos (-1)» |
| 0:30 a 0:55 | Misma pantalla | Quitar el fichero roto, arrastrar `laliga_2024_25_ida.csv`. Rellenar título, descripción, competición (LaLiga), país (España), temporada (2024-25), número de equipos (20) y fuente. Marcar la casilla de acuerdo y pulsar «Upload dataset» | «Se comprueba cada fichero y todos juntos con la temporada» |
| 0:55 a 1:10 | Página del dataset (`/doi/<DOI>/`) | Señalar el DOI, el bloque «Season» con equipos y partidos (20 equipos, 190 partidos) y la insignia `v1.0` | «El DOI viene del depósito en Fakenodo y la versión es v1.0» |
| 1:10 a 1:35 | Botón «Edit metadata» (`/dataset/<id>/edit`) | Cambiar el título y pulsar «Save changes». Se redirige a «My datasets» con el aviso «Dataset metadata updated.». Volver a abrir el dataset: mismo DOI, insignia `v1.1` y tabla «Change history» (cuándo, quién, campo, antes y después) | **Frase clave:** «Corregir metadatos no cambia el DOI: sube la versión menor y queda registrado quién cambió qué» |

Notas:

- El número de equipos del formulario tiene que coincidir con el de los
  ficheros (20), o la subida se rechaza con «You declared N teams, but the
  files contain 20».
- Subir solo la **ida** (jornadas 1 a 19, 190 partidos) deja la vuelta para
  el tramo 4. Los 20 equipos juegan en la ida, así que el dato es válido.
- El aviso y el cambio a `v1.1` se ven en pantallas distintas: el aviso, en
  «My datasets»; la versión y el historial, en la página del dataset. No
  esperar verlo todo tras el guardado.
- La versión menor solo sube si el dataset tiene depósito y DOI (`_is_published`
  en `services.py`). Con los datasets sembrados por `rosemary db:seed`, que
  llevan un DOI de ejemplo `10.1234/...` pero no depósito, **no sube**: hay que
  usar el dataset subido en directo.
- Plan B si Render no publica con DOI (apartado 0): este tramo se hace en
  local. Si falla la subida en directo, usar un dataset subido antes del
  ensayo (checklist, apartado 2).

## 4. Tramo 2. Manuel (1:35 a 3:10): Fakenodo y tendencias

Funcionalidad: WI fakenodo (#26 a #29), sincronización (#24), tendencias
(#45, #46). **Solo en local o en el vídeo grabado en local.**

| Tiempo | Pantalla | Qué se hace | Qué se dice |
|---|---|---|---|
| 1:35 a 2:10 | Página del dataset del tramo 1, fila «Repository record» | Pulsar el enlace: abre `/fakenodo/api/deposit/depositions/<id>`. Señalar `files` (los CSV con tamaño y `checksum`), `doi` (`10.5072/fakenodo.<id>`) y `conceptdoi` (`10.5072/fakenodo.concept.<n>`) | «Fakenodo guarda el depósito: ficheros, DOI y DOI de concepto, como Zenodo» |
| 2:10 a 2:30 | Editor con `.env` (o `.env.docker.example`) | Mostrar `ZENODO_API_URL=http://127.0.0.1:5000/fakenodo/api/deposit/depositions` | «Con una variable se cambia entre Fakenodo y Zenodo. Fakenodo no necesita token» |
| 2:30 a 3:03 | Portada `/`, sección «Trending datasets» | Selector «Last 7 days» y «Last 30 days», pulsar «Apply». Señalar que cambia el orden. La URL lleva `?period=month` | «Ranking por descargas únicas de la semana o del mes» |
| 3:03 a 3:10 | Plano fijo en el JSON del depósito | Frase | **Frase clave:** «Fakenodo simula la API de Zenodo dentro de la app; cambiar a Zenodo real es una variable» |

Notas:

- «Sin token» solo vale para Fakenodo. Con Zenodo real hay que definir además
  `ZENODO_ACCESS_TOKEN` (`docs/fakenodo-config.md`). Decirlo con esa precisión
  si preguntan.
- El ranking de la portada **ordena por descargas**. El servicio admite
  también `metric="views"` (`TrendingService.rank`), pero la portada no tiene
  selector de métrica: las visitas solo se muestran. No decir «por descargas o
  por visitas» como si fueran dos opciones de la pantalla.
- Para que el ranking tenga datos hacen falta descargas en los últimos 7 o 30
  días. En local los siembra `DatasetActivitySeeder` (`rosemary db:seed`). Sin
  sembrar saldrá «No downloads recorded during this period.».
- Los enlaces del ranking solo cubren datasets con DOI.
- Plan B si falla el enlace del depósito: abrir directamente
  `http://localhost/fakenodo/health` (`{"service": "fakenodo", "status": "ok"}`)
  y la URL del depósito escrita a mano.

## 5. Tramo 3. Nicolás (3:10 a 4:45): subir desde ZIP y GitHub

Funcionalidad: #30 (ZIP), #31 (GitHub), #32 (informe). Pantalla: «Upload
dataset», tipo «Football results (CSV)», Dropzone de CSV.

| Tiempo | Pantalla | Qué se hace | Qué se dice |
|---|---|---|---|
| 3:10 a 3:50 | Dropzone | Arrastrar `zip_con_problemas.zip`. Aparece el bloque «Import report» con una tabla por fichero: `roto.csv` en **Rejected** («Not a valid results CSV: N error(s)», con fila y columna), `../evil.csv` en **Rejected** («Unsafe path: it would leave the folder (zip slip)»), `premier_league_2024_25.csv` en **Not imported** («Not imported: the ZIP is rejected as a whole») y `LEEME.txt` en **Skipped** | «El ZIP se acepta entero o no se acepta: un fichero malo rechaza el paquete, y el informe dice qué pasó con cada fichero y por qué» |
| 3:50 a 4:05 | Dropzone | Arrastrar `zip_correcto.zip`: `laliga_2024_25_ida.csv` y `laliga_2024_25_vuelta.csv` en **Imported**, `LEEME.txt` en **Skipped**. Los CSV quedan en la lista de ficheros | «Aquí sí: dos CSV importados y un fichero ignorado» |
| 4:05 a 4:35 | Bloque «Or import them from a public GitHub repository» | URL `https://github.com/jjuanx/FutbolHub`, rama `main`, carpeta `app/features/dataset/csv_examples`, pulsar «Import». Informe con los CSV del repositorio | «Se descarga el ZIP del repositorio desde un host fijo, `codeload.github.com`, y pasa por las mismas comprobaciones» |
| 4:35 a 4:45 | Informe en pantalla | Frase | **Frase clave:** «El ZIP está protegido frente a zip slip y zip bomb, y el usuario ve por qué se rechaza cada fichero» |

Notas:

- **Importados y rechazados en el mismo ZIP no existe**: si hay un fichero
  roto o una ruta peligrosa se rechaza todo el ZIP y los CSV válidos salen
  como «Not imported». Para enseñar «importados» hace falta el segundo ZIP.
  Está en «Discrepancias» (`guion-defensa.md`).
- Límites (para si preguntan): ZIP de 20 MB, 100 entradas, 10 MB por CSV y
  50 MB descomprimidos en total; en un repositorio de GitHub, ZIP de hasta
  50 MB y 10 000 entradas. Sin cifrado ni enlaces simbólicos.
- La importación de GitHub depende de la red y de GitHub (tiempo máximo de
  descarga: 40 s). Plan B: usar un ZIP del mismo contenido o grabar esa parte
  con antelación.
- #31 y #32 **no están en la 0.2.0**: en Render hoy no existe el bloque de
  GitHub ni el informe.

## 6. Tramo 4. Alejandro (4:45 a 6:20): versionado mayor

Funcionalidad: #33, #34, #35, #36 y #61
(integradas en `trunk`). Se continúa con el dataset de los tramos 1 y 2.

| Tiempo | Pantalla | Qué se hace | Qué se dice |
|---|---|---|---|
| 4:45 a 4:55 | Página del dataset (v1.1) | Señalar el DOI y el DOI de concepto anotados (tarjeta de apuntes) | «Esta es la versión 1; tiene la ida, jornadas 1 a 19» |
| 4:55 a 5:10 | Botón «New version» (`/dataset/<id>/new-version`) | En «CSV files to add or replace» elegir `laliga_2024_25_vuelta.csv`; sin marcar ficheros a quitar | «Con ficheros nuevos no se edita: se publica una versión nueva» |
| 5:10 a 5:50 | Publicar y redirección a la página nueva | Pulsar «Publish new version». Aviso «Version v2.0 published with a new DOI.». Señalar el DOI **nuevo**, el mismo DOI de concepto, la insignia `v2.0`, 20 equipos y 380 partidos | «Cada versión mayor es su propio dataset con su DOI; todas comparten el DOI de concepto» |
| 5:50 a 6:10 | Historial de versiones o DOI antiguo | En la página del dataset: lista de versiones («this one», «latest»), aviso en la v1.0 y el concept DOI que abre la última | «Los DOIs antiguos siguen funcionando: cada uno abre su versión» |
| 6:10 a 6:20 | Plano fijo en los dos DOI | Frase | **Frase clave:** «Ficheros nuevos implican DOI nuevo; el DOI de concepto agrupa todas las versiones» |

Notas:

- Solo se puede versionar el último dataset de un concepto, publicado, de
  fútbol y por su propietario; los datasets sembrados no tienen concepto (error
  409, «has to be published (with a DOI)»).
- Se publica en Fakenodo en este orden: `newversion`, quitar y subir los
  ficheros que cambian, publicar. Si algo falla se descarta el borrador y no
  se guarda nada en el hub.
- Si #196 no está terminado (decisión del reparto): enseñar solo lo integrado
  (modelo de versiones #33, almacenamiento por versión #34, publicar #35) y
  las entregas etiquetadas **0.1.0** (22/11/2026) y **0.2.0** (04/12/2026) en
  `https://github.com/jjuanx/FutbolHub/releases`.
- Desde #61, si Zenodo/Fakenodo falla al subir, «My datasets» avisa de la
  subida parcial y deja el dataset en «Unsynchronized datasets». No hace falta
  forzarlo en la demo; si ocurre en Render, es la señal de que no publica con
  DOI (apartado 0). #61 no está en la 0.2.0.

## 7. Tramo 5. Roberto (6:20 a 7:55): búsqueda avanzada

Funcionalidad: #21 (filtros de dominio), #40, #41 y #42 (búsqueda avanzada y
URL). Pantalla: `/explore`, sin sesión iniciada también vale.

| Tiempo | Pantalla | Qué se hace | Qué se dice |
|---|---|---|---|
| 6:20 a 6:30 | `/explore` | Mostrar el formulario y la lista de datasets con descargas y visitas | «Explore combina texto libre y filtros» |
| 6:30 a 7:00 | Filtros de dominio | Competición `LaLiga`, temporada `2024-25`, país `España`, equipo `Sevilla FC`. La lista se reduce y la URL cambia | «Competición, temporada, país y equipo» |
| 7:00 a 7:25 | Filtros avanzados | Autor (nombre, afiliación u ORCID), «Published from» y «Published to», etiquetas separadas por comas y mínimo o máximo de partidos y de equipos | «Autor, fechas, etiquetas y métricas del dataset» |
| 7:25 a 7:45 | Barra de direcciones | Copiar la URL (`/explore?competition=LaLiga&season=2024-25&country=Espa%C3%B1a&team=Sevilla+FC`) y abrirla en otra pestaña con los mismos resultados | «El enlace lleva los filtros» |
| 7:45 a 7:55 | Pestaña nueva | Frase | **Frase clave:** «Las búsquedas se pueden compartir porque los filtros van en la URL» |

Notas:

- Los «métricas» del filtro son el número de partidos y de equipos del
  dataset (`min_matches`, `max_matches`, `min_teams`, `max_teams`), no las
  descargas.
- Extra si sobra tiempo: añadir `&format=json` a la URL devuelve el JSON de los
  datasets que cumplen los filtros (`GET /explore`).
- Referencia de parámetros: `docs/wiki/Busqueda-Avanzada-y-Filtros.md`.
- Lo que el filtro `team=Sevilla FC` encuentre depende de los datos: el LaLiga
  2024-25 de los ejemplos incluye al Sevilla FC. Comprobar el nombre exacto
  con el CSV (checklist).

## 8. Tramo 6. Juan Pozo (7:55 a 9:30): contador de descargas y cierre

Funcionalidad: #43 (contadores), #44 (API de estadísticas), #60 (API para
datasets de fútbol) y #22 (descarga en CSV y exportación a JSON). Cierre del
proceso: CI y Render.

| Tiempo | Pantalla | Qué se hace | Qué se dice |
|---|---|---|---|
| 7:55 a 8:20 | Página del dataset en una **ventana de incógnito** (o un navegador distinto del usado hasta ahora) | Anotar «N downloads · M views», pulsar «Descargar CSV», recargar: N+1. Señalar al lado el botón «Exportar JSON» | «El contador cuenta descargas únicas por navegador» |
| 8:20 a 8:50 | Pestaña nueva | Abrir `/api/v1/datasets/<id>/stats`: `{"downloads": {"total": N, "by_month": {"2026-12": N}}, "views": {...}}`. Abrir también `/api/v1/datasets/<id>` y `/api/v1/datasets/` | «La API es de solo lectura (#60) y expone descargas y visitas por mes» |
| 8:50 a 9:05 | Portada `/` | Recargar «Trending datasets»: el dataset sube con las descargas nuevas (si está dentro de la ventana) | **Frase clave:** «Las descargas se registran y se exponen por API; son los datos que usa el ranking de tendencias» |
| 9:05 a 9:30 | `GET /health` y la release 1.0.0 | Mostrar `{"commit": "<SHA>", "status": "ok"}` con el SHA de la etiqueta `1.0.0`. Mostrar el CI en verde de `main` y la release | **Frase final:** «Todo está integrado, probado en el CI y desplegado en Render» |

Notas:

- La deduplicación es por (usuario o anónimo, dataset, cookie): descargar dos
  veces en el mismo navegador **no** sube el contador. Por eso la ventana de
  incógnito. Con el mismo navegador el contador no se mueve y parece un fallo.
- En un dataset de fútbol (#22), «Descargar CSV» baja un **ZIP**
  `dataset_<id>.zip` con los CSV originales y «Exportar JSON»
  (`/dataset/download/<id>/json`) baja metadatos, partidos y clasificación
  ([formato](../exportacion-csv-json.md)). Las dos cuentan como descarga del
  dataset, y desde el mismo navegador **cuentan una sola vez**: pulsar el JSON
  después del CSV no sube el contador. Los datasets UVL siguen teniendo
  «Download all».
- Cada fichero tiene además su botón «CSV» (`/file/download/<id>`), que usa
  el contador de ficheros, no el del dataset: no usarlo para esta prueba.
- #22 **no está en la 0.2.0**: en Render sigue «Download all» hasta que se
  despliegue la 1.0.0.
- La frase final solo es cierta si `/health` muestra el SHA de la 1.0.0 y los
  cuatro CI de `main` están en verde. Con la 0.2.0 en Render **no** se puede
  decir «todo está integrado»: faltan #20, #22, #24, #31, #32, #34, #35, #43
  a #46 y #60, que están en `trunk`.
- Plan B si `/health` o Render no responden (el plan gratuito se duerme tras
  un rato sin tráfico y la primera carga tarda): enseñar en su lugar la
  captura de `/health`, la release y las ejecuciones de Actions anotadas en
  el checklist.

## 9. Rutas verificadas

| Qué | Ruta | Verificado en |
|---|---|---|
| Portada, tendencias | `/`, `/?period=week` o `month` | `app/features/public/routes.py` |
| Salud y SHA desplegado | `/health` | `app/features/public/routes.py`, consulta pública a Render el 10/12 |
| Subir dataset | `/dataset/upload` | `app/features/dataset/routes.py` |
| Subir fichero o ZIP | `POST /dataset/file/upload` | ídem |
| Importar de GitHub | `POST /dataset/file/github` (`url`, `branch`, `folder`) | ídem |
| Mis datasets | `/dataset/list` | ídem |
| Dataset por DOI | `/doi/<doi>/` | ídem |
| Editar metadatos | `/dataset/<id>/edit` | ídem |
| Versión nueva | `/dataset/<id>/new-version` | ídem |
| Descargar CSV (ZIP) | `/dataset/download/<id>` | ídem |
| Exportar JSON (solo fútbol) | `/dataset/download/<id>/json` | ídem, `docs/exportacion-csv-json.md` |
| Explorar | `/explore` (filtros en la query string, `format=json`) | `app/features/explore/routes.py` |
| API de datasets | `/api/v1/datasets/`, `/api/v1/datasets/<id>` | `app/features/dataset/api.py` |
| API de estadísticas | `/api/v1/datasets/<id>/stats` | ídem |
| Fakenodo (solo dev) | `/fakenodo/health`, `/fakenodo/api/deposit/depositions[/<id>]` | `app/features/fakenodo/routes.py` |

Todas las rutas de la API van bajo `/api/v1/`, no bajo un `/api/` suelto.
