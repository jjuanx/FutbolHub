# Fakenodo en desarrollo (#26)

Se implementa como feature de Flask en `app/features/fakenodo`, incluida
únicamente en `features_dev` de `pyproject.toml`. El cargador existente la
activa en desarrollo y pruebas, sin añadir otro servicio ni dependencias.
Esta elección permite compartir el entorno Docker y el cliente de pruebas
actuales. No se activa en producción.

## Comprobar el esqueleto

Con Docker Desktop arrancado y el entorno `.env` de desarrollo configurado,
desde la raíz del repositorio:

```powershell
docker compose -f docker/docker-compose.dev.yml up -d --build
curl.exe --fail http://localhost/fakenodo/health
```

La respuesta esperada es HTTP 200 y:

```json
{"service": "fakenodo", "status": "ok"}
```

La prueba de integración está en
`app/features/fakenodo/tests/test_integration.py` y usa el cliente de Flask.

Este commit solo añade el esqueleto y su comprobación de disponibilidad.
Los depósitos y ficheros son la #27, las versiones la #28 y el cambio de
`ZENODO_API_URL` y enlaces la #29. No apuntar aún el cliente a Fakenodo:
todavía no implementa la API de depósitos.

La #26 recibió la aprobación de Juan María, que dejó constancia del CI de la
rama en verde en su [revisión](https://github.com/jjuanx/FutbolHub/issues/26#issuecomment-7258031139).
El esqueleto se integra en `trunk` el 29/11/2026.

## Validación local del 29/11/2026

Se construyeron las imágenes del Compose de desarrollo y se arrancaron
`db`, `web` y `nginx`. Para esta comprobación HTTP no es necesario arrancar
Selenium Grid:

```powershell
docker compose -f docker/docker-compose.dev.yml build web db
docker compose -f docker/docker-compose.dev.yml up -d --no-deps db web nginx
curl.exe --fail http://localhost/fakenodo/health
docker compose -f docker/docker-compose.dev.yml exec -T -e FLASK_ENV=testing web pytest -q app/features/fakenodo/tests/test_integration.py
docker compose -f docker/docker-compose.dev.yml exec -T web black --check app/features/fakenodo
docker compose -f docker/docker-compose.dev.yml exec -T web isort --check-only app/features/fakenodo
docker compose -f docker/docker-compose.dev.yml exec -T web flake8 app/features/fakenodo
```

Resultados: migraciones hasta `002` y seeders completados; respuesta HTTP 200
con el JSON esperado a través de nginx; prueba de integración `1 passed`;
Black, isort y flake8 correctos. Además, una aplicación creada con
`create_app('production')` no registra `/fakenodo/health` y devuelve HTTP 404.

Se usó el `.env` local copiado del ejemplo de desarrollo, excluido de Git.
No se usaron credenciales de filess.io ni el servicio de Render. Esta rama
parte del `trunk` que aún define MariaDB 12.0.2; la alineación con 10.7.4
corresponde a la #51 y no queda validada por esta comprobación.

La revisión aprobada, el CI de la rama y la integración quedan registrados
arriba. Esta validación cubre el esqueleto, no la API futura de depósitos.
