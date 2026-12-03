# Versionado de Fakenodo (#28)

Se mantiene la API local de depósitos de la #27. Todas las rutas siguientes
son relativas a `/fakenodo/api/deposit/depositions`.

## Correcciones de metadatos: conservar el DOI

Para un depósito publicado:

1. `POST /<id>/actions/edit` (201) desbloquea la edición de metadatos.
2. `PUT /<id>` (200), con JSON `{"metadata": {...}}`, guarda la propuesta.
3. `POST /<id>/actions/publish` (202) confirma los metadatos manteniendo el
   identificador, DOI, concept DOI y archivos del registro publicado.

El objeto `metadata` se reemplaza completo. No se aceptan cambios de archivos
durante esta edición. `POST /<id>/actions/discard` (201) descarta los cambios
pendientes y restaura los metadatos publicados. Un borrador nuevo admite
`PUT` directamente, sin `actions/edit`.

## Archivos distintos: nueva versión y DOI

1. Sobre la última versión publicada, ejecutar
   `POST /<id>/actions/newversion` (201).
2. La respuesta corresponde al registro original e incluye
   `links.latest_draft`: seguir ese enlace con GET para obtener el nuevo
   borrador. Se copian metadatos y bytes de los archivos, con IDs nuevos.
3. Añadir archivos con `POST /<draft_id>/files`. Para reemplazarlos, borrar
   antes el archivo del borrador con
   `DELETE /<draft_id>/files/<file_id>` (204) y volver a subirlo.
4. Publicar el borrador con `POST /<draft_id>/actions/publish` (202).

La versión nueva tiene un DOI simulado distinto. Todas comparten
`conceptrecid` (cadena numérica) y `conceptdoi`, disponible también en los
borradores para que el hub pueda agruparlos. El concept DOI usa
`10.5072/fakenodo.concept.<concept_id>` y los DOIs de versiones mantienen
`10.5072/fakenodo.<record_id>`. Ninguno se registra externamente.

Las versiones antiguas conservan su DOI, sus metadatos y sus bytes; pueden
corregirse sus metadatos mediante el flujo de edición. Los archivos nuevos
no sobrescriben los publicados anteriormente.

## Reglas y errores

- Solo puede existir un borrador nuevo por concepto; repetir o concurrir
  `newversion` devuelve el mismo borrador. Se protege con transacciones y
  un índice único de SQLite.
- Crear una versión desde un borrador, desde una versión antigua o mientras
  se editan metadatos devuelve 409.
- Publicar sin archivos o con el mismo conjunto de nombres y bytes que su
  versión padre devuelve 409. Una corrección solo de metadatos debe usar el
  flujo de edición. Añadir, quitar o reemplazar archivos cuenta como cambio.
- Borrar un borrador libera la posibilidad de crear otro para ese concepto.
- Los archivos publicados permanecen bloqueados. La operación de borrado
  de archivo está limitada a su propio depósito.
- Se conservan errores JSON 400/404/409/413 de la #27.

## Compatibilidad y validación

La base SQLite de la #27 se actualiza automáticamente, conservando
identificadores, DOIs y archivos existentes. Se añaden el concepto, el padre
y los campos de edición pendiente; cada registro previo inicia su propio
concepto. No hay migración MariaDB ni cambios en producción.

Las pruebas cubren edición, descarte, reemplazo y eliminación de archivos,
tres versiones sucesivas, versiones antiguas, creación concurrente del mismo
borrador y actualización de una base con el esquema anterior. Ejecutar:

```powershell
docker compose -f docker/docker-compose.dev.yml exec -T -e FLASK_ENV=testing web pytest -q app/features/fakenodo/tests
```

La rama `28-fakenodo-versiones` incorpora el `trunk` actualizado al
30/11/2026, con la #27 aprobada e integrada en `1caef99`, su prueba de la
ruta SQLite por defecto y los cambios de MariaDB 10.7.4 de la #51.
La #28 fue aprobada por Alejandro el 01/12/2026 en la
[revisión de la issue](https://github.com/jjuanx/FutbolHub/issues/28#issuecomment-7307159771).
El 02/12/2026 se incorporó el `trunk` actualizado y se integró la #28 después
de pasar la suite completa local (530 pruebas), estilo y todos los checks
de GitHub en `984e454`. Las observaciones no bloqueantes se documentan abajo.
Esta implementación tampoco sustituye las tareas de interfaz y cliente de
versionado de #35/#38 ni la configuración de conexión de la #29.

Validación local del 29/11/2026: 41 pruebas de Fakenodo correctas y 80 al
incluir las regresiones unitarias y de servicio de Zenodo y de servicio de
datasets. Black, isort y flake8 correctos sobre la feature. También se
comprobó el ciclo por HTTP real a través de nginx: edición conservando DOI,
nueva versión con DOI distinto y concepto común, y bytes antiguos intactos.

Validación del 30/11/2026, tras incorporar la #27 integrada: 82 pruebas
correctas entre Fakenodo, Zenodo y el servicio de datasets contra el servidor
aislado de MariaDB 10.7.4 (versión comprobada mediante SQL). Black, isort y
flake8 correctos sobre la feature. Se conserva la nueva prueba de la ruta
SQLite por defecto de la #27.

## Observaciones de la revisión

- Si se elimina el almacén SQLite, sus IDs y DOIs simulados vuelven a
  empezar. `rosemary clear:uploads` también lo elimina porque está bajo
  `uploads/`, pero no borra los DOI guardados en MariaDB. No usar esa limpieza
  aislada si se quiere conservar la relación entre el hub y Fakenodo; para
  datos desechables debe coordinarse el reinicio de ambos almacenes.
- `links.latest_draft` devuelve el registro de mayor ID del concepto: cuando
  no existe un borrador, apunta al último publicado. El cliente de #35 debe
  ejecutar `actions/newversion`, seguir el enlace de esa respuesta y comprobar
  `submitted == false` antes de modificar archivos. No asumir que el enlace
  de una consulta arbitraria siempre identifica un borrador.

Son límites documentados, no cambios de comportamiento respecto a la rama
aprobada. No se modifican las reglas de versionado en esta actualización.

Referencias del protocolo: [API de depósitos de Zenodo](https://developers.zenodo.org/)
y [gestión de versiones](https://help.zenodo.org/docs/deposit/manage-versions/).
El simulador mantiene el contrato necesario para el proyecto, sin replicar
todas las validaciones y capacidades de Zenodo.
