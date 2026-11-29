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

Antes de cerrar la #26, registrar en la issue el resultado de la prueba en
Docker, obtener la revisión de Alejandro y comprobar el CI antes de integrar.
