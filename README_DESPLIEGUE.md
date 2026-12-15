# Despliegue del Dashboard Web en GitHub Pages

El dashboard estático (`index.html`, `app.js`, `data_dashboard.json` y `assets/`)
se genera en la raíz del repositorio. Un workflow de GitHub Actions publica
**solo esos archivos**, no el código fuente ni los CSV internos.

## Configuración (una sola vez)

1. En GitHub: Settings > Pages > Build and deployment > Source: **GitHub Actions**.
2. El workflow `.github/workflows/pages.yml` se ejecuta en cada push a `main` y
   también puede lanzarse manualmente desde la pestaña Actions.
3. Para dominio propio, escribe el dominio en el archivo `CNAME` y configura el
   registro DNS correspondiente.
4. El archivo `.nojekyll` evita el procesamiento de Jekyll.

## Actualización

Cada ejecución de la canalización (escaneo rutinario) reescribe
`data_dashboard.json`, `index.html` y `app.js` en la raíz. Al hacer commit/push,
el workflow prepara un artefacto con esos archivos y sus activos y lo despliega.

## Protección de datos

El artefacto publicado contiene únicamente el dashboard y sus activos. Los
archivos internos (`main.py`, `config.json`, `output/`, `logs/`, `tests/`) no se
publican en el sitio.

El dataset incluye identificaciones y nombres reales porque el tablero es de uso
interno de la Coordinación Académica. El repositorio es público: cualquier
persona con la URL puede consultar el dashboard. Si los datos deben restringirse,
usa un repositorio privado con GitHub Enterprise o un hosting con autenticación.
