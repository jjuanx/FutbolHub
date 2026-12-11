# Checklist de preparación de la demo (#14)

Lista para dejar la demo lista antes de grabar el vídeo, del ensayo y de la
defensa. Acompaña al [guion de la demo](guion-demo.md). Marca cada punto en tu
copia o en el comentario del ensayo; no marques nada que no hayas comprobado
tú.

## 1. Decidir el entorno (responsable: Manuel, con Juan Pozo)

- [ ] **1.0.0 desplegada** (issue #13): `https://futbolhub.onrender.com/health`
      devuelve `status: ok` y un `commit` igual al SHA de la etiqueta `1.0.0`
      (`git rev-list -n 1 1.0.0`). El 10/12/2026 sigue siendo `fc64fb2` (0.2.0).
- [ ] **Panel de Render revisado** (solo lo puede ver quien tenga acceso):
      ¿están `ZENODO_API_URL` y `ZENODO_ACCESS_TOKEN`? `render.yaml` no los
      define. Sin la primera, producción usa `https://zenodo.org/api/deposit/depositions`
      (`app/features/zenodo/settings.py`). No se anota el valor del token en ningún
      sitio.
- [ ] **Prueba de publicación en Render** con un usuario de prueba: subir un
      dataset pequeño y mirar si aparece en «My datasets» con DOI o en
      «Unsynchronized datasets». Si queda sin sincronizar, los tramos 1 y 4 se
      hacen en local. Borrar o ignorar el dataset de prueba después.
- [ ] **Decisión anotada** en la issue #14: demo en Render (plan A) o en local
      (plan B), y qué tramos van en cada uno. Desde la 1.0.1 (#62) Fakenodo
      también está en Render, así que el tramo 2 se puede hacer allí.
- [ ] No se despliega (no se integra en `main`) **después** de preparar los
      datos en Render: los ficheros subidos viven en el sistema de ficheros del
      contenedor y el plan gratuito **no los conserva** entre despliegues ni
      reinicios (`docs/despliegue-render.md`, apartado 3). Un despliegue deja
      los datasets sin sus CSV.

## 2. Datos y usuarios

### 2.1 Local (plan B y vídeo)

- [ ] `.env` copiado de `.env.docker.example` (no se sube nunca). Debe
      contener `ZENODO_API_URL=http://127.0.0.1:5000/fakenodo/api/deposit/depositions`
      y `FLASK_ENV=development`.
- [ ] Entorno arrancado desde cero para tener datos sembrados:
      ```bash
      docker compose -f docker/docker-compose.dev.yml down -v
      docker compose -f docker/docker-compose.dev.yml up -d --build
      ```
      La app queda en `http://localhost`. El entrypoint de desarrollo migra y
      ejecuta `rosemary db:seed -y` si la base está vacía. Con `down -v` se
      pierde la base local anterior: avisar si alguien tiene datos que quiera
      conservar.
- [ ] `http://localhost/fakenodo/health` responde `{"service": "fakenodo", "status": "ok"}`.
- [ ] Usuarios sembrados (solo desarrollo): `user1@example.com` y
      `user2@example.com`, contraseña `1234`. Para la demo se usa **un
      usuario con nombre y apellidos en su perfil**, porque el autor del
      dataset sale del perfil.
- [ ] Portada con «Trending datasets»: los datasets sembrados traen descargas
      y visitas de los últimos 30 días (`DatasetActivitySeeder`). Cambiar entre
      «Last 7 days» y «Last 30 days» cambia el orden.
- [ ] `http://localhost/explore` lista los cuatro datasets de fútbol sembrados
      (LaLiga 2024-25, LaLiga 2023-24, Premier League 2024-25, Serie A 2023-24).

### 2.2 Render (plan A)

- [ ] Desde la 1.0.1 (#62) Render siembra la base al arrancar si faltan los
      usuarios de ejemplo: `user1@example.com` y `user2@example.com`
      (contraseña `1234`) y los cuatro datasets de fútbol. Comprobar que
      `https://futbolhub.onrender.com/explore` los lista.
- [ ] `https://futbolhub.onrender.com/fakenodo/health` responde 200.
- [ ] **No desplegar** en las horas previas a la defensa: cada despliegue o
      reinicio borra el disco del plan gratuito y, con él, lo que se haya
      subido en Render (los datasets sembrados se recuperan solos).
- [ ] Servicio **despierto**: abrir `/health` unos minutos antes y, desde
      que se suban datos para la demo, cada menos de 15 minutos. El plan
      gratuito se duerme tras un rato sin tráfico, la primera carga tarda y
      al dormirse se pierde lo subido.
- [ ] Para el ranking de tendencias hacen falta descargas **únicas** en los
      últimos 7 o 30 días: descargar cada dataset desde navegadores o ventanas
      de incógnito distintos (una cookie por ventana) y con distinto número de
      veces para que el orden se vea.
- [ ] Datasets creados **después** del último despliegue (apartado 1) y no
      antes.

### 2.3 Ficheros de la demo

Se generan desde la raíz del repositorio a partir de los CSV de
`app/features/dataset/csv_examples/` (resultados reales; el README de esa
carpeta dice de dónde salen). Solo usa la biblioteca estándar y no toca la
aplicación. Guardar la carpeta fuera del repositorio.

```python
import sys
import zipfile
from pathlib import Path

EJEMPLOS = Path("app/features/dataset/csv_examples")
SALIDA = Path(sys.argv[1] if len(sys.argv) > 1 else "futbolhub-demo")
CABECERA = "jornada,fecha,local,visitante,goles_local,goles_visitante"

SALIDA.mkdir(parents=True, exist_ok=True)
ida = (EJEMPLOS / "laliga_2024_25_ida.csv").read_text(encoding="utf-8")
vuelta = (EJEMPLOS / "laliga_2024_25_vuelta.csv").read_text(encoding="utf-8")
premier = (EJEMPLOS / "premier_league_2024_25.csv").read_text(encoding="utf-8")

# Los dos CSV buenos: v1.0 sube la ida; la v2.0 añade la vuelta.
(SALIDA / "laliga_2024_25_ida.csv").write_text(ida, encoding="utf-8")
(SALIDA / "laliga_2024_25_vuelta.csv").write_text(vuelta, encoding="utf-8")

# La ida con un error: goles locales negativos en la fila 2.
filas = ida.splitlines()
campos = filas[1].split(",")
campos[4] = "-1"
filas[1] = ",".join(campos)
(SALIDA / "laliga_2024_25_ida_CON_ERROR.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")

# CSV roto para el ZIP: fecha con otro formato, equipo contra sí mismo, goles que no son números.
roto = f"{CABECERA}\n1,15/08/2024,Sevilla FC,Sevilla FC,x,1\n"

# ZIP correcto: dos CSV válidos y un fichero que no es CSV (se ignora).
with zipfile.ZipFile(SALIDA / "zip_correcto.zip", "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("laliga_2024_25_ida.csv", ida)
    zf.writestr("laliga_2024_25_vuelta.csv", vuelta)
    zf.writestr("LEEME.txt", "Fichero que no es CSV: se ignora.")

# ZIP con problemas: un CSV válido, uno roto y una entrada con ruta peligrosa (zip slip).
with zipfile.ZipFile(SALIDA / "zip_con_problemas.zip", "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("premier_league_2024_25.csv", premier)
    zf.writestr("roto.csv", roto)
    zf.writestr("../evil.csv", f"{CABECERA}\n")
    zf.writestr("LEEME.txt", "Fichero que no es CSV.")

for fichero in sorted(SALIDA.iterdir()):
    print(f"{fichero.stat().st_size:>9}  {fichero}")
```

Guardado como `crear_ficheros_demo.py` fuera del repositorio y ejecutado con
`python3 crear_ficheros_demo.py ~/futbolhub-demo` desde la raíz del repo, deja:

| Fichero | Para qué | Resultado esperado |
|---|---|---|
| `laliga_2024_25_ida_CON_ERROR.csv` | Tramo 1: CSV con un error | Rechazado con «Fila 2 (columna 'goles_local'): Los goles locales no pueden ser negativos (-1).» |
| `laliga_2024_25_ida.csv` | Tramo 1: CSV correcto (v1.0). 190 partidos y 20 equipos | Aceptado |
| `laliga_2024_25_vuelta.csv` | Tramo 4: fichero nuevo de la v2.0. 190 partidos y 20 equipos | Aceptado; con la ida, 380 partidos |
| `zip_con_problemas.zip` | Tramo 3: ZIP con un CSV roto y una ruta peligrosa | ZIP rechazado entero; `roto.csv` y `../evil.csv` en Rejected, `premier_league_2024_25.csv` en Not imported, `LEEME.txt` en Skipped |
| `zip_correcto.zip` | Tramo 3: ZIP bueno | Ida y vuelta en Imported, `LEEME.txt` en Skipped |

Los resultados esperados del CSV con error y de la ida y la vuelta se
comprobaron con `app/features/dataset/csv_validator.py`. El informe de los ZIP
se deduce del código y de las pruebas de `test_service.py`
(`not_imported`, `zip slip`); **hay que probar los dos ZIP en la app** antes de
ensayar.

- [ ] Carpeta `futbolhub-demo` creada y los cinco ficheros probados en la app.
- [ ] Un ZIP con `../evil.csv` se crea con `zipfile` como arriba: los
      compresores habituales (Finder, Explorador de Windows, `zip`) no suelen
      permitir guardar una ruta con `..`, así que no sirve comprimir a mano.
- [ ] Opcional: un repositorio público pequeño de demo con una carpeta de CSV
      válidos, para la importación de GitHub. Si no, se usa
      `https://github.com/jjuanx/FutbolHub`, rama `main`, carpeta
      `app/features/dataset/csv_examples` (los cinco CSV son válidos). No
      importar el repositorio entero: incluye CSV de prueba inválidos
      (`app/features/dataset/tests/csv_examples/`) y rechazaría todo.
- [ ] Datos del formulario de la demo apuntados en una tarjeta:

| Campo | Valor |
|---|---|
| Title | `LaLiga 2024-25 (demo)` |
| Description | `Resultados de la primera vuelta de LaLiga 2024-25` |
| Competition | `LaLiga` |
| Country | `España` |
| Season | `2024-25` |
| Number of teams | `20` |
| Source of the data | `https://github.com/openfootball/football.json` |
| Tags | `futbol, laliga, 2024-25` |

## 3. Comprobaciones por tramo (cada miembro, el suyo)

Cada uno ejecuta su tramo completo, cronometrado, **dos veces** antes del
ensayo: una para aprender el orden de clics y otra para ajustarse al tiempo.

- [ ] **Juan María (tramo 1).** Se ve el error con fila y motivo; el dataset
      se crea con DOI; `v1.0`; editar el título deja `v1.1`, el mismo DOI y una
      fila en «Change history». Apuntados el DOI y el `id` del dataset.
- [ ] **Manuel (tramo 2).** «Repository record» abre el depósito; se ven
      `files`, `doi` y `conceptdoi`. Ranking de la portada con datos en semana
      y mes. `ZENODO_API_URL` a la vista sin mostrar ningún token ni valor
      sensible del `.env` (preparar un `.env` de ejemplo para la pantalla).
- [ ] **Nicolás (tramo 3).** Los dos ZIP dan el informe esperado; la importación
      de GitHub responde en menos de 40 s. Si GitHub falla, el plan B es un
      vídeo corto de la importación guardado.
- [ ] **Alejandro (tramo 4).** «New version» disponible (el dataset tiene
      concepto). Publicada la v2.0 con DOI nuevo y mismo concept DOI. DOI y
      concept DOI de la v1 y la v2 anotados. Lista de
      versiones visible y DOI antiguo abriendo su versión (#36).
- [ ] **Roberto (tramo 5).** La URL de ejemplo da los mismos resultados en otra
      pestaña; el equipo de la búsqueda existe en los datos. Nombre exacto
      probado (`Sevilla FC`).
- [ ] **Juan Pozo (tramo 6).** Contador antes y después con la ventana de
      incógnito, pulsando «Descargar CSV»; «Exportar JSON» descarga el fichero;
      `/api/v1/datasets/<id>/stats` con los totales; `/health` con
      el SHA de `1.0.0`; CI de `main` en verde; release `1.0.0` publicada.

## 4. Antes de grabar o defender

- [ ] **Hoja de evaluación** impresa, rellena y firmada por todo el equipo
      (se entrega en los primeros 5 minutos de la defensa).
- [ ] Cada miembro tiene el sistema instalado y arrancando en su equipo
      (local o contenedor).
- [ ] Una sola persona controla el navegador de la demo en cada tramo; el resto
      no toca nada.
- [ ] Navegador limpio: perfil de demo, sin otras pestañas, sin marcadores
      personales, zoom al 110 o 125 % para que se lea, modo no molestar activado.
- [ ] Pestañas abiertas en este orden y con sesión iniciada: portada,
      «Upload dataset», «My datasets», `/explore`, `/api/v1/datasets/`,
      `/health`.
- [ ] No salen en pantalla: tokens, contraseñas, `.env` reales, el Deploy Hook,
      correos personales.
- [ ] Tarjeta de apuntes (un papel o un fichero abierto fuera de pantalla):
      DOI de la v1.1, DOI de la v2.0, DOI de concepto, `id` de los datasets y los
      datos del formulario.
- [ ] Si se graba: resolución de pantalla fija, micrófono probado y un
      cronómetro visible solo para quien habla.
- [ ] Plan B a mano: una grabación del entorno local y capturas de cada
      tramo, por si Render o GitHub fallan.

## 5. Si algo falla

| Fallo | Qué hacer |
|---|---|
| Render tarda en responder | Abrir `/health` y esperar; mientras, empezar por el tramo 5, que solo lee |
| Render no publica con DOI | Cambiar a local para los tramos 1, 2, 4 y 6; ver `guion-demo.md`, apartado 0 |
| Fakenodo no responde en local | `docker compose ... restart web` y `curl http://localhost/fakenodo/health` |
| Los datasets de Render no tienen ficheros | Hubo un despliegue después de crearlos: volver a subirlos |
| El contador no sube | Es el mismo navegador: usar incógnito u otro navegador |
| Importar de GitHub falla | Usar el vídeo guardado y decir qué error era; probar `zip_correcto.zip` |
| Pregunta individual que no se sabe | Decir qué se sabe, dónde está el código y a quién del equipo pertenece (acta, sección 6, norma 6) |

## 6. Ensayo y registro en el diario

Criterio de aceptación de #14: ensayo completo hecho y registrado en el
diario. Se registra como acta en la wiki, con la
[plantilla de acta](../wiki/Plantilla-Acta-Reunion.md), y se enlaza desde #14.
Contenido mínimo:

- Fecha, hora, quién asistió y en qué entorno (Render o local, con el SHA de
  `/health`).
- Tiempo real de cada tramo frente al previsto (95 s) y total.
- Qué falló y qué se cambió (por ejemplo, el recorte aplicado).
- Preguntas individuales que se hicieron y quién no supo responder.
- Decisiones: entorno de la defensa y orden definitivo.

Propuesta de fechas (a decidir por el equipo): ensayo técnico el viernes
11/12 con Render ya en la 1.0.0 y ensayo completo y cronometrado el domingo
13/12 o la mañana del 14/12.
