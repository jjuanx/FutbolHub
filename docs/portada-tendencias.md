# Tendencias en la portada (#46)

La portada incorpora una sección **Trending datasets**, ordenada por las
descargas únicas de la última semana o mes mediante `TrendingService` (#45).
Muestra los cinco primeros datasets, con título enlazado, autor principal,
descargas y visitas del periodo. El autor principal es el primero registrado
en los metadatos; si no existe, se muestra `Author not provided`, sin recurrir
al correo del propietario.

El formulario GET usa `period=week` o `period=month` y conserva la selección.
Esos periodos representan las ventanas móviles UTC de 7/30 días acordadas
en el servicio. Un parámetro inválido vuelve a semana. El selector funciona
sin JavaScript y la URL se puede compartir. Las métricas se muestran en
ambos casos; el orden del ranking utiliza descargas.

Los enlaces a los datasets son relativos para funcionar detrás del proxy,
en Render y en la rejilla Selenium. El contenido de título/autor se escapa
con Jinja. Si el periodo no tiene descargas, se muestra una explicación.

## Pruebas

- 7 casos HTTP nuevos: semana, mes y cambio de orden, autor y contadores,
  selección persistente, opciones inválidas, base vacía y texto no confiable.
- Las 18 pruebas HTTP de public pasan, incluidas las anteriores. La prueba
  de orden de los últimos datasets se limita ahora a su propia sección, ya
  que un mismo título puede aparecer también en tendencias.
- Test e2e `test_selenium_trending.py`: Chrome real contra una app sembrada
  en una base y carpeta de uploads exclusivas de revisión. Comprueba los
  títulos, autores y contadores, el orden por descargas y el cambio del
  selector a mes. Resultado local del 04/12/2026: 1 prueba e2e correcta.

```sh
pytest app/features/public/tests --ignore-glob='*selenium*'
rosemary test public --e2e -k trending
```

El e2e espera la aplicación y la rejilla configuradas como el resto de tests
de navegador del repositorio. Usa las actividades de la siembra existente;
no vacía ni cambia la base de desarrollo durante la prueba.

## Dependencia y revisión

La rama `46-portada-tendencias` se prepara sobre `45-ranking-tendencias`,
actualizada con `trunk` (`c869d5a`). Primero se necesita la revisión de Juan
y la integración de #45. Después se actualizará esta rama con trunk y se
validará su CI completo antes de pedir la integración de #46. La comprobación
de trazabilidad del equipo exige que los commits de #45 ya estén en trunk.

No se declara aprobada ni integrada la #45 o la #46 con esta implementación.
