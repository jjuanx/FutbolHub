# TLS entre la aplicación y MariaDB (#52)

## Configuración coordinada

`MARIADB_TLS_MODE` admite exactamente dos valores:

- `disabled` (predeterminado): conserva el comportamiento local de #51.
  No se activa TLS en PyMySQL y el cliente de las imágenes utiliza `--skip-ssl`.
- `verify_identity`: PyMySQL y el cliente CLI exigen TLS con certificado
  confiable y nombre del servidor correcto. No hay modo de cifrado sin
  verificación ni vuelta automática a una conexión sin cifrar.

`MARIADB_TLS_CA` es opcional: ruta a un certificado CA en PEM. PyMySQL usa
el almacén de confianza del sistema si está vacío; el CLI de las imágenes usa
`/etc/ssl/certs/ca-certificates.crt`. Una CA no confiable, una ruta ilegible
o un modo desconocido provocan error, no desactivan la verificación.

`app/database_tls.py` registra la conexión por motor SQLAlchemy antes de la
primera consulta, también para `flask db upgrade`. PyMySQL 1.1.1 puede
autenticar sin TLS si el servidor no anuncia SSL; `VerifiedConnection`
comprueba esa capacidad **antes** de llamar a la autenticación. La dependencia
está fijada en requirements; cualquier actualización debe repetir los ensayos.
Los motores SQLite se conservan; otros drivers MySQL no se aceptan en modo
verificado. Las opciones SSL débiles del driver se sustituyen por el contexto
verificado para evitar contradicciones con la política.

Las imágenes dev/prod/Render instalan `/usr/local/bin/mariadb`, que llama al
cliente real con las opciones de la política al final. Así se aplican a los
entrypoints, `wait-for-db.sh`, `init-testing-db.sh` y las llamadas por PATH.
No modifica `/usr/bin/mariadb`: invocarlo directamente evita el wrapper.
En una instalación nativa hay que usar las opciones TLS explícitas del cliente
o ejecutar el wrapper en Linux. Vagrant mantiene por defecto el modo local.

## Comprobación privada de filess.io

