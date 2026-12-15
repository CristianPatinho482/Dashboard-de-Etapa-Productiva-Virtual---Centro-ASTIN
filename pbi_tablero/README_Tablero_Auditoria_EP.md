# Tablero de Control y Auditoría Documental — SENA Centro ASTIN

## Abrir el proyecto

Abre `Tablero_Auditoria_EP.pbip` con Power BI Desktop. El proyecto usa el formato PBIR
para el informe y TMDL para el modelo semántico.

## Páginas del informe

- **Resumen ejecutivo:** indicadores de volumen y cumplimiento, estado documental,
  principales causas y segmentadores de programa, ficha, estado e instructor.
- **Seguimiento por aprendiz:** alertas de firma F-023, ARL y bitácoras; tabla de
  expedientes con recomendaciones automáticas y los mismos filtros.

El diseño emplea la paleta `SENA_ASTIN_2026.json` y el isotipo local. Para regenerar las
páginas PBIR desde el proyecto, ejecuta
`powershell -File .\scripts\generar_paginas_pbip.ps1` desde esta carpeta. El script
reemplaza la definición PBIR de las páginas; conserva una copia del informe heredado vacío.

## Rutas de datos

- Parámetro `pRutaProyecto`: carpeta local del proyecto; por defecto
  `C:\Users\capatino\Documents\Sistema de auditoria etapa productiva ASTIN\pbi_tablero`.
  Allí debe quedar `revision_auditoria.csv`.
- La consulta M lee **únicamente** ese CSV. No existe parámetro ni libro maestro de
  aprendices: la identidad y el contexto del aprendiz viajan en el propio CSV.

## Columnas esperadas en `revision_auditoria.csv`

Contrato de auditoría:

`NUMERO_IDENTIFICACION`, `ESTADO_GLOBAL`, `BITACORAS_CARGADAS`,
`BITACORAS_FALTANTES`, `FIRMA_INSTRUCTOR_F023`, `FIRMA_F023_COMPLETA`, `ARL_VALIDA`,
`OBSERVACIONES_RECOMENDACIONES`, `FECHA_ESCANEO`.

Identidad y contexto (generadas por el pipeline):

`NOMBRE_APRENDIZ`, `PROGRAMA_FORMACION`, `FICHA_FORMACION`, `ALTERNATIVA_REGISTRADA`,
`FECHA_INICIO_EP`, `FECHA_FIN_EP`, `INSTRUCTOR_SEGUIMIENTO`.

Si el CSV no existe, la consulta devuelve una tabla vacía (sin aprendices pendientes de
un padrón externo). Si un documento aparece varias veces, se conserva la fila con
`FECHA_ESCANEO` más reciente.

## Semántica de alertas

La falta de firma y la alerta ARL cuentan valores `FALSE` explícitos. Los nulos
(`N/A` en ARL, celdas vacías) se conservan como «sin dato» y no se presentan como fallas
confirmadas. `Dim_Instructor_Seguimiento` usa una tabla puente alimentada por
`INSTRUCTOR_SEGUIMIENTO` cuando el expediente registra instructores.

Ver `Reporte_validacion_modelo.md` para el alcance de las verificaciones realizadas.
