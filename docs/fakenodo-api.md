# API local de Fakenodo (#27)

Disponible en desarrollo y pruebas como feature de Flask. No se registra en
producción y no requiere token ni hace peticiones a Zenodo.

Base local a través de nginx:
`http://localhost/fakenodo/api/deposit/depositions`.

| Método y ruta relativa | Resultado |
| --- | --- |
| `POST /` | Crea un borrador con JSON `{"metadata": {...}}` o `{}`; HTTP 201. |
| `GET /` | Lista los depósitos, incluidos borradores; HTTP 200. |
| `GET /<id>` | Consulta metadatos, archivos, estado y DOI; HTTP 200. |
| `POST /<id>/files` | Recibe multipart con `file` y `name` opcional; HTTP 201. |
| `GET /<id>/files/<file_id>` | Descarga los bytes originales; HTTP 200. |
| `POST /<id>/actions/publish` | Publica si hay archivos y devuelve DOI simulado; HTTP 202. |
| `DELETE /<id>` | Borra el borrador y sus archivos; HTTP 204 sin cuerpo. |

Los códigos y campos básicos son compatibles con las llamadas actuales de
`ZenodoService`: `id`, `metadata`, `files`, `doi`, `submitted` y `links`.
Los DOIs `10.5072/fakenodo.<id>` son ficticios: no se registran ni deben
usarse como identificadores reales. Repetir la publicación conserva el DOI.

Los archivos publicados no se pueden modificar y el depósito publicado no
se puede borrar (409). También se devuelve 409 al repetir un nombre de
archivo o publicar sin archivos. Los identificadores inexistentes dan 404;
los cuerpos inválidos o un archivo ausente dan 400. Estos errores son JSON.

Se normalizan los nombres con `secure_filename`. Los archivos se guardan
como bytes en SQLite, nunca utilizando la ruta que envía el usuario. La
petición de subida está limitada a 16 MiB, incluido el multipart (413 si lo
supera). Es un simulador local, sin autenticación ni validación completa del
esquema de metadatos de Zenodo; no debe exponerse como servicio público.

## Almacenamiento

SQLite guarda los metadatos y los archivos en
`uploads/fakenodo/depositions.sqlite3`, excluido de Git por `uploads/`.
No modifica la base MariaDB ni necesita una migración de producción. Las
transacciones de SQLite protegen publicación, borrado y subida concurrentes.
El archivo persiste en el bind mount de desarrollo al reiniciar la app.

Las pruebas aíslan cada caso en una base temporal mediante la configuración
interna `FAKENODO_STORAGE_PATH`. No hace falta configurar esta opción para
usar el servicio normalmente.

## Pruebas

Con el entorno Docker de desarrollo arrancado:

```powershell
docker compose -f docker/docker-compose.dev.yml exec -T -e FLASK_ENV=testing web pytest -q app/features/fakenodo/tests
```

Se comprueban el ciclo completo, persistencia al recrear la aplicación,
errores de entrada, duplicados, límites, conservación de bytes, separación
entre depósitos y exclusión de producción. Una prueba ejecuta los métodos
reales de `ZenodoService`, transportando sus peticiones al cliente Flask de
pruebas, sin red externa ni token.

Validación del 29/11/2026: 48 pruebas correctas al ejecutar la suite de
Fakenodo junto con las pruebas unitarias y de servicio de Zenodo. Black,
isort y flake8 correctos sobre la feature. Además, se comprobó por HTTP real
a través de nginx: creación 201, subida 201, descarga 200 con los mismos
bytes, publicación 202, consulta del DOI 200 y borrado de borrador 204.

## Dependencias y alcance

Se reutiliza el esqueleto de la #26, aprobado e integrado en `trunk` el
29/11/2026. La rama #27 incorpora ese `trunk` y los cambios de la #33 mediante
merge, conservando la documentación de la revisión y las evidencias de la
#26. Se utiliza `BaseBlueprint`, siguiendo la sugerencia de su revisor y el
patrón de las demás features. La #27 fue aprobada por Juan María en su
[revisión](https://github.com/jjuanx/FutbolHub/issues/27#issuecomment-7275918566).

El 30/11/2026 se incorporó `trunk` con #15, #23 y #51. Se añadió una prueba
de la ruta SQLite por defecto, sin modificar la lógica del almacén. La suite
de Fakenodo y las pruebas unitarias/de servicio de Zenodo dieron 49 pruebas
correctas contra un servidor aislado, identificado con `SELECT VERSION()`
como MariaDB 10.7.4. Black, isort y flake8 correctos sobre la feature.
El CI completo de `cc7f5d7` terminó en verde antes de integrar la #27 en
`trunk` el 30/11/2026.

La edición de metadatos y nuevas versiones se documentan en
[versionado de Fakenodo (#28)](fakenodo-versiones.md). El cambio
de `ZENODO_API_URL` y enlaces de interfaz pertenece a la #29: esta tarea no
cambia el proveedor configurado en el hub.
