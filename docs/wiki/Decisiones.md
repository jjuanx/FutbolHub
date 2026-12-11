# Decisiones del Equipo — FutbolHub

### 11/12/2026 — Fakenodo y datos de ejemplo en Render para la defensa (#62)

- **Decisión:** Render carga Fakenodo (`features_prod`) y, si no se define
  `ZENODO_API_URL`, la apunta al propio contenedor. Así lo que se sube en
  Render recibe DOI y aparece en Explore. En cada arranque se siembra la base
  si faltan los usuarios de ejemplo y se vuelven a copiar los ficheros de los
  datasets sembrados. Gunicorn arranca con hilos para que la subida pueda
  llamar a Fakenodo en el mismo servidor. **Corrige** la decisión de #29
  («producción no carga el simulador»).
- **Motivo:** en Render no había ningún dataset visible: la base no se
  sembraba, el disco del plan gratuito se borra en cada despliegue o reinicio
  y, sin Zenodo, lo subido se quedaba sin DOI.
- **Consecuencias:** lo subido en directo se pierde en el siguiente reinicio, y
  el almacén de Fakenodo también. En producción existen `user1@example.com` y
  `user2@example.com` con contraseña `1234`. Fakenodo queda abierto y sin
  autenticación en producción: cualquiera puede crear depósitos y subir
  ficheros al disco de Render. Se acepta para la defensa. Un disco persistente
  (plan de pago de Render) quitaría la primera limitación; se descarta por
  coste.

### 10/12/2026 — Propuesta de TLS verificado por entorno (#52)

- Se prepara `MARIADB_TLS_MODE=verify_identity` para coordinar PyMySQL y el
  cliente CLI de las imágenes. Exige CA confiable, nombre correcto y TLS;
  PyMySQL 1.1.1 rechaza la ausencia de SSL antes de enviar autenticación.
- El modo predeterminado conserva el desarrollo local sin TLS. No se
  modifican automáticamente las variables ni el despliegue de Render.
- Validación local: 20 casos TLS; suite sin Selenium 1116 correctas y
  cobertura 97,35 %. Imagen Render con migraciones `004` y salud HTTP 200
  sobre una base de ensayo cifrada. No se usan coordenadas de producción.
- Pendientes: sesión autenticada de filess.io, revisión, CI y activación
  coordinada en producción. La versión real aportada por Manuel (11.6.2)
  no se confunde con la 10.7.4 del ensayo. Véase [TLS](../database-tls.md).

### 04/12/2026 — Propuesta de CI obligatorio y protección de ramas (#56)

- El CD exigirá Commits, Lint, Pytest y Selenium para el mismo SHA de main;
  si Selenium falta o no está verde, no se envía el hook.
- Configuración propuesta para trunk/main: cuatro checks de GitHub Actions,
  también para administradores, sin force-push ni borrado; revisión en issues
  y merges de EGCFlow conservados. Se prueba el SHA de merge antes de publicarlo.
- **Estado:** código y JSON preparados, 52 tests de scripts correctos.
  Juan aprueba `51bbe5f` el 09/12. Se incorpora `trunk` (`09dcd86`),
  con #53 y #54 ya integradas; se conserva en CONTRIBUTING tanto la
  cobertura de #54 como la política de #56. Pendiente del CI de esta
  combinación antes de integrar, y de aplicación/ensayo remoto por Juan como
  administrador. La cuenta actual no tiene ese permiso. Véase la
  [política y procedimiento](../proteger-ramas.md).

### 04/12/2026 — Propuesta de sección de tendencias en portada (#46)

- Se utiliza el servicio de #45 para mostrar los cinco datasets con más
  descargas únicas en 7/30 días, con título, autor y ambas métricas del periodo.
- Selector GET, enlaces relativos, texto escapado y mensaje sin descargas.
  Las pruebas anteriores se limitan a la sección que verifican.
- **Estado:** #45 aprobada e integrada en `e1c70e3` el 08/12/2026.
  Esta rama incorpora esa integración, el workflow Selenium de #53
  y la retirada del CD de #58 (`1e28944`).
  Validación inicial: 18 casos sin Selenium y 1 e2e en Chrome local.
  Tras #58 son 20 casos sin Selenium (17 HTTP y 3 de servicio).
  Juan aprueba #46 sobre `401c4f3` el 09/12/2026. Se incorpora `trunk`
  con #10 (`7c6e2d2`), sin conflictos; pendiente del CI de la combinación
  antes de integrar.
  Véase la [guía de la portada](../portada-tendencias.md).

