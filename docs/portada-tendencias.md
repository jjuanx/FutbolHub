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
- La suite de public sin Selenium contiene 20 casos: 17 de integración HTTP
  y 3 de servicio, incluidos los anteriores. El recuento inicial de 18
  incluía servicio y era anterior a los dos casos de la ruta retirada (#58).
  La prueba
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

La #45 fue aprobada por Juan María el 08/12/2026 e integrada en `trunk`
mediante `e1c70e3`. Esta rama incorpora esa integración y los cambios de
Selenium de #53, importación de GitHub y pruebas de carga de #55. También
se incorpora la retirada del CD de #58, integrada en `1e28944`.

La dependencia del ranking ya está integrada: los commits ajenos de #45
pertenecen ahora a `trunk`, como exige el control de trazabilidad. Se ejecuta
el CI completo de esta combinación, incluido el e2e de la sección, antes de
pedir la revisión de #46. Juan aprueba `401c4f3` el 09/12/2026 en la issue.
Se incorpora después `trunk` con los entornos verificados de #10 (`7c6e2d2`),
sin conflictos. La integración espera el CI de esta combinación.

La comprobación local del 08/12/2026 vuelve a ejecutar el selector en Chrome
real con una base nueva, migrada hasta `004` y sembrada desde cero: 1 e2e
correcto. Los servicios temporales de esa comprobación se han detenido.
