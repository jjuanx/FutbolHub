# Despliegue continuo en Render (#9)

La ampliación de #56 incorpora Selenium al control. Requiere que #53/#54
lleguen a trunk y main y que Juan configure las protecciones descritas en
[Protección de ramas](proteger-ramas.md). Preparar este código no activa por
sí solo esas reglas del servidor.

## Funcionamiento

`CD_render.yml` escucha la finalización de `Commits Syntax Checker`,
`Python Lint`, `Pytest` y `Selenium` (#53), exclusivamente para pushes del propio repositorio
a `main`. Un evento `workflow_run` de varios workflows significa «cualquiera
ha terminado», por lo que el script vuelve a consultar los **cuatro resultados
para el mismo SHA**. Los cuatro deben haber terminado en `success`. Se toma
la ejecución más reciente de cada workflow, incluidas las reejecuciones.
Un resultado rojo, cancelado o pendiente no llama a Render ni abre una
incidencia de despliegue. Los pushes a `trunk` y a ramas de tareas no despliegan.

Antes de enviar el hook también se comprueba que ese SHA sigue siendo la
punta de `main`. Los eventos antiguos se omiten. El hook se envía por POST
con `ref=<SHA probado>`; no se deja que Render elija otra revisión de la rama.
Se aceptan tanto HTTP 200 (aceptado) como 202 (en cola).

La concurrencia `render-production` serializa los eventos. Además se guarda
un GitHub Deployment del SHA en el entorno `render-production`, con estados
`in_progress`, `success` o `failure`. Un evento repetido no vuelve a enviar
el hook si el SHA ya está desplegado o en curso. No se cancelan despliegues
en curso cuando llega otro evento.

## Comprobación de la revisión publicada

La ruta pública `GET /health` ejecuta `SELECT 1` contra la base de datos:

```json
{"status": "ok", "commit": "SHA proporcionado por RENDER_GIT_COMMIT"}
```

Un error de SQL devuelve HTTP 503 con `{"status":"unavailable"}`, sin
publicar detalles de conexión. Fuera de Render, `commit` puede ser `null`.
Render proporciona `RENDER_GIT_COMMIT` automáticamente; no hay que añadirlo
a mano a sus variables de entorno.

El workflow consulta `https://futbolhub.onrender.com/health` cada diez
segundos durante un máximo de quince minutos desde la aceptación del hook,
con timeout de diez segundos por petición y sin seguir redirecciones.
Exige HTTP 200, `status=ok` y **el SHA exacto probado**. Un 200 de la versión
anterior, una portada HTML o un arranque sin SQL no cuentan como éxito.
El job dispone de 25 minutos para las operaciones completas.

Se conserva el Health Check Path `/` confirmado en la #8 en el panel y en
`render.yaml`; la comprobación específica del CD usa `/health`.

## Secreto y permisos

- Único secreto adicional: `RENDER_DEPLOY_HOOK_URL`, ya confirmado por Manuel
  y el propietario del repositorio en #8. Su contenido no se guarda en Git.
- Auto-Deploy de Render debe seguir en **Off**; el servicio sigue la rama
  `main` y utiliza `docker/images/Dockerfile.render`.
- El `GITHUB_TOKEN` del job necesita `contents: read`, `actions: read`,
  `deployments: write` e `issues: write`. No necesita un PAT ni una clave
  adicional de la API de Render.
- Se ejecuta código de un SHA de `main` del propio repositorio. No se ejecutan
  artefactos, cachés ni scripts de ramas de forks con secretos del CD.
- El script nunca imprime la URL del hook, su respuesta ni errores brutos
  de red. Los diagnósticos identifican la etapa, no los datos privados.

## Fallos y reintentos

Ante un fallo de configuración, hook, API o comprobación de salud, el job
queda rojo y abre una issue con `tipo: bug` y `prioridad: alta`, SHA,
etapa que falló y enlace a Actions. Si ya existe una incidencia abierta
para el mismo SHA no crea otra. Si GitHub impide crearla, el job sigue rojo
y muestra una advertencia; revisar sus permisos y las etiquetas.

Consultar **Events/Logs** de Render para distinguir errores de build,
migraciones y arranque. Corregir el problema y reejecutar el workflow CD
fallido desde Actions. Volverá a exigir los cuatro CI verdes y que `main` no
haya avanzado. No reejecutar directamente el hook fuera de este control.

Si una ejecución se cancela o el runner se interrumpe tras registrar el
Deployment, puede quedar `in_progress` (o sin estado). Se bloquean duplicados
por precaución: comprobar primero Render y registrar `failure` en ese
Deployment con la API de GitHub antes de reintentar. No borrar el registro
sin comprobar si el despliegue llegó a Render. Un fallo de red al enviar el
hook también puede ocurrir después de que Render lo haya recibido; comprobar
sus eventos antes de reejecutar. No hay rollback automático.

## Validación y activación

Pruebas reproducibles:

```sh
node --test .github/scripts/render-deploy.test.js
pytest app/features/public/tests --ignore-glob='*selenium*'
```

Los tests de Node forman parte de `Pytest` en CI. Cubren CI rojo/incompleto,
reejecuciones, commits obsoletos, forks, duplicados, respuestas 200/202,
versión anterior con 200, SQL no disponible, errores y timeout de salud,
secreto ausente, incidencias y ausencia del hook en los diagnósticos.
Las pruebas HTTP de Flask comprueban SQL real y la respuesta 503 sin datos
privados. Ninguna de esas pruebas envía un hook real.

Para activar y completar la aceptación:

1. Revisión de otro miembro en #9 y CI verde de `9-cd-render` antes de
   integrar en `trunk`, siguiendo el flujo del equipo.
2. Incluir esta integración en una entrega autorizada a `main`. GitHub exige
   que `CD_render.yml` exista en la rama por defecto (`main`) para disparar
   `workflow_run`. Tenerlo solo en `trunk` no activa el CD.
3. Comprobar la ejecución real: cuatro CI verdes del mismo SHA, un único
   Deployment exitoso, evento Live en Render y `/health` devolviendo ese SHA.
4. Registrar en #9 enlaces a Actions, SHA y resultado HTTP sin el hook.
   Completar también la evidencia de CI rojo sin llamada a Render; los tests
   automatizados ya ejercitan esa condición sin alterar `main` artificialmente.

Las pruebas locales no sustituyen esa evidencia del despliegue real. La
alineación de MariaDB/TLS sigue en #52; esta tarea no cambia esa política.

## Referencias

- [Eventos workflow_run de GitHub](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run)
- [API de Deployments de GitHub](https://docs.github.com/en/rest/deployments/deployments)
- [Deploy Hooks y parámetro ref de Render](https://render.com/docs/deploy-hooks)
- [Variables proporcionadas por Render](https://render.com/docs/environment-variables)