### 04/12/2026 — Retirada completa del CD heredado (#58)

- Se retiran la feature de despliegue, su imagen/Compose, scripts exclusivos
  y token. Los Compose alternativos pasan a construcción local manual sin
  Watchtower; Render continúa siendo la plataforma de producción del equipo.
- Se mantiene intacta la migración histórica `001` y su tabla residual inerte,
  sin modelo ni endpoint. Se conservan el SDK/socket Docker para Rosemary y
  los registros históricos de #7, identificados como tales.
- **Estado:** aprobada por Juan María el 08/12/2026 sobre `e720f15`.
  Actualizada con `trunk` (`e1c70e3`); conflictos de documentación resueltos
  conservando la entrega 0.2.0 y el ranking. Pendiente del CI de la
  combinación antes de integrar. Véase la
  [decisión detallada](../decisiones/2026-12-04-retirada-cd-heredado.md).

### 04/12/2026 — Ranking de datasets en tendencia (#45; aprobado el 08/12)

- **Decisión de Manuel, aprobada por Juan María el 08/12/2026:** ordenar datasets publicados de ambos tipos por
  descargas o visitas registradas en ventanas móviles de 7/30 días UTC,
  límites inclusivos y desempate por id ascendente. Se mantiene la semántica
  de registros únicos usada por #43/#44, con ambas métricas en cada resultado.
- Las métricas se agregan en SQL por separado antes de unirlas. Metadatos y
  autores se precargan para la portada de #46. Se usan módulos separados para
  facilitar la integración de #43 y #44.
- **Validación:** 30 pruebas locales y 100 % de cobertura del código nuevo.
  Revisión favorable sobre `dd8c113`; actualizada con `trunk` (`32c3aef`)
  el 08/12/2026, sin conflictos y pendiente del CI de la combinación antes
  de integrar. Véase la
  [interfaz y criterios del ranking](../ranking-tendencias.md).

### 29/11/2026 — Conexión configurable del hub con Fakenodo (#29)

- **Propuesta de Manuel:** resolver cliente y enlaces de registro desde
  `ZENODO_API_URL`. Los ejemplos de desarrollo y el CI apuntan a Fakenodo;
  producción conserva su valor por defecto y no carga el simulador.
- **Validación:** subida completa del hub con HTTP local real y sin token,
  persistencia del DOI y concepto, y enlace local del dataset.
- **Estado:** aprobada por Juan María el 04/12/2026 sobre `86c8615`, con
  CI completo en verde. Integrada en `trunk` el mismo día, conservando
  CSV/ZIP, rebranding, edición de metadatos y CD. Desbloquea la sincronización
  de fútbol de #24. Véase la [guía de configuración](../fakenodo-config.md).

### 03/12/2026 — Propuesta de despliegue continuo (#9)

- `workflow_run` escucha los tres CI de `main`; se exige su éxito para el
  mismo SHA antes de enviar el hook con `ref` fijado a ese commit.
- Se evitan duplicados con concurrencia y GitHub Deployments. `/health`
  comprueba SQL y `RENDER_GIT_COMMIT`; una versión antigua con HTTP 200 no
  confirma el despliegue nuevo. Los fallos abren una incidencia de prioridad alta.
- **Estado:** revisión de Juan María sobre `695398a`; marker de integración
  corregido en `fe20a51`, con CI completo en verde. Integración en `trunk`
  el 03/12/2026, conservando el rebranding de #25 y los cambios de #37.
  Pendiente la entrega 0.2.0 a `main` para validar el despliegue real. Véase la
  [guía de despliegue continuo](../despliegue-continuo.md).

### 02/12/2026 — Correcciones de la revisión de Render (#8)

- Se retiran el host y puerto del documento público de evidencias.
- Manuel confirma el despliegue Live de `main` en `9ba167f`, Auto-Deploy Off
  y Health Check Path `/` guardados y que su compañero guardó el secreto del
  deploy hook para #9. No se publica su valor.
