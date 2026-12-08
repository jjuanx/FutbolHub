# Puesta en marcha en Render (#8)

Responsable: Manuel. Revisor previsto: Alejandro.

Servicio existente: [futbolhub.onrender.com](https://futbolhub.onrender.com).
Manuel lo creó mediante Public Git Repository, con Docker sobre `main`.
El fichero `render.yaml` conserva la configuración como referencia versionada;
no se utilizó un Blueprint para crear el servicio actual. No crear otro
servicio para aplicar esta documentación. MariaDB está en filess.io.
Esta tarea prepara producción; el workflow de despliegue condicionado al CI
corresponde a la issue #9.

La retirada del mecanismo antiguo y los elementos históricos conservados
se documentan en la [decisión de #58](decisiones/2026-12-04-retirada-cd-heredado.md).
Las alternativas de Docker para servidor propio son manuales; producción
del equipo utiliza este servicio Render.

## 1. Base de datos

En filess.io, crear una base MariaDB y guardar sus datos de conexión en el
panel de Render. Usar el host y el puerto que indique el proveedor; no asumir
que el puerto externo es 3306. El equipo aceptó MariaDB 10.7.4 en la #51,
corrigiendo el acuerdo inicial de MariaDB 12. El 02/12/2026 Manuel confirmó
mediante `SELECT VERSION()` autenticado que la base de producción informa
11.6.2. La diferencia y el seguimiento TLS quedan registrados en
[#52](https://github.com/jjuanx/FutbolHub/issues/52) y en la
[evidencia](evidencias/render-2026-11-30.md); aquí no se cambian las imágenes
ni el acuerdo de versiones.

La aplicación necesita permisos para aplicar las migraciones de su propia
base de datos. No necesita la contraseña del usuario root del servidor.

## 2. Servicio web

Una vez revisada e integrada esta configuración y llevada a `main` mediante
el procedimiento de entrega del equipo:

1. En el servicio existente, verificar repositorio `jjuanx/FutbolHub`, rama
   `main`, runtime Docker y Dockerfile `docker/images/Dockerfile.render`.
   El contexto es la raíz del repositorio; Root Directory queda vacío.
2. Revisar las variables del panel:

   | Variable | Valor |
   | --- | --- |
   | `DOMAIN` | `futbolhub.onrender.com` |
   | `MARIADB_HOSTNAME` | Host externo de filess.io |
   | `MARIADB_PORT` | Puerto externo de filess.io |
   | `MARIADB_DATABASE` | Nombre de la base |
   | `MARIADB_USER` | Usuario de esa base |
   | `MARIADB_PASSWORD` | Contraseña de ese usuario |

3. Conservar la `SECRET_KEY` ya generada en el panel; no regenerarla al
   actualizar la documentación. Definir `FLASK_ENV=production`, `FLASK_APP=app`,
   `WORKING_DIR=/workspace/` y `PORT=80`, de acuerdo con el entrypoint actual.
4. Confirmar los ajustes: Dockerfile `docker/images/Dockerfile.render`,
   contexto raíz del repositorio, rama `main`, plan Free y Auto-Deploy Off.
5. Confirmar en Settings que existe Deploy Hook. Su valor debe comunicarse
   por privado al propietario para guardarlo en GitHub; no va en este fichero.
   Manuel confirmó el 30/11/2026 que ya lo pasó por privado a su compañero.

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

La implementación y los pasos de activación de la #9 se describen en
[Despliegue continuo](despliegue-continuo.md).

## Estado de validación

Los logs aportados por Manuel muestran la migración `001`, arranque de
Gunicorn y dos despliegues Live el 29/11/2026. El 30/11/2026 se comprobó HTTPS
200 en la portada y TLS 1.3 en el endpoint de filess.io con certificado válido,
sin autenticación SQL. Véase la [evidencia detallada](evidencias/render-2026-11-30.md).

El 02/12/2026 Manuel confirmó: despliegue Live de `main` en
`9ba167f67c115161c08a16ff78f645006aa1ea3a`, Auto-Deploy Off y Health Check Path
`/` guardados, versión SQL autenticada 11.6.2 y confirmación de su compañero
de que el hook está guardado como secreto. El seguimiento de TLS se separa
en #52. La corrección quedó registrada en la issue y la rama se actualizó con
`trunk`, con CI completo en verde en `18597ed`. El 03/12/2026 se integró en
`trunk` (`4171cb5`, actualizado con los cambios concurrentes de ZIP en
`8066ba4`). Esto no despliega `trunk` ni modifica la revisión Live de `main`.

## Referencias

- [Especificación de Blueprints](https://render.com/docs/blueprint-spec)
- [Servicios web y puertos](https://render.com/docs/web-services#port-binding)
- [Deploy hooks](https://render.com/docs/deploy-hooks)
- [Limitaciones del plan gratuito](https://render.com/docs/free)
