# Reporte de validación — Tablero de Auditoría Documental EP

**Fecha de actualización:** 15 de diciembre de 2026  
**Estado:** Modelo ajustado para leer únicamente `revision_auditoria.csv` (sin libro maestro).

## Diseño del informe

El PBIP contiene dos páginas de 1600 × 900 px:

1. **Resumen ejecutivo:** cinco KPI de volumen y cumplimiento, indicador del último
   escaneo, cuatro segmentadores y tres gráficos para comparar estados por programa,
   distribuir el estado documental y revisar causas de retraso.
2. **Seguimiento por aprendiz:** KPI para firmas F-023, ARL, bitácoras y expedientes
   pendientes; cuatro segmentadores y una tabla de seguimiento con documento, aprendiz,
   ficha, alternativa, bitácoras cargadas/faltantes, firma F-023, estado ARL, estado
   global y observaciones/recomendaciones.

La paleta SENA y el isotipo ASTIN están incorporados desde recursos registrados. El
informe abre por defecto en **Resumen ejecutivo** y se puede regenerar con
[scripts/generar_paginas_pbip.ps1](scripts/generar_paginas_pbip.ps1).

## Fuente de datos

- `pRutaProyecto` apunta a la carpeta `pbi_tablero/`, donde el pipeline escribe
  `revision_auditoria.csv`.
- La consulta M de `Fact_Auditoria_Aprendices` lee solo ese CSV; ya no existe el
  parámetro `pRutaBaseDatos` ni la hoja `Datos_Protegidos`.
- El CSV incluye las columnas de contrato de auditoría y las columnas de identidad y
  contexto: `NOMBRE_APRENDIZ`, `PROGRAMA_FORMACION`, `FICHA_FORMACION`,
  `ALTERNATIVA_REGISTRADA`, `FECHA_INICIO_EP`, `FECHA_FIN_EP`,
  `INSTRUCTOR_SEGUIMIENTO`.
- Si el CSV no existe, la consulta devuelve una tabla vacía. Cuando un documento
  aparece repetido, se conserva la fila con `FECHA_ESCANEO` más reciente.

## Verificación pendiente en Power BI Desktop

- Abrir el PBIP y pulsar **Actualizar** para confirmar la carga del CSV generado por el
  pipeline.
- Revisar que las dos páginas rendericen con los datos del último escaneo.
- `Dim_Instructor_Seguimiento` filtra a los aprendices asignados mediante la tabla
  puente; si el expediente no registra instructores en los documentos, la dimensión
  queda sin filas.