El 10/12/2026 se ejecutó el diagnóstico autenticado contra filess.io desde el
equipo local, con CA e identidad del servidor verificadas. Resultado: MariaDB
`11.6.2-MariaDB-ubu2404-log`, TLS `TLSv1.3` y cipher
`TLS_AES_256_GCM_SHA384`. La evidencia de solo lectura está registrada en el
[comentario de #52](https://github.com/jjuanx/FutbolHub/issues/52#issuecomment-7599643246).
No se publican coordenadas ni credenciales ni se cambia la versión del proveedor.
Este resultado no se confunde con MariaDB 10.7.4 del ensayo y **no acredita
todavía que la sesión de la aplicación de Render use TLS**.

El diagnóstico `scripts/check_database_tls.py` verifica TLS siempre, aunque
el modo de la aplicación esté desactivado. Solo ejecuta SELECT VERSION y
lecturas del estado de la sesión, y no imprime host, puerto, usuario,
contraseña ni el texto bruto de las excepciones.

```powershell
# Copiar una sola vez; completar exclusivamente en el equipo, nunca en el chat.
Copy-Item .env.filess.local.example .env.filess.local
py scripts/check_database_tls.py --env-file .env.filess.local
```

`.env.filess.local` está excluido de Git. No reutiliza ni cambia el `.env`
de desarrollo. También admite entrada interactiva o `--environment` para
un entorno que ya disponga de las variables. El resultado compartible consta
de verificación correcta, versión SQL, versión TLS y cipher. Un error muestra
solo su tipo; no demuestra que TLS esté desactivado, puede requerir revisar
la CA, las credenciales o la conectividad.

## Activación en Render, tras revisar e integrar

1. Obtener la comprobación autenticada anterior y registrar solo su resultado
   no sensible en #52. Si usa una CA privada, conseguirla del proveedor por
   un canal confiable; no aceptar un certificado desconocido sin verificarlo.
2. Llevar el código revisado a main con la entrega y los CI obligatorios.
3. En Render configurar `MARIADB_TLS_MODE=verify_identity`. Dejar
   `MARIADB_TLS_CA` vacío para una CA pública confiable; si se necesita una
   CA específica, añadir su PEM como archivo de Render y usar su ruta en
   ambas conexiones. Nunca hace falta una clave privada del servidor.
4. Ejecutar el despliegue por el flujo acordado, verificar migraciones,
   arranque, `/health` y el SHA, y comprobar en una sesión de la aplicación
   `SHOW SESSION STATUS LIKE 'Ssl_cipher'` y `Ssl_version`. La consulta debe
   ejecutarse en esa conexión, no inferirse de otra sesión del proveedor.
5. Registrar la evidencia sin coordenadas ni credenciales. Mantener abierta
   #52 hasta la revisión, CI y comprobación real de producción.

No se han cambiado variables, certificados, datos ni despliegues de Render
durante la preparación. El valor predeterminado no activa TLS por sí solo.

## Ensayo aislado

Se utiliza MariaDB 10.7.4, una CA de ensayo y un certificado firmado por ella
con SAN `DNS:futbolhub52_db`. Se montan CA/certificado/clave únicamente en la
red temporal de pruebas, nunca en Git. Hay otro servidor sin TLS con alias
`futbolhub52_plain` y el servidor TLS tiene además alias `wrong-name` para
el control negativo de identidad. Las credenciales y bases son exclusivas
del ensayo. Ambos clientes confían solo en la CA de ensayo.

```sh
# Dentro del cliente temporal configurado para esos servidores:
MARIADB_TLS_LIVE_TESTS=1 pytest tests/test_database_tls.py tests/test_database_tls_live.py -q
flask db upgrade
pytest app/features tests --ignore-glob='*selenium*' --cov=app --cov-fail-under=93 -q
```

Las pruebas live se omiten en un entorno sin esa red explícita; las unitarias
se ejecutan normalmente en CI. El ensayo live cubre para aplicación y CLI:
SQL con TLS verificado, CA desconocida, nombre incorrecto, servidor sin TLS
y compatibilidad local sin TLS. No se conectan a filess.io ni a Render.

## Resultado local del 10/12/2026

- 20 casos específicos correctos: 10 unitarios y 10 live, con ambos clientes.
- Suite completa sin Selenium sobre MariaDB con TLS verificado: **1116 passed,
  10 skipped en 245,47 s**, cobertura **97,35 %** (mínimo 93 %). Los 10 casos
  live se omiten en esa segunda ejecución y ya habían pasado explícitamente.
  Se observa un ResourceWarning de SQLite en featuremodel, sin fallos.
- Migraciones de una base vacía hasta `004`, consultas autenticadas y
  diagnóstico por variables y por archivo privado correctos: TLS 1.3,
  `TLS_AES_256_GCM_SHA384`, MariaDB 10.7.4 de ensayo.
- Imagen `Dockerfile.render` construida y arrancada mediante su entrypoint
  sobre otra base TLS vacía: migraciones `004`, Gunicorn y `/health` HTTP 200.
  El diagnóstico incluido en esa imagen confirma el cifrado y la identidad.
- Black, isort, Flake8 y validación de sintaxis del wrapper correctos.

Estos ensayos se complementan con la comprobación autenticada de filess.io
registrada arriba. Sigue pendiente activar y verificar la sesión de la
aplicación de Render tras la integración y entrega.

Referencias: [cliente MariaDB](https://mariadb.com/docs/server/clients-and-utilities/mariadb-client/mariadb-command-line-client),
[autenticación de PyMySQL 1.1.1](https://github.com/PyMySQL/PyMySQL/blob/v1.1.1/pymysql/connections.py).
