# Tablero de Control y Auditoría Documental — SENA Centro ASTIN

## Abrir el proyecto

Abre `Tablero_Auditoria_EP.pbip` con Power BI Desktop. El proyecto usa el formato PBIR para el informe y TMDL para el modelo semántico.

## Páginas del informe

- **Resumen ejecutivo:** indicadores de volumen y cumplimiento, estado documental, principales causas y segmentadores de programa, ficha, estado e instructor.
- **Seguimiento por aprendiz:** alertas de firma F-023, ARL y bitácoras; tabla de expedientes con recomendaciones automáticas y los mismos filtros.

El diseño emplea la paleta `SENA_ASTIN_2026.json` y el isotipo local. Para regenerar las páginas PBIR desde el proyecto, ejecuta `powershell -File .\scripts\generar_paginas_pbip.ps1` desde esta carpeta. El script reemplaza la definición PBIR de las páginas; conserva una copia del informe heredado vacío.

## Rutas de datos

- Parámetro `pRutaProyecto`: carpeta local del proyecto; por defecto `C:\Users\capatino\Documents\ChatGPT\PBI - Sistema Automatizado de Auditoría Documental de Etapa Productiva (SENA Centro ASTIN`. Allí debe quedar `revision_auditoria.csv`.
- Parámetro `pRutaBaseDatos`: ruta local del libro maestro; por defecto `C:\Users\capatino\OneDrive - Servicio Nacional de Aprendizaje\BACKUP DISCO\Mis Documentos\AREA LABORAL\SENA\Contrato 2026 - SENA\Seguimiento Etapa Productiva\BASE DE DATOS ETAPA PRODUCTIVA_cifrado.xlsx`.
- Hoja del maestro: `Datos_Protegidos`.
- La consulta une por `NUMERO_IDENTIFICACION` (normalizado desde `NUMERO_DOCUMENTO` en el libro maestro). Si no existe el CSV, la consulta continúa mostrando aprendices de EP como `Pendiente de auditoría`; los campos de auditoría quedan vacíos.
- Los registros del maestro sin fecha de inicio de EP se excluyen, salvo que tengan un resultado de auditoría asociado.
- Cuando el CSV trae más de una fila por documento, se conserva la fecha de `FECHA_ESCANEO` más reciente; si no hay fecha, prevalece la última fila del archivo.

## Columnas esperadas en `revision_auditoria.csv`

`NUMERO_IDENTIFICACION`, `ESTADO_GLOBAL`, `BITACORAS_CARGADAS`, `BITACORAS_FALTANTES`, `FIRMA_INSTRUCTOR_F023` o `FIRMA_F023_COMPLETA`, `ARL_VALIDA`, `OBSERVACIONES_RECOMENDACIONES` y, de forma opcional, `FECHA_ESCANEO`.

## Semántica de alertas

La falta de firma y la alerta ARL cuentan valores `FALSE` explícitos. Los nulos se conservan como “sin dato” y no se presentan como fallas confirmadas. `Dim_Instructor_Seguimiento` usa una tabla puente para que un filtro de instructor incluya aprendices asignados a cualquiera de sus tres instructores de seguimiento.

Ver `Reporte_validacion_modelo.md` para el alcance de las verificaciones realizadas y los pendientes de integración.
