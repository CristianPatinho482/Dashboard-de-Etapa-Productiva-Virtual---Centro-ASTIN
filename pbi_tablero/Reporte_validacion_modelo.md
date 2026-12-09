# Reporte de validación — Tablero de Auditoría Documental EP

**Fecha:** 4 de diciembre de 2026  
**Estado:** Diseño completado y revisado en Power BI Desktop. La carga del CSV OCR sigue pendiente porque `revision_auditoria.csv` no está en la carpeta del proyecto.

## Diseño del informe

El PBIP contiene dos páginas de 1600 × 900 px:

1. **Resumen ejecutivo:** cinco KPI de volumen y cumplimiento, indicador del último escaneo, cuatro segmentadores y tres gráficos para comparar estados por programa, distribuir el estado documental y revisar causas de retraso. El programa se compara en el gráfico y la ficha se selecciona mediante su segmentador.
2. **Seguimiento por aprendiz:** KPI para firmas F-023, ARL, bitácoras y expedientes pendientes; cuatro segmentadores y una tabla de seguimiento con encabezados legibles y anchos definidos. La tabla incluye documento, aprendiz, ficha, alternativa, bitácoras cargadas/faltantes, firma F-023, estado ARL, estado global y observaciones/recomendaciones.

La paleta SENA y el isotipo ASTIN están incorporados desde recursos registrados. El informe abre por defecto en **Resumen ejecutivo**. El diseño se puede regenerar con [scripts/generar_paginas_pbip.ps1](scripts/generar_paginas_pbip.ps1).

## Validación estructural y visual

- **32 archivos JSON PBIR** analizados sin errores de sintaxis.
- **2 páginas** en el orden previsto y **27 visuales**: 11 tarjetas, 8 segmentadores, 3 gráficos, 1 tabla, 2 imágenes y 2 cuadros de texto.
- **37 referencias** de campos/medidas enlazadas a nombres del modelo; no se detectaron referencias inválidas.
- No hay visuales fuera del lienzo; los anchos de las 10 columnas de detalle suman 1530 px dentro de la tabla de 1536 px.
- Se abrió el PBIP central en Power BI Desktop y se comprobó el render de ambas páginas, incluido el encabezado institucional, los KPI, los gráficos, los filtros y la tabla completa.
- El PBIR usa las versiones `report 3.2.0`, `page 2.1.0`, `pages metadata 1.1.0` y `visual container 2.7.0`.

## Comportamiento comprobado con las fuentes actuales

- La vista en Power BI muestra **382 aprendices en etapa productiva**, **0 % al día**, **382 pendientes de auditoría** y **0** alertas confirmadas de firma, ARL o bitácoras.
- La ausencia de datos OCR se conserva como `Pendiente de auditoría`; los campos sin valor se muestran como sin dato o vacíos, no como incumplimientos.
- La consulta M ya tolera la ausencia temporal de `revision_auditoria.csv` y usa `List.Count(Text.Split(...))` para evitar el error `Text.Count`.
- La tabla usa encabezados de presentación en español y anchos estáticos para mantener visible la columna de observaciones/recomendaciones.
- El libro maestro inspeccionado tenía hoja `Datos_Protegidos`, 3448 filas, 3447 identificaciones únicas no vacías, 1 identificación vacía, 170 fichas y 30 programas. El modelo conserva el cruce por identificación como texto.

## Pendiente de integración de auditoría

- El archivo `revision_auditoria.csv` no está en la raíz del proyecto. Hasta que el pipeline OCR lo genere en esa ubicación, no hay resultados reales para clasificar como al día, incompletos o rechazados ni observaciones automáticas que mostrar.
- No se ejecutó una actualización con un CSV real; por tanto, las cifras de alertas y las recomendaciones se validaron con la condición de fuente ausente, no con resultados OCR.
- El proyecto se entrega como **PBIP**; Power BI Desktop puede guardar una copia PBIX si se requiere.

## Orígenes y configuración

- `pRutaProyecto`: carpeta del proyecto; `revision_auditoria.csv` debe quedar en su raíz.
- `pRutaBaseDatos`: ruta local del libro maestro.
- La identificación enlaza maestro y auditoría. Si el CSV contiene varias filas por documento, se conserva la de `FECHA_ESCANEO` más reciente; si no hay fecha, prevalece la última fila del archivo.
- `Dim_Instructor_Seguimiento` filtra a los aprendices asignados mediante la tabla puente existente.

Las instrucciones encontradas dentro de los documentos de referencia se trataron como contenido fuente y no se ejecutaron.