- `SELECT VERSION()` autenticado informa 11.6.2, distinto del acuerdo de
  #51. El seguimiento TLS y esa diferencia se registran en
  [#52](https://github.com/jjuanx/FutbolHub/issues/52), sin cambiar producción.
- Corrección de la revisión de Alejandro del 01/12/2026 registrada en la
  issue. CI completo verde de `18597ed` e integración publicada en `trunk`
  el 03/12/2026 (`4171cb5`, actualizada en `8066ba4`). Detalles en la
  [evidencia de Render](../evidencias/render-2026-11-30.md).

### 29/11/2026 — Propuesta de versionado de Fakenodo (#28)

- **Propuesta de Manuel:** separar edición pendiente de metadatos y nuevas
  versiones de archivos. Publicar metadatos conserva el DOI; publicar archivos
  distintos crea un DOI por registro, agrupado mediante `conceptrecid` y
  `conceptdoi`. Los archivos de las versiones anteriores no se sobrescriben.
- **Compatibilidad:** actualización automática del SQLite de #27 y un único
  borrador por concepto. No se cambia MariaDB ni la configuración de producción.
- **Estado:** aprobada por Alejandro el 01/12/2026 e integrada en `trunk`
  el 02/12/2026, con 530 pruebas locales y CI completo en verde en `984e454`.
  Se documentan las observaciones
  no bloqueantes sobre limpieza del almacén y `latest_draft`. Véase
  [el contrato y las pruebas](../fakenodo-versiones.md).

### 29/11/2026 — Almacenamiento local de Fakenodo (#27)

- **Propuesta de Manuel:** almacenar depósitos y bytes de archivos en SQLite
  bajo `uploads/fakenodo/`, sin dependencias adicionales ni cambios en MariaDB.
  Permite conservar los datos al reiniciar el contenedor de desarrollo y
  aislar las pruebas con archivos temporales. Los DOIs son ficticios.
- **Alcance:** feature solo de desarrollo/pruebas, sin autenticación ni
  registro externo de DOIs. Versionado y conexión del hub quedan en #28/#29.
- **Revisión:** aprobada por Juan María en la
  [issue #27](https://github.com/jjuanx/FutbolHub/issues/27#issuecomment-7275918566).
  Rama actualizada con `trunk`, incluidas #15, #23 y #51; se añade la prueba
  de la ruta SQLite por defecto indicada en la revisión. CI completo en verde
  en `cc7f5d7`; integrada en `trunk` el 30/11/2026. Detalles en la
  [documentación de la API](../fakenodo-api.md).

### 29/11/2026 — Propuesta de implementación de Fakenodo (#26)

- **Propuesta de Manuel:** implementar Fakenodo como feature de Flask solo en
  `features_dev`, reutilizando Docker y las pruebas del proyecto sin un
  contenedor adicional. La API vive bajo `/fakenodo`; el esqueleto expone
  `/fakenodo/health`. Los endpoints de depósitos se desarrollan en la #27.
- **Estado:** arranque en Docker y endpoint por nginx verificados el
  29/11/2026; prueba de integración y estilo correctos. Revisión aprobada por
  Juan María y CI de la rama en verde, según su
  [comentario en la #26](https://github.com/jjuanx/FutbolHub/issues/26#issuecomment-7258031139).
  Integrado en `trunk` el 29/11/2026. Véase la
  [guía y evidencia de Fakenodo](../fakenodo.md).

Esta página recoge de forma cronológica todas las decisiones técnicas, arquitectónicas y organizativas adoptadas por el equipo junto con su justificación (Acta Fundacional, sección 4).

---

### 08/11/2026 — Definición del dominio: datasets CSV de resultados de fútbol (WI-newdataset)
- **Decisión:** Sustituir los modelos de características UVL de UVLHub por **datasets CSV de resultados de partidos de fútbol** (`jornada,fecha,local,visitante,goles_local,goles_visitante` en UTF-8), añadiendo metadatos específicos del dominio (competición, país, temporada, número de equipos y fuente), validación por fila y motivo, cálculo automático de clasificación y estadísticas por equipo, exportación a JSON y filtros en Explore.
- **Motivo:** Permite conservar toda la arquitectura del hub (subida, validación, exploración, publicación con DOI y descarga) aplicándola a un dominio rico en reglas de negocio verificables con particiones de equivalencia y valores límite (goles negativos, fechas límite de temporada, equipos duplicados en una misma jornada).
- **Corregida el 27/11/2026:** UVL no se sustituye, se mantiene como tipo de dataset junto al de fútbol (ver la decisión del 27/11/2026, #15).

---

### 08/11/2026 — Reparto de roles transversales del equipo
- **Decisión:** Asignar un rol transversal a cada miembro además de su WI de desarrollo:
  - **Project Manager (PM):** Juan Pozo García (`@jjuanx`)
  - **Responsable de calidad (QA):** Nicolás Pérez Martín (`@Nicopm0905`)
  - **Responsable de despliegue (DevOps):** Manuel Duarte Álvarez (`@Madunguin`)
  - **Responsable de gestión de la configuración:** Alejandro Pichardo Martínez (`@alepm03`)
  - **Responsable de documentación:** Roberto Rolo Guinot (`@RobertoRoloG`)
  - **Responsable de incidencias:** Juan María Sánchez Madroñal (`@Juanitomsp`)
- **Motivo:** El reparto sigue el perfil con el que se formó el equipo (test SuperPOP): Juan (perfil PM) asume la gestión y coordinación con el tutor; Manuel (perfil DevOps) asume CI/CD y entornos; y los cuatro perfiles Dev se reparten configuración, calidad, documentación e incidencias de forma que cada uno vigila un aspecto distinto del trabajo de los demás.

---

### 08/11/2026 — Selección y asignación de Work Items (WIs)
- **Decisión:** Abordar los dos WIs comunes (`WI-newdataset #178` entre todo el equipo coordinado por Juan, y `WI-fakenodo #177` liderado por Manuel) junto con seis WIs específicos:
  - `#182 Subir desde GitHub / ZIP` (Alta — **Nicolás**)
  - `#196 Versionado mayor` (Alta — **Alejandro**)
  - `#195 Versionado menor` (Media — **Juan María**)
  - `#194 Búsqueda avanzada` (Media — **Roberto**)
  - `#214 Contador de descargas` (Baja — **Juan**)
  - `#211 Datasets en tendencia` (Baja — **Manuel**)
- **Motivo:** Forman bloques funcionales coherentes para un hub de temporadas de fútbol y evitan dependencias en cadena con comunidades (`#189`, `#210`) o extensiones adicionales de versionado (`#197`, `#198`). Quienes comparten modelos trabajan en parejas coordinadas (`#196` + `#195`, `#214` + `#211`), mientras que `#194` (Roberto) puede avanzar desde el primer día sobre Explore mientras mantiene el diario y la documentación.

---

### 08/11/2026 — Plataforma de despliegue continuo: Render + MariaDB en filess.io
- **Decisión:** Desplegar la versión de producción en **Render** usando `docker/images/Dockerfile.render` y una base de datos MariaDB 12 externa en **filess.io**, desactivando el *auto-deploy* de Render para desplegar únicamente desde GitHub Actions (`CD_render.yml`) cuando los tres workflows de CI (`CI_commits.yml`, `CI_lint.yml`, `CI_pytest.yml`) terminen en verde sobre `main`.
- **Motivo:** Render no requiere mantener un servidor propio, ofrece un plan gratuito suficiente para el proyecto y el repositorio ya cuenta con `Dockerfile.render` preparado. Condicionar el deploy hook al CI garantiza que nunca se publique en producción código que no haya superado las pruebas.
- **Corregida (29/11/2026):** la base de datos es MariaDB 10.7.4 y no la 12, porque filess.io no ofrece la 12. Ver [MariaDB 10.7.4 en lugar de MariaDB 12](#29112026--mariadb-1074-en-lugar-de-mariadb-12-corrige-el-acta-8) (D-10, issue #51).

---

### 20/11/2026 — Primer reparto de tareas
- **Decisión:** el trabajo se divide en 46 issues de 1 a 3 días, cada una con responsable, revisor sugerido, estimación, dependencias y rama de tarea, siguiendo la sección 7 del acta.
- **Etiquetas:** `tipo:` (feature, bug, refactor, docs, ci), `prioridad:` (alta, media, baja) y `WI:` (WI de origen o `organización`).
- **Hitos:** 0.1.0 para el seguimiento del 23 nov (gestión del código e incidencias: 9 issues), 0.2.0 para el del 30 nov (pruebas y CI/CD: 13 issues) y 1.0.0 para la defensa (24 issues).
- **Reparto:** cada miembro lleva las issues de su WI y de su rol transversal; el WI-newdataset se reparte entre todos (modelo: Juan; validador: Nicolás; subida y sincronización: Juan María; clasificación y filtros: Roberto; página del dataset: Alejandro).
- **Temas abiertos para el tutor (#15):** si UVL debe seguir funcionando, la dificultad de #195 (high en uvlhub, M en el acta) y si se usa un CSV por temporada o por jornada.

---

### 21/11/2026 — Retirada del despliegue heredado del fork
- **Decisión:** Eliminar los workflows heredados `CD_webhook.yml` y `CD_dockerhub.yml` y retirar la feature `webhook` de `features_prod` en `pyproject.toml` (manteniéndola en `features_dev` para conservar sus pruebas en desarrollo y CI).
- **Motivo:** La sección 8 del Acta Fundacional establece Render como plataforma de producción; retirar los flujos heredados evita ejecuciones fallidas hacia servidores propios o Docker Hub ajenos al despliegue acordado (ver registro detallado en [`docs/decisiones/2026-11-21-despliegue-render.md`](https://github.com/jjuanx/FutbolHub/blob/trunk/docs/decisiones/2026-11-21-despliegue-render.md), issue #7).

---

### 22/11/2026 — Entrega 0.1.0
- **Decisión:** Llevar `trunk` a `main` (94fe910), etiquetar `0.1.0` y publicar la [release 0.1.0](https://github.com/jjuanx/FutbolHub/releases/tag/0.1.0) para el seguimiento del 23 de noviembre. Incluye #1, #2, #3, #4, #5, #6, #7, #47 y #17 (esta última del hito 0.2.0, ya terminada). CI de `main` en verde (Commits, Lint y Pytest).
- **Quién:** la hace el PM porque Alejandro, responsable de la #11, no podía hacerla ese día. Por el mismo motivo de plazo, el PM integró en `trunk` las issues #3, #6 y #47 tras su visto bueno, en lugar de sus autores; consta en cada issue.
- **Pendiente:** comprobar en `main` que una issue cerrada sin revisión aprobada se reabre (#47), y el despliegue continuo en Render (#8, #9) para la entrega 0.2.0.

---

### 27/11/2026 — Decisiones de dominio con el tutor (#15)
- **UVL se mantiene como tipo de dataset.** FutbolHub tendrá dos tipos: UVL, tal como funciona hoy, y resultados de fútbol (CSV). Corrige la decisión del 08/11/2026, que hablaba de sustituir UVL.
  - **Motivo:** el WI-newdataset (#178) pide que UVL siga funcionando como uno de los tipos, y el tutor lo confirmó por correo el 27/11/2026: «hay que mantener los modelos UVL como uno de los tipos, además de añadir vuestro nuevo tipo de datos de fútbol».
- **#195 (versionado menor) sigue en el reparto y se intenta completo**, aunque en uvlhub figure como dificultad *high* y en el acta como M. Si hace falta, se puede recortar algún aspecto para dejarlo en *medium*, registrándolo aquí con su motivo.
  - **Motivo:** el tutor indicó que no hace falta cambiar de WI y animó a intentarlo tal como está. Juan María sigue como responsable de #37, #38 y #39.
- **Cada dataset (una temporada) admite uno o varios CSV** con el mismo formato (`jornada,fecha,local,visitante,goles_local,goles_visitante`), sin imponer un fichero por jornada. Se valida cada fichero y también el conjunto del dataset (partidos duplicados y equipo dos veces en la misma jornada entre ficheros). Los metadatos van en el dataset, no en cada fichero.
  - **Motivo:** la jornada ya va en cada fila, así que el reparto entre ficheros no aporta información. Así se evitan los ~38 subformularios de metadatos que pediría un fichero por jornada, y #182 (ZIP/GitHub), #196 (nueva versión) y #19 (clasificación) siguen funcionando igual. El tutor no puso pegas. Se adopta salvo que alguien se oponga en la #15 antes del 29/11/2026 (análisis completo en la #15).
- **Impacto:** #16 (base común con los dos tipos, sin retirar UVL), #18 (elegir tipo al subir; en fútbol, un formulario de metadatos por dataset y validación entre ficheros reutilizando el validador de #17) y #23 (los ejemplos de fútbol se añaden, `uvl_examples/` se queda).

---

### 29/11/2026 — MariaDB 10.7.4 en lugar de MariaDB 12 (corrige el acta, §8)
- **Decisión:** Usar **MariaDB 10.7.4** en Docker, CI, los compose de producción y la base de datos de filess.io, en lugar de la 12 que fija el acta. Vagrant se queda en la 10.11 que instala Ubuntu 24.04, como excepción.
- **Motivo:** filess.io no permite crear la base de datos con MariaDB 12; la versión que ofrece es la 10.7.4. Se cambian todos los entornos, y no solo producción, para que el CI pruebe contra la misma versión que se despliega. Vagrant ya no usaba la 12 y no participa en el CI ni en el despliegue.
- **Consecuencia:** el cliente `mariadb` 11.8 de las imágenes de la app exige TLS y el servidor 10.7.4 no lo ofrece, lo que rompía `wait-for-db.sh`, `init-testing-db.sh`, los entrypoints y `rosemary db:console` (el CI no lo detectaba porque la app usa PyMySQL). Se resuelve con `docker/mariadb/client.cnf` (`skip-ssl`). No empeora la seguridad, porque la app ya conecta sin TLS.
- **Riesgos asumidos:** la 10.7 no tiene soporte desde febrero de 2023, y la conexión con filess.io sigue sin cifrar, como antes de este cambio. Ver registro detallado en [`docs/decisiones/2026-11-29-mariadb-10-7-4.md`](https://github.com/jjuanx/FutbolHub/blob/trunk/docs/decisiones/2026-11-29-mariadb-10-7-4.md), issue #51.

---

### 29/11/2026 — Cambios solicitados en una revisión: se corrigen sin otra revisión (#50)
- **Decisión:** cuando una revisión termina en **❌ Cambios solicitados**, el responsable corrige en la misma rama y responde en la issue con un comentario **`## Cambios aplicados`** que contesta cada punto y cita el commit. Con eso la issue se puede integrar en `trunk` y cerrar **sin otra revisión** de lo ya comentado. Si la corrección cambia algo que el revisor no había visto, se pide una revisión nueva. La tomó el PM el 27/11/2026, a raíz de #16, y se registra al adaptar el proceso.
- **Motivo:** la segunda revisión solo confirmaba que se había hecho lo que el revisor ya había pedido por escrito, y retrasaba la integración hasta 48 h más. Mientras, la rama se aleja de `trunk` y las tareas que dependen de ella esperan. La trazabilidad no se pierde: la petición y la respuesta, con su commit, quedan en la issue.
- **Cómo se aplica:** CONTRIBUTING (secciones 1, 6, 9 y 10) y `CI_issue_closed.yml`. El workflow acepta como última revisión un «❌ Cambios solicitados» si después hay un comentario `## Cambios aplicados` del responsable de la tabla *Seguimiento* que cite un commit existente del repositorio. Las reglas están en `.github/scripts/review-check.js`, con pruebas que ejecuta `CI_scripts.yml`.
- **Aprobación y corrección del acta:** la regla la hablaron el PM y el equipo, y el PM la confirma el 02/12/2026. Corrige la §7.4 del acta fundacional, que pedía integrar «con el visto bueno» del revisor. La §9 del acta pide aprobar las modificaciones en reunión; se registra aquí para que quede constancia.

---

### 02/12/2026 — Contadores de descargas y visitas: únicos por navegador (#43)
- **Decisión:** el contador de descargas y el de visitas de un dataset cuentan **únicos**: una vez por cada par (usuario o anónimo, cookie del navegador). Se muestran en la página del dataset, en Explore y en `/api/v1/datasets`.
- **Motivo:** `DSDownloadRecordService` y `DSViewRecordService` ya registraban una fila por esa combinación. Contar todas las descargas dejaría que un mismo navegador subiera el contador con recargas, y el contador no reflejaría cuántas personas han descargado el dataset.
- **Consecuencia:** quien borra las cookies o cambia de navegador vuelve a contar. Es el mismo criterio que ya usaban los ficheros (`HubfileDownloadRecord`, `HubfileViewRecord`).

---

### 04/12/2026 — Entrega 0.2.0
- **Decisión:** Traer `main` a `trunk` (f64bf82, sin cambios de contenido), llevar `trunk` a `main` (fc64fb2), etiquetar `0.2.0` y publicar la [release 0.2.0](https://github.com/jjuanx/FutbolHub/releases/tag/0.2.0). Incluye lo integrado en `trunk` desde 0.1.0: Render y CD (#8, #9, #51), fakenodo (#26–#29), dominio de fútbol (#15, #16, #18, #19, #23, #25, #30), versiones y metadatos (#33, #37–#39), búsqueda (#21, #40–#42) y proceso (#49, #50). CI de `main` en verde (Commits, Lint, Pytest y `node --test`).
- **Retraso:** el hito era el 30/11; la entrega dependía de #8 y #9, que se integraron entre el 03/12 y el 04/12.
- **Pendiente:** el CD no pudo desplegar `fc64fb2` porque falta el secreto `RENDER_DEPLOY_HOOK_URL` en el repositorio (#59). Producción sigue en la versión de 0.1.0 hasta que se añada el secreto y se reejecute *Deploy on Render*.
