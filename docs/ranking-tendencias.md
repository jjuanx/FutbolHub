# Ranking de datasets en tendencia (#45)

## Servicio para la portada

Dentro de una petición o contexto de aplicación Flask:

```python
from app.features.dataset.trending import TrendingService

ranking = TrendingService().rank(metric="downloads", period="week", limit=5)
for entry in ranking:
    title = entry.dataset.ds_meta_data.title
    authors = entry.dataset.ds_meta_data.authors
    downloads = entry.downloads
    views = entry.views
```

Cada resultado es un `TrendingDataset` con el objeto del dataset y **ambos
contadores del periodo**. La selección de la métrica determina el orden.
Los metadatos y autores están cargados para que la portada pueda utilizarlos
sin una consulta por cada resultado. La sección y su selector de periodo
se implementan en #46; aquí se entrega el servicio que utilizará.

## Criterios propuestos

- `metric`: `downloads` o `views`; por defecto `downloads`.
- `period`: `week` son los últimos **7 días**, `month` los últimos **30 días**.
  Son ventanas móviles en UTC, no semanas ni meses del calendario.
- Se captura un instante final una sola vez. Ambos límites son inclusivos:
  `[ahora - periodo, ahora]`. Las fechas futuras quedan fuera.
- Se incluyen datasets publicados (DOI no nulo ni vacío), tanto UVL como
  fútbol. Se omiten los que tienen cero registros de la métrica elegida.
- Orden: contador elegido descendente y, en caso de empate, id del dataset
  ascendente. `limit` vale 5 por defecto y admite enteros entre 1 y 100.
- Una base vacía o sin actividad relevante devuelve `[]`. Las opciones
  inválidas producen `ValueError` antes de consultar la base.
- El argumento opcional `now` permite reproducir las pruebas. Un datetime
  con zona se convierte a UTC; uno sin zona se interpreta como UTC, igual que
  las fechas guardadas en MariaDB.

Se cuentan filas de `DSDownloadRecord` y `DSViewRecord`, siguiendo el criterio
existente por combinación de usuario/anónimo y cookie. El periodo se aplica
a la fecha del registro único: volver a descargar con la misma combinación
no genera una actividad nueva en otro mes. No se reinicia la deduplicación
al cambiar de periodo. Los registros de distintos datasets se mantienen
separados.

Las dos métricas se agregan en SQL antes de unirlas con los datasets. Así,
dos descargas y tres visitas siguen siendo dos y tres, sin multiplicarse por
el join ni cargar todos los registros individuales en Python. El servicio
utiliza `BaseDataset` para incluir también los datasets de fútbol.

## Coordinación con #43 y #44

Se reutilizan sus mismas tablas y semántica. El servicio y su repositorio
están en módulos `trending.py` y `trending_repository.py` para que #43 y #44
puedan integrar sus cambios en `services.py` y `repositories.py` sin solapar
los bloques del ranking. No requiere métodos nuevos de esas dos ramas:
la dependencia de #45 es #16, que ya está integrada.

Los criterios de ventana, desempate y publicación fueron aprobados por Juan
María en la revisión de #45 del 08/12/2026, sobre `dd8c113`.

## Validación

```sh
pytest app/features/dataset/tests/test_trending_service.py \
       app/features/dataset/tests/test_trending_unit.py \
       --cov=app.features.dataset.trending \
       --cov=app.features.dataset.trending_repository --cov-report=term-missing
```

Validación local del 04/12/2026 en MariaDB 10.7.4: **30 pruebas correctas y
100 % de cobertura de líneas de los dos módulos nuevos**. Black, isort y
flake8 correctos. Las pruebas tienen markers `service` y `unit` y cubren
ambas métricas, ambas ventanas, registros dentro/fuera y en sus extremos,
fechas futuras, zona horaria, falta de actividad, borradores, límites de
resultados, empates, UVL/fútbol y carga de título/autores.

La revisión de Juan María del 08/12/2026 es favorable. Se ha actualizado la
rama con `trunk` (`32c3aef`), sin conflictos; la integración queda condicionada
a que las comprobaciones de esa combinación terminen en verde.
