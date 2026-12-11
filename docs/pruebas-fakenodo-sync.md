# Pruebas de fakenodo y sincronización — parte de #57

Rama `57-pruebas-fakenodo-sync`, desde `trunk` en `a162e29` (incluye #35).
Solo se añaden pruebas y esta nota; no cambia el comportamiento de publicación.

## Huecos cubiertos

| Capa | Fichero | Casos nuevos | Qué comprueba |
|---|---|---:|---|
| Repositorio | `fakenodo/tests/test_store.py` | 21 | Persistencia entre instancias, bytes/checksum, nombre duplicado y recuperación de la transacción, publicación vacía, DOI estable al repetir publish, inmutabilidad de ficheros publicados, versiones con ficheros propios y concepto compartido, un único borrador ante newversion repetido, descarte, borrado aislado y registros inexistentes. |
| Unitaria | `zenodo/tests/test_upload_retry_unit.py` | 2 | Reintento explícito de un fichero tras HTTP 503 o desconexión antes de aceptación: mismas coordenadas y bytes, ambos descriptores cerrados, fichero local intacto y ninguna repetición automática del POST. |
| Servicio | `dataset/tests/test_sync_failures_service.py` | 3 | Fallo del segundo CSV, de publish o de la lectura del DOI publicado: conservación de ambos CSV y sus filas locales, ningún DOI inventado, orden de llamadas y ausencia del token en mensaje/logs. |
| Integración | `zenodo/tests/test_fakenodo_connection.py` | 1 | HTTP real al Fakenodo de pruebas: primer CSV aceptado, segundo fallido, borrador sin publicar y ficheros locales conservados; continuación explícita de la subida por el cliente sobre ese mismo depósito. |

Total: **27 casos nuevos**. El resto de pruebas HTTP de fakenodo y del cliente
de Zenodo se conserva y se ejecuta junto con estos casos.

## Justificación de capas y nombres

`DepositionStore` es persistencia SQLite, no una función pura: sus operaciones
abren transacciones y su configuración usa `current_app`. Por eso sus pruebas
directas llevan `repository`, con una instancia Flask mínima solo para el
contexto/configuración y un SQLite exclusivo en `tmp_path`. No usan cliente
HTTP, la aplicación completa ni la MariaDB del hub. No se etiquetan como
unitarias ni se simula el SQL para afirmar una persistencia que no se ha probado.
No hay un cálculo puro independiente de esa persistencia que justifique otra
capa unitaria de fakenodo sin cambiar el diseño de la aplicación.

La normalización y el rechazo de nombres vacíos pertenecen a la ruta de subida,
que llama a `secure_filename` de Werkzeug, no a `DepositionStore.upload`.
Los contratos se comprueban en las integraciones existentes
`test_duplicate_names_conflict_and_unsafe_names_are_normalized` y
`test_upload_requires_file_and_filename`. Las pruebas directas añaden el
conflicto por nombre duplicado sin perder los bytes originales. No se replica
la implementación de Werkzeug para crear una prueba unitaria de código ajeno.

La sincronización sí tiene una operación de cliente aislable: las dos pruebas
unitarias de `upload_dataset_file` no crean aplicación, repositorio ni base de
datos. Las de servicio ejercitan la base de pruebas del hub con transporte
simulado; la integración utiliza HTTP real y una SQLite temporal de Fakenodo.

## Alcance de los reintentos

La aplicación no ofrece actualmente una acción de resincronización de un
dataset local ni un reintento automático de toda la publicación. No se inventa
esa función para dar por cumplida la auditoría. Se comprueba la recuperación
que admite el cliente cuando se conoce que el segundo fichero no fue aceptado.

En la integración se publica el depósito remoto mediante el cliente, pero el
DOI del hub sigue vacío: completar el depósito remoto no actualiza la fila del
hub por sí solo. Es una limitación documentada, no una afirmación de que el
reintento global esté resuelto. Si se pierde la respuesta después de aceptar un
POST, no se presupone que sea seguro repetirlo sin comprobar el estado remoto.
Los nombres duplicados se rechazan conservando el fichero existente.

La #61 trata el aviso de subida parcial. Estos casos de servicio comprueban
`status=partial` y los datos conservados, sin fijar el código HTTP 200 para que
ese aviso pueda cambiar sin alterar el contrato de persistencia probado.

## Ejecución

Se utiliza una copia limpia de Git más los cambios de esta rama, sin el `.env`
del usuario, y una MariaDB 10.7.4 temporal con datos exclusivos de verificación.
Fakenodo y los uploads de cada prueba viven en directorios temporales. No se
realizan llamadas a Zenodo externo, Render ni la base de producción.

```sh
pytest app/features/fakenodo/tests app/features/zenodo/tests \
  app/features/dataset/tests/test_sync_failures_service.py \
  --ignore-glob='*selenium*' -q
```

La rama necesita revisión de otro miembro y CI en verde antes de integrarse.
Esta entrega solo corresponde a fakenodo/sincronización; no cierra la #57
global ni las partes de los demás miembros.

## Resultado local del 10/12/2026

- Comprobación focalizada anterior: **136 pruebas correctas en 20,14 s**.
- Suite completa sin Selenium, con el mismo mínimo de cobertura del CI:
  **893 pruebas correctas en 155,17 s**, cobertura total **93,97 %**, por
  encima del mínimo de 93 %.
- Black, isort y Flake8 correctos en los cuatro ficheros de pruebas modificados.
- La ejecución completa muestra un `ResourceWarning` de SQLite durante una
  prueba de featuremodel; no hay fallos. No se afirma una ejecución local
  de Selenium: corresponde a su workflow del CI.

```sh
pytest app/features tests --ignore-glob='*selenium*' \
  --cov=app --cov-report=term:skip-covered --cov-fail-under=93 -q
```
