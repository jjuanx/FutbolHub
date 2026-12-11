# Conectar el hub a Fakenodo (#29)

La selección del proveedor utiliza una sola variable:

```dotenv
ZENODO_API_URL=http://127.0.0.1:5000/fakenodo/api/deposit/depositions
```

Se incluye en los ejemplos de Docker, ejecución local y Vagrant, y en el
entorno de pruebas de GitHub Actions. Fakenodo no requiere
`ZENODO_ACCESS_TOKEN`. No se introduce una segunda variable para sus enlaces.

## Desarrollo existente

Si el `.env` local ya existía, añadir la línea anterior: modificar un fichero
`.example` no actualiza automáticamente ese `.env` ni un contenedor ya creado.
Después, desde la raíz del repositorio, con Docker y la base local arrancados:

```powershell
docker compose -f docker/docker-compose.dev.yml up -d --no-deps --force-recreate web
curl.exe --fail http://localhost/zenodo/test
```

La prueba de conexión crea un depósito temporal, sube un archivo y elimina el
borrador. El resultado esperado es `{"success": true, "messages": []}`.
Flask atiende estas llamadas en su puerto interno 5000. No hace falta exponer
ese puerto en Windows ni crear un segundo contenedor para Fakenodo.

## Enlaces del dataset

El cliente y la plantilla utilizan el mismo módulo de configuración. Para
Zenodo y su sandbox se conserva el enlace público `/records/<id>`. Para
Fakenodo se enlaza al JSON del depósito local; no hay una página HTML de
registro en el simulador. Su dirección interna de loopback se convierte en
una ruta relativa, accesible desde el navegador por nginx o Flask. Un servicio
alternativo externo conserva su host y la ruta base configurada.

Se normaliza la barra final de la URL para evitar rutas con barras dobles.
Se rechazan esquemas distintos de HTTP(S), URLs relativas y URLs con query o
fragmento: el token, si se utiliza Zenodo real, se configura por separado.

Sin `ZENODO_API_URL`, se conservan los valores por defecto anteriores: Zenodo
en producción y sandbox en los demás entornos. Los ejemplos de producción
no se cambian.

Actualización del 11/12/2026 (#62): Fakenodo pasa a `features_prod` para la
defensa. En Render, si no se define `ZENODO_API_URL`, `render_entrypoint.sh`
la apunta a `http://127.0.0.1:80/fakenodo/api/deposit/depositions`, el propio
contenedor. Fakenodo queda abierto y sin autenticación en producción.

## Pruebas y alcance

`test_fakenodo_connection.py` arranca un servidor HTTP local de Flask en un
puerto libre. Sin simular `requests` y sin token, registra un usuario, sube un
archivo UVL a través de las rutas del hub y publica el dataset en Fakenodo.
Comprueba el DOI, el concepto guardado en MariaDB y el enlace de la página.
También prueba `/zenodo/test`. Los archivos y SQLite se aíslan temporalmente.

La subida publicada y validada aquí es UVL, que el hub sigue admitiendo junto
al tipo fútbol. La #18 ya permite crear datasets CSV localmente; su
sincronización con Fakenodo corresponde a la #24 y no se implementa en esta
tarea. El versionado de Fakenodo viene de la #28 ya integrada.

Las pruebas Selenium existentes se adaptan al proveedor configurado y al
rótulo `Repository record`; su ejecución requiere el Grid completo.

La rama se actualiza el 04/12/2026 con `trunk` en `111a2a5`, incluidas #27,
#28, CSV/ZIP, rebranding, edición de metadatos y despliegue continuo.
Juan María la aprueba el mismo día sobre `86c8615`, con CI completo verde;
se integra en `trunk` para desbloquear #24. La observación no bloqueante
sobre una URL inválida en el template queda registrada en su revisión.

Validación del 29/11/2026: 117 pruebas correctas entre Fakenodo, Zenodo y las
pruebas de integración y servicio de datasets. Black, isort y flake8 correctos
sobre ambas features. Tras configurar el `.env` local y recrear `web`,
`http://localhost/zenodo/test` devolvió `success: true` con lista de mensajes
vacía. Selenium no se ejecutó en esta validación.
