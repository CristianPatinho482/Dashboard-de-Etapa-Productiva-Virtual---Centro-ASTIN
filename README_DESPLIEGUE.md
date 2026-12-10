# Despliegue del Dashboard Web en GitHub Pages

El sitio estatico (index.html + app.js + data_dashboard.json) se genera en la
raiz del repositorio, que es la carpeta publicada por GitHub Pages.

## Pasos

1. Publica el repositorio en GitHub y configura Settings > Pages > Source para
   servir la rama principal desde la raiz (`/`).
2. Para usar dominio propio, escribe el dominio en el archivo `CNAME`
   (ej. `auditoria.astin.sena.edu.co`) y configura el registro CNAME en tu DNS.
3. El archivo `.nojekyll` evita el procesamiento de Jekyll (obligatorio para
   rutas y archivos JSON).

## Actualizacion

Cada ejecucion de la canalizacion (escaneo rutinario) reescribe
`data_dashboard.json`, `index.html` y `app.js` en la raiz del proyecto. No hay
que copiar archivos a otra carpeta: el cambio se publica al hacer commit/push.

## Proteccion de datos

El dataset incluye identificaciones y nombres tal como aparecen en los archivos
fuente (sin tokenizar), lo que permite su visualizacion completa en el dashboard
local (modo file://) y en el servido (HTTP).
