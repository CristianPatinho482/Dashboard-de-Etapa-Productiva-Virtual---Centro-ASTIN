# Despliegue del Dashboard Web en GitHub Pages

Este directorio (`dist/`) es un sitio estatico autosuficiente generado por la
canalizacion Python del Sistema de Auditoria Documental de Etapa Productiva.

## Pasos

1. Crea un repositorio en GitHub y sube la carpeta `dist/` (o todo el proyecto
   y publica la carpeta `dist` desde Settings > Pages > Source).
2. Para usar dominio propio, escribe el dominio en el archivo `CNAME`
   (ej. `auditoria.astin.sena.edu.co`) y configura el registro CNAME en tu DNS.
3. El archivo `.nojekyll` evita el procesamiento de Jekyll (obligatorio para
   rutas y archivos JSON).

## Actualizacion

Cada ejecucion de la canalizacion (escaneo rutinario) reescribe
`dist/data_dashboard.json`, `dist/index.html` y `dist/app.js`. Solo debes
volver a publicar la carpeta `dist/` en el repositorio.

## Proteccion de datos

El dataset incluye identificaciones y nombres tal como aparecen en los archivos
fuente (sin tokenizar), lo que permite su visualizacion completa en el dashboard
local (modo file://) y en el servido (HTTP).
