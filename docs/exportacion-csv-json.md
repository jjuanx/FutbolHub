# Descarga en CSV y exportación a JSON (#22)

La página de un dataset de fútbol ofrece dos descargas, públicas como la descarga que ya existía (no hace falta iniciar sesión):

| Botón | Ruta | Contenido |
|---|---|---|
| Descargar CSV | `GET /dataset/download/<id>` | ZIP `dataset_<id>.zip` con los ficheros CSV originales, sin ningún otro fichero de la carpeta del dataset. |
| Exportar JSON | `GET /dataset/download/<id>/json` | `dataset_<id>.json` con metadatos, partidos y clasificación. |

Las dos descargas registran un `DSDownloadRecord` (una vez por usuario o visitante anónimo, dataset y cookie `download_cookie`), de modo que ZIP y JSON desde el mismo navegador cuentan como una sola descarga.

## Formato del JSON

```json
{
  "format_version": 1,
  "metadata": {"id": 10, "title": "...", "competition": "LaLiga", "season": "2024-25", "number_of_matches": 380, "number_of_teams": 20, "files": ["ida.csv"], "...": "..."},
  "matches": [{"jornada": 1, "fecha": "2024-08-15", "local": "Athletic", "visitante": "Getafe", "goles_local": 2, "goles_visitante": 1}],
  "standings": [{"position": 1, "team": "Athletic", "played": 2, "won": 2, "drawn": 0, "lost": 0, "goals_for": 5, "goals_against": 1, "goal_difference": 4, "points": 6, "...": "claves en español"}]
}
```

- `matches` reúne los partidos de todos los CSV del dataset, ordenados por jornada, fecha y equipos.
- `standings` la calcula `StandingsService` (#19), con las reglas del acta: 3 puntos por victoria y 1 por empate; desempate por diferencia de goles, goles a favor y nombre del equipo. Cada fila incluye también las claves en español de `TeamStats.to_dict()`.
- `metadata.number_of_teams` son los equipos que aparecen en los partidos; `metadata.declared_number_of_teams`, los que declaró quien subió el dataset.
- Un dataset sin partidos exporta `matches` y `standings` vacíos.

## Respuestas de error

- Dataset inexistente: 404.
- Dataset que no es de fútbol (UVL): 404 en el JSON; la descarga ZIP sigue sirviendo todos sus ficheros.
- CSV del disco que ya no valida: 422 con un mensaje, sin registrar la descarga.

## Pruebas

```bash
pytest app/features/dataset/tests/test_export_unit.py        # unit
pytest app/features/dataset/tests/test_export_service.py     # service (necesita MariaDB)
pytest app/features/dataset/tests/test_export_integration.py # integration (necesita MariaDB)
```
