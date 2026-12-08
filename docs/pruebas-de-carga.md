# Pruebas de carga de FutbolHub (Locust)

FutbolHub utiliza **Locust** para ejecutar pruebas de carga sobre los flujos reales del dominio de fútbol y comprobar que la aplicación responde dentro de unos umbrales razonables de tasa de fallos y latencia (`p95`).

---

## 1. Escenarios cubiertos

Cada feature expone su `locustfile.py` en `app/features/<feature>/tests/locustfile.py`:

| Feature | Escenarios cubiertos |
|---------|----------------------|
| `explore` | Página `/explore`, búsquedas por `POST /explore` con filtros de dominio (`competition`, `season`, `country`, `team`), filtros avanzados (`tags`, `author`, `min_matches`, `max_matches`, `min_teams`, `max_teams`) y apertura de **URLs compartibles** (`GET /explore?...` en HTML y `format=json`). |
| `dataset` | Página del dataset de fútbol (`/doi/<football-doi>/` con clasificación), listado propio (`/dataset/list`), estadísticas (`/api/v1/datasets/<id>/stats`), **descarga** de paquete ZIP (`/dataset/download/<id>`) y de CSV (`/file/download/<id>`), y **subida** con validación y limpieza de un fichero **CSV** y de un **ZIP** (`/dataset/file/upload` + `/dataset/file/delete`). |
| `resultsfile` | Ruta `/resultsfile` y consulta de temporadas de fútbol sembradas (`/doi/<football-doi>/`). |
| `hubfile` | Visualización (`/file/view/<id>`) y descarga (`/file/download/<id>`) de ficheros CSV de fútbol y UVL descubiertos dinámicamente. |
| `public` | Portada `/` (últimos datasets y contadores globales) y endpoint de salud `/health`. |
| `auth`, `profile`, `team` | Login/registro, perfil de usuario y página de equipo. |

> Se ha retirado `app/features/flamapy/tests/locustfile.py` porque el análisis SAT/ANTLR de modelos UVL ya no representa el tráfico principal de FutbolHub.

---

## 2. Cómo lanzarlo en local con `rosemary locust`

### Requisitos previos
1. Arrancar la aplicación y la base de datos (por ejemplo, con Docker):
   ```bash
   docker compose -f docker/docker-compose.dev.yml up -d
   ```
2. Asegurarse de que la base de datos está migrada y sembrada con los datasets de ejemplo de fútbol:
   ```bash
   rosemary db:seed
   ```

### Ejecutar Locust de forma interactiva (interfaz web en `http://localhost:8089`)

```bash
# Todas las features del proyecto (descubiertas por splent_framework)
rosemary locust

# Solo una feature concreta (ejemplos de FutbolHub)
rosemary locust explore
rosemary locust dataset
rosemary locust resultsfile
```

Al abrir **`http://localhost:8089`** en el navegador podrás elegir el número de usuarios concurrentes (`Number of users`), la tasa de arranque (`Spawn rate`) y lanzar la prueba.

Para detener Locust (tanto en Docker como en local/Vagrant):

```bash
rosemary locust:stop
```

### Ejecutar un smoke test en modo *headless* y comprobar umbrales

Si prefieres ejecutar la misma comprobación que corre el CI sin abrir el navegador:

```bash
locust \
  -f "app/features/explore/tests/locustfile.py,app/features/dataset/tests/locustfile.py,app/features/resultsfile/tests/locustfile.py,app/features/hubfile/tests/locustfile.py,app/features/public/tests/locustfile.py" \
  --host http://127.0.0.1:5000 \
  --headless \
  --users 5 \
  --spawn-rate 2 \
  --run-time 20s \
  --csv locust_report \
  --exit-code-on-error 0 \
  --only-summary

python scripts/check_locust_thresholds.py locust_report_stats.csv \
  --max-failure-rate 1.0 \
  --max-p95-ms 2000
```

---

## 3. Workflow automático en GitHub Actions (`CI_load.yml`)

El workflow [`.github/workflows/CI_load.yml`](../.github/workflows/CI_load.yml) ejecuta un smoke test de carga contra MariaDB 10.7.4 con los datos sembrados (`flask db upgrade` + `rosemary db:seed`):

- **Disparadores:**
  - **Manual (`workflow_dispatch`):** permite ajustar `users`, `spawn_rate`, `run_time`, `max_failure_rate` y `max_p95_ms` desde la pestaña *Actions* de GitHub.
  - **Semanal (`schedule`):** todos los lunes a las 06:00 UTC (`0 6 * * 1`).
  - *Nota:* en GitHub Actions, tanto el botón manual (`workflow_dispatch`) como la programación semanal (`schedule`) se activan únicamente una vez que `.github/workflows/CI_load.yml` llega a la rama por defecto (`main`).
- **Umbrales por defecto:** falla el workflow si la tasa de errores supera el **1.0 %**, si la latencia **p95** supera los **2000 ms**, o si no se registró ninguna petición.
- **Artefactos:** sube `locust_report_*.csv` y `server.log` para inspeccionar los resultados tras cada ejecución.
