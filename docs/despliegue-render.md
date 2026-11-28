# Puesta en marcha en Render (#8)

Responsable: Manuel. Revisor previsto: Alejandro.

El fichero `render.yaml` define el servicio web Docker sobre `main`, con
despliegue automático desactivado. MariaDB se crea por separado en filess.io.
Esta tarea prepara producción; el workflow de despliegue condicionado al CI
corresponde a la issue #9.

## 1. Base de datos

En filess.io, crear una base MariaDB y guardar sus datos de conexión en el
panel de Render. Usar el host y el puerto que indique el proveedor; no asumir
que el puerto externo es 3306. Comprobar la versión con `SELECT VERSION()`:
el acta acuerda MariaDB 12. Si la versión disponible es diferente, registrar
la diferencia y acordarla con el equipo antes de dar la tarea por validada.

La aplicación necesita permisos para aplicar las migraciones de su propia
base de datos. No necesita la contraseña del usuario root del servidor.

## 2. Servicio web

Una vez revisada e integrada esta configuración y llevada a `main` mediante
el procedimiento de entrega del equipo:

1. En Render, crear un Blueprint desde `jjuanx/FutbolHub`, rama `main`,
   fichero `render.yaml`. Si ya existe un servicio, revisar sus ajustes
   antes de crear otro.
2. Proporcionar las variables que solicita el Blueprint:

   | Variable | Valor |
   | --- | --- |
   | `DOMAIN` | Host público asignado por Render, sin `https://` |
   | `MARIADB_HOSTNAME` | Host externo de filess.io |
   | `MARIADB_PORT` | Puerto externo de filess.io |
   | `MARIADB_DATABASE` | Nombre de la base |
   | `MARIADB_USER` | Usuario de esa base |
   | `MARIADB_PASSWORD` | Contraseña de ese usuario |

3. El Blueprint genera `SECRET_KEY` y define `FLASK_ENV=production`,
   `WORKING_DIR=/workspace/` y `PORT=80`, de acuerdo con el entrypoint actual.
4. Confirmar los ajustes: Dockerfile `docker/images/Dockerfile.render`,
   contexto raíz del repositorio, rama `main`, plan Free y Auto-Deploy Off.
5. Si el nombre público asignado difiere del previsto, corregir `DOMAIN`.

También se puede crear un Web Service manualmente con esos mismos ajustes.
No introducir un Build Command ni un Start Command de Python: el Dockerfile
incluye la construcción y el comando de arranque.

## 3. Primer despliegue y comprobación

El primer despliegue se hace desde el panel sobre una revisión estable de
`main` cuyo CI esté en verde. El entrypoint espera la base de datos, ejecuta
`flask db upgrade` y arranca Gunicorn en `0.0.0.0:80`.

- Comprobar en los logs que las migraciones terminan y Gunicorn arranca.
- Consultar `alembic_version` y comprobar que coincide con la revisión de
  migración incluida en el commit desplegado.
- Abrir la URL pública y verificar que la portada responde correctamente.
  El health check usa `/`, que también consulta la base de datos.
- Registrar en la issue #8 la URL pública, SHA desplegado, fecha, resultado
  del health check y evidencia de las migraciones, sin credenciales.
- Añadir la URL real al README cuando exista y solicitar revisión a Alejandro.

Los archivos subidos se almacenan en el filesystem del contenedor. En el plan
gratuito no son persistentes entre despliegues o reinicios; la base externa
sí conserva sus registros. Para una demo tras un despliegue, volver a cargar
los archivos de ejemplo. La persistencia de los archivos necesita una
decisión adicional del equipo antes de usarlo como repositorio permanente.

## 4. Preparación de la issue #9

Conservar el Deploy Hook exclusivamente como secreto de GitHub con nombre
`RENDER_DEPLOY_HOOK_URL`. No pegarlo en issues, documentación ni commits.
La URL pública se puede documentar, pero no el hook. Mantener Auto-Deploy Off
para que el futuro workflow decida cuándo desplegar.

## Estado de validación

La configuración versionada no demuestra que exista el servicio ni que el
despliegue funcione. La issue #8 se cierra tras la verificación remota, la
revisión registrada y la integración con CI verde.

## Referencias

- [Especificación de Blueprints](https://render.com/docs/blueprint-spec)
- [Servicios web y puertos](https://render.com/docs/web-services#port-binding)
- [Deploy hooks](https://render.com/docs/deploy-hooks)
- [Limitaciones del plan gratuito](https://render.com/docs/free)
