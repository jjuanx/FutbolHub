# Retirada de los restos del despliegue heredado (#58)

Fecha: 04/12/2026. Responsable: Manuel. Aprobada por Juan María el 08/12/2026
sobre `e720f15` (revisor previsto inicialmente: Alejandro).
Amplía la decisión de [#7](2026-11-21-despliegue-render.md).

## Qué se retira

- La feature `app/features/webhook`, con su modelo, servicio, ruta, recursos
  y pruebas. También su registro en `features_dev` de `pyproject.toml`.
  La aplicación deja de ofrecer `POST /webhook/deploy` en cualquier entorno.
- `docker/images/Dockerfile.webhook` y
  `docker/docker-compose.prod.webhook.yml`.
- `scripts/git_update.sh` y `scripts/restart_container.sh`, cuyo único
  consumidor era esa feature/imagen.
- `WEBHOOK_TOKEN` del ejemplo de producción. Si alguien lo conservaba en su
  `.env` local puede retirarlo; ya no hay código que lo lea.
- Watchtower en los dos Compose de producción: podía actualizar la imagen
  de la aplicación sin pasar por `CD_render.yml`. Se elimina también el
  marcador de imagen de Docker Hub de esos Compose.

## Qué se conserva y por qué

- Render sigue usando `Dockerfile.render`, su entrypoint, `render.yaml` y
  `CD_render.yml`. La aplicación recibe un Deploy Hook desde Actions después
  del CI; el hook del servicio Render es distinto de la antigua ruta Flask.
  `RENDER_DEPLOY_HOOK_URL` continúa siendo un secreto externo al repositorio.
- `Dockerfile.prod` y los Compose `prod.yml`/`prod.ssl.yml` se conservan como
  alternativas **manuales** de servidor propio, junto con nginx, Certbot y
  los scripts TLS. Se construye `futbolhub:local` con ese Dockerfile y no se
  descarga una imagen de aplicación de un registro (`pull_policy: never`).
  No son el entorno de producción elegido por el equipo.
- El cliente/SDK de Docker y el socket del entorno de desarrollo siguen
  siendo necesarios para `rosemary locust`, que gestiona contenedores.
- La migración histórica `001` queda intacta. Ya está aplicada en bases
  existentes y también crea las tablas que siguen siendo necesarias. Sus
  dos referencias a la tabla `webhook` corresponden al upgrade/downgrade
  histórico. La tabla residual, con una única columna `id`, queda inerte:
  no se registra su modelo ni existe una ruta o servicio que la utilice.
  No se borra ninguna tabla ni se reescribe una revisión aplicada como parte
  de esta retirada. Una futura limpieza física tendría su propia migración.
- Los registros de decisiones y `scripts/github/reparto.py` conservan la
  historia de #7. Se añade una nota que enlaza esta decisión; no son
  instrucciones para desplegar por el mecanismo retirado.

Construcción manual opcional, con el `.env` adecuado preparado por quien
administra ese servidor:

```sh
docker compose -f docker/docker-compose.prod.yml build web
docker compose -f docker/docker-compose.prod.yml up -d
```

## Comprobaciones

La prueba HTTP de regresión de `public/tests/test_deployment_routes.py`
comprueba que GET y POST de la ruta retirada devuelven 404, incluso con una
cabecera de autorización. Las pruebas antiguas que ejercitaban su servicio
de despliegue se eliminan junto con el código que probaban.

Comprobación de referencias ejecutables (sin resultados esperados):

```sh
rg -n 'app\.features\.webhook|WebhookService|WebhookRepository|WEBHOOK_TOKEN|git_update\.sh|restart_container\.sh|Dockerfile\.webhook|docker-compose\.prod\.webhook|watchtower|your_dockerhub_name' \
  app pyproject.toml docker .env.docker.production.example
```

Las referencias históricas en `001`, decisiones, el primer reparto y la URL
de la prueba negativa están justificadas arriba. Un grep global no tiene
por qué estar vacío: sí deben estarlo los imports, variables y archivos de
ejecución que apuntaban al CD eliminado.

La validación de la imagen de Render se realiza con una base MariaDB 10.7.4
local aislada y datos de prueba, sin enviar un hook real ni utilizar la base
de filess.io. La retirada no cambia la configuración TLS acordada; sigue en
#52. El resultado de construcción, migraciones y HTTP se registra con las
evidencias de esta tarea antes de solicitar revisión.

## Evidencia local del 04/12/2026

- Construcción de `Dockerfile.render` correcta, imagen local
  `futbolhub-render:review58` (id `2f909b8ccd82`).
- Arranque con `FLASK_ENV=production` y una base de pruebas inicialmente
  vacía: el entrypoint aplica `001 → 002 → 003` y arranca Gunicorn en el
  puerto 80.
- Portada y `/health`: HTTP 200; el segundo devuelve `status=ok` y el
  identificador de verificación proporcionado mediante `RENDER_GIT_COMMIT`.
- GET y POST de `/webhook/deploy` con autorización: HTTP 404.
- Reinicio de la misma imagen con esa base ya migrada: upgrade sin cambios
  y `/health` HTTP 200.
- `pyproject.toml`, `render.yaml` y ambos Compose conservados validados;
  los Dockerfiles referenciados existen y no queda Watchtower ni descarga
  automática de una imagen de aplicación.
- Búsqueda de referencias ejecutables indicada arriba: sin resultados.
- Black, isort y flake8 correctos en `app` y `rosemary`; 51 tests de scripts
  correctos. La validación inicial completa de Python terminó con 613 pruebas
  correctas (incluyendo `tests/`).

Actualización con `trunk` (`c869d5a`): se conservan #29/#38/#39. Otras 13
pruebas HTTP de public pasan y se vuelve a construir la imagen de Render
(id `6422a0c4a517`). En la base local ya existente se aplica `003 → 004`,
arranca en producción y se comprueban de nuevo portada/salud 200 y ruta
retirada 404. Juan María aprobó esta versión el 08/12/2026.

Para integrar se trae `trunk` (`e1c70e3`), que ya incluye importación de GitHub,
Selenium, pruebas de carga y el ranking. Se conservan ambas entradas de la
wiki y se asigna D-13 a esta retirada, manteniendo D-12 para la entrega.
La integración queda condicionada al CI y las pruebas de esta combinación.

La instancia de comprobación se ha detenido. Ninguna de estas operaciones
despliega en el servicio remoto ni requiere credenciales de producción.
