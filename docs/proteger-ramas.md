# CI obligatorio y protección de ramas (#56)

## Estado y dependencias

Esta tarea prepara el CD que exige cuatro CI y una política aplicable por
Juan, administrador del repositorio. Requiere integrar #53 (Selenium) y #54
(tests de raíz/cobertura en el job Pytest). Un commit de archivos de Git no
activa una protección del servidor: hay que aplicarla en GitHub y verificarla.
No se declara completada esa parte administrativa ni el ensayo remoto.

Actualización del 09/12/2026: Juan aprueba `51bbe5f`. La rama incorpora
`trunk` (`09dcd86`), incluida #54, integrada en `833aa9b`, y #53.
CONTRIBUTING conserva la sección de cobertura de #54 y la política de #56.
Se comprueban los nombres de los checks y el CI de esta combinación antes
de integrar; la aplicación de las protecciones y el ensayo remoto siguen
pendientes de Juan y no se marcan como realizados.

`CD_render.yml` escucha Commits Syntax Checker, Python Lint, Pytest y
Selenium. El script comprueba los cuatro resultados para el mismo SHA de
main. Selenium ausente, pendiente, cancelado o rojo impide enviar el hook,
aunque los otros tres estén verdes. Las pruebas automatizadas simulan esos
cuatro casos y verifican que no se crea un Deployment ni se llama a Render.

## Política para Juan

Aplicar a **trunk** y **main**, después de integrar y comprobar #53/#54:

- Exigir checks y que el commit incorpore la rama destino actual (`strict: true`).
- Checks obligatorios de GitHub Actions: `Conventional Commits`, `lint`,
  `pytest` y `selenium`. Son los nombres de jobs, no los de workflows.
  Se vuelven a comprobar en los check runs de `09dcd86` el 09/12/2026,
  después de integrar #54: los cuatro conservan esos nombres y son emitidos
  por GitHub Actions (`app_id=15368`). El umbral de cobertura queda dentro
  de Pytest.
- Aplicar las reglas también a administradores; impedir force-push y borrado.
- Conservar merges y revisión en issues de EGCFlow: no exigir PRs ni historia
  lineal, lo que cambiaría el flujo del equipo.

El JSON [ci/branch-protection.json](ci/branch-protection.json) es la política
concreta. Con `gh` autenticado como administrador, Juan puede aplicarlo así:

```sh
gh api --method PUT repos/jjuanx/FutbolHub/branches/trunk/protection --input docs/ci/branch-protection.json
gh api --method PUT repos/jjuanx/FutbolHub/branches/main/protection --input docs/ci/branch-protection.json
```

Guardar y revisar antes cualquier protección existente: el PUT sustituye
esa configuración y debe conservar reglas adicionales del equipo. Si hay
un ruleset equivalente, adaptar esa regla tras comprobar su efecto. Revisar
la respuesta y leer después ambas protecciones con GET. No añadir bypasses
para saltarse un CI rojo.

Alternativa en el panel: Settings → Branches, regla exacta para cada rama,
required status checks con esos cuatro jobs, mantener la rama actualizada,
aplicar a administradores y deshabilitar force-push/borrado.

## Probar el SHA de integración antes de publicarlo

El equipo sigue sin PRs. Crear un merge local genera un SHA nuevo: tener CI
verde en el padre no basta para una rama protegida. Después de la revisión
en la issue, publicar ese mismo merge en la rama de tarea, esperar los cuatro
checks y avanzar la rama protegida al SHA probado. Ejemplo para una tarea N:

```sh
git fetch origin
git switch trunk
git merge --ff-only origin/trunk
git merge --no-ff N-tarea -m 'chore: integrar tarea en trunk (#N)'
git push origin HEAD:N-tarea
# Esperar Conventional Commits, lint, pytest y selenium en ESTE SHA.
git fetch origin trunk
git merge-base --is-ancestor origin/trunk HEAD
# Continuar solo si el comando anterior termina con código 0.
git push origin HEAD:trunk
```

Si trunk avanzó, actualizar y probar la combinación nueva antes del push;
no usar force. El merge conserva el primer padre de trunk. Para main, el PM
prepara de igual forma el commit de entrega en su rama de release y espera
sus checks antes de avanzar main.

El push final a main vuelve a ejecutar los CI en main; el CD espera esas
ejecuciones y no toma los resultados de la rama de tarea/release.

## Evidencia remota pendiente

Juan debe crear una rama temporal de prueba con la misma política, sin usar
main ni trunk para el ensayo. Registrar:

1. Rechazo de un push cuyo SHA tenga un check rojo.
2. Aceptación de un push normal al SHA con los cuatro checks verdes.
3. Rechazo de force-push y borrado bajo la regla.
4. Lectura de las protecciones reales de trunk/main y enlaces a los checks.

Usar una cuenta a la que se aplique la regla, sin bypass. Para limpiar la
rama temporal, el administrador retira solo su protección de prueba y la
borra. Los tests del script comprueban el bloqueo de la llamada a Render;
no se envía un hook real para provocar un despliegue malo. La evidencia real
del CD queda coordinada con la entrega #12 y la #9.

## Referencias oficiales

- [Protección de ramas](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
- [API para actualizar protección](https://docs.github.com/en/rest/branches/branch-protection#update-branch-protection)
- [Comprobaciones obligatorias](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)
