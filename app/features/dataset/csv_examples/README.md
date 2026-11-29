# CSV de ejemplo

Datos para desarrollo, pruebas y demo (#23): resultados **reales** de
temporadas completas (20 equipos, 38 jornadas, 380 partidos).

| Dataset | País | Temporada | Ficheros |
|---------|------|-----------|----------|
| LaLiga | España | 2024-25 | `laliga_2024_25_ida.csv`, `laliga_2024_25_vuelta.csv` |
| LaLiga | España | 2023-24 | `laliga_2023_24.csv` |
| Premier League | Inglaterra | 2024-25 | `premier_league_2024_25.csv` |
| Serie A | Italia | 2023-24 | `serie_a_2023_24.csv` |

Todos los ficheros tienen las mismas columnas, las de la sección 2 del acta
fundacional. LaLiga 2024-25 está repartida a propósito en dos ficheros (jornadas
1-19 y 20-38) para probar un dataset con varios CSV, la opción C de la #15.

`rosemary db:seed` los carga como datasets de fútbol
(`app/features/resultsfile/seeders.py`).

## Fuente

- [openfootball/football.json](https://github.com/openfootball/football.json),
  dominio público (CC0 1.0). De ahí salen la jornada, la fecha, los equipos y el
  marcador final.
- openfootball no traía el marcador de los 10 partidos de la jornada 38 de
  LaLiga 2024-25; se han completado con
  [football-data.co.uk](https://www.football-data.co.uk/).
- Las fechas y el resto de marcadores se contrastaron con football-data.co.uk
  sin diferencias.
