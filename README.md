<div style="text-align: center;">
  <img src="app/static/img/logos/logo-light.svg" alt="FutbolHub">
</div>

# FutbolHub

[![Commits](https://github.com/jjuanx/FutbolHub/actions/workflows/CI_commits.yml/badge.svg)](https://github.com/jjuanx/FutbolHub/actions/workflows/CI_commits.yml)
[![Lint](https://github.com/jjuanx/FutbolHub/actions/workflows/CI_lint.yml/badge.svg)](https://github.com/jjuanx/FutbolHub/actions/workflows/CI_lint.yml)
[![Pytest](https://github.com/jjuanx/FutbolHub/actions/workflows/CI_pytest.yml/badge.svg)](https://github.com/jjuanx/FutbolHub/actions/workflows/CI_pytest.yml)

Repositorio de datasets de resultados de partidos de fútbol en formato CSV integrado con Zenodo/fakenodo siguiendo principios de Ciencia Abierta — Evolución y Gestión de la Configuración (EGC 2026-2027).

## Documentación y Diario del Equipo

- **Diario del equipo (Wiki de GitHub):** [github.com/jjuanx/FutbolHub/wiki](https://github.com/jjuanx/FutbolHub/wiki) *(espejo versionado en [`docs/wiki/Home.md`](docs/wiki/Home.md))*
  - [Acta Fundacional](docs/wiki/Acta-Fundacional.md) ([PDF firmado](docs/FutbolHub%20-%20Acta%20fundacional%20v2%20corregida.pdf))
  - [Actas de reunión](docs/wiki/Acta-2026-11-09-Seguimiento-1.md) y [Plantilla de acta](docs/wiki/Plantilla-Acta-Reunion.md)
  - [Decisiones del equipo](docs/wiki/Decisiones.md)
  - [Registro de incumplimientos](docs/wiki/Incumplimientos.md)
- **Guía de contribución y criterios de calidad:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Preparación de la defensa (guion, demo, reparto y trazabilidad):** [docs/defensa/](docs/defensa/README.md)
- **Proyecto base (UVLHub, DiversoLab):** [docs.uvlhub.io](https://docs.uvlhub.io/)

## Despliegue en Render

La configuración del servicio está en [`render.yaml`](render.yaml). La
[guía de puesta en marcha](docs/despliegue-render.md) detalla la base de datos
externa, las variables y las comprobaciones de la issue #8.

**Aplicación pública:** [futbolhub.onrender.com](https://futbolhub.onrender.com).
El 30/11/2026 se verificó su respuesta HTTPS 200. Las migraciones y el arranque
del primer despliegue constan en las [evidencias](docs/evidencias/render-2026-11-30.md).

## Cómo contribuir (equipo FutbolHub)

Antes de empezar una issue, lee la [guía de contribución](CONTRIBUTING.md): ramas
y commits (EGCFlow), revisión en la issue sin pull requests, lista de
comprobación de integración en `trunk`, y criterios de revisión de código y de
diseño de pruebas.
