<<<<<<< HEAD
# Sistema Automatizado de Auditoría Documental de Etapa Productiva
**SENA — Centro Nacional de Asistencia Técnica a la Industria (ASTIN), Regional Valle**

Sistema de inspección híbrida (texto + visión por computador) que audita masivamente las
carpetas de OneDrive de cada aprendiz en Etapa Productiva, clasifica los documentos por su
**contenido estructural interno** (ignorando nombres aleatorios como `scan_001.pdf`),
verifica firmas en las zonas asignadas y emite el dataset consolidado
`revision_auditoria.csv` con observaciones automáticas para el Coordinador Académico.

## Arquitectura

```
Sistema de auditoria etapa productiva ASTIN/
├── AGENTS.md            # Manual maestro: roles, SOP y reglas de calidad
├── MEMORY.md            # Matriz de regex, umbrales de firma, esquema CSV y motor de observaciones
├── config.json          # Configuración única (rutas, umbrales, zonas de firma, reglas)
├── main.py              # Orquestación: ingesta masiva, logging, idempotencia
├── src/
│   ├── config_loader.py        # Carga de config.json con valores por defecto
│   ├── classifier.py           # Agent-ETL-Parser: texto + clasificación regex
│   ├── signature_detector.py   # Agent-OCR-Signature: ROI, densidad de trazado
│   ├── auditor_engine.py       # Agent-Rules-Engine: reglas de negocio SENA
│   ├── reporter.py             # Agent-Reporter: CSV, JSON, informe Markdown
│   ├── virtual_ingestor.py     # Navegación jerárquica Titulada Virtual
│   ├── incremental_scanner.py  # Control de cambios (hashes/mtime) y log rutinario
│   └── web_dashboard_generator.py  # Dashboard web estático para GitHub Pages
├── scripts/            # Utilidades (validación PBI, config de prueba a escala)
├── templates/          # Activos vendored opcionales (ECharts, isotipo SENA)
├── pbi_tablero/        # Proyecto Power BI (PBIP) que consume revision_auditoria.csv
├── informes/           # Informes de integración y validación (HTML/Markdown)
├── bitacoras/          # Bitácoras de trabajo del proyecto
├── tests/              # Suite pytest
├── index.html          # (generado) Dashboard publicado en GitHub Pages
├── app.js              # (generado) Lógica ES6 del dashboard
├── data_dashboard.json # (generado) Dataset embebido del dashboard
└── output/             # (generado) revision_auditoria.csv + informes
```

## Flujo de auditoría

1. **Ingesta** — se escanea el origen (`rutas.origen_datos`): modalidad `subcarpetas`
   (cada subcarpeta es el expediente de un aprendiz) o `plano` (archivos sueltos en la raíz).
2. **Clasificación** — por cada PDF/imagen se extrae el texto de las primeras 2 páginas y se
   aplica la matriz de expresiones regulares de `MEMORY.md` §2: `GFPI-F-165`, `GFPI-F-023`,
   `GFPI-F-147` (bitácoras 1–12), `ARL` y `CARTA_EMPRESA`. Las claves débiles (p. ej.
   `Decreto 055`, `etapa productiva`) solo confirman, nunca clasifican por sí solas.
3. **Firmas** — se localizan las cajas ROI por **anclas textuales** (`Firma del aprendiz`,
   `Firma del instructor de seguimiento`, `Firma del ente co-formador`, `Nombre y firma de
   quien avala`) y se evalúa: densidad de píxeles no blancos (> 3.5%), objetos `/Image` y
   trazados vectoriales `/Drawing` (los bordes de caja se descartan).
4. **Reglas de negocio** — 6 bitácoras mensuales sin vacíos (directiva del centro), `Fecha_ARL <=
   Fecha_Inicio_EP` (Decreto 055 de 2015, **exenta para la alternativa Proyecto Productivo**),
   3 firmas tripartitas en F-023, visto bueno de la Coordinación en F-165 y carta de
   certificación de la empresa.
5. **Reporte** — `output/revision_auditoria.csv` (esquema de `MEMORY.md` §4),
   `output/auditoria_detallada.json` e `output/informe_auditoria.md`.

## Instalación

```powershell
cd "C:\Users\capatino\Documents\Sistema de auditoria etapa productiva ASTIN"
pip install -r requirements.txt
```

Opcional para OCR de imágenes escaneadas: instalar [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki)
y `pip install pytesseract`. Sin OCR, los PDFs sin capa de texto se clasifican como
`DESCONOCIDO` y el expediente pasa a `EN_REVISION` (nunca se inventan datos).

## Uso

```powershell
# Auditoría estándar (lee rutas de config.json)
python main.py

# Modalidad Titulada Virtual (jerarquía Programa -> Ficha -> Aprendiz)
python main.py --modalidad titulada_virtual

# Sobre otra raíz (p. ej. la copia de prueba) re-analizando todo
python main.py --modalidad titulada_virtual --carpeta "C:\Users\capatino\OneDrive - Servicio Nacional de Aprendizaje\Copia prueba Coordinación Académica - TITULADA VIRTUAL" --fuerza

# Modalidad plano (archivos sueltos en la raíz del origen)
python main.py --modalidad plano

# Filtro por aprendiz y barrido rápido sin firmas
python main.py --solo-aprendiz 1012916660 --sin-firmas
```

## Modalidad Titulada Virtual

Navega la jerarquía `[Programa] → [Ficha] → [Carpeta de Aprendiz] → Subcarpetas`
(`alternativa`, `bitacora`, `seguimiento`, tolerante a variaciones como
`0. ALTERNATIVA`, `1. BITÁCORAS`, `Selección`, `Ficha 2977697` o `2834818 - ADSO`),
clasifica por contenido, cruza contra el **maestro de aprendices activos**
(identificando aprendices sin carpeta de evidencias) y emite:

- `output/revision_auditoria.csv` — consolidado **sin tokenizar** (una fila por aprendiz activo).
- CSV de integración Power BI (carpeta del proyecto PBI).
- `index.html`, `app.js` y `data_dashboard.json` — dashboard web estático en la raíz
  del repositorio (GitHub Pages), reescrito en cada corrida.
- `data/estado_escaneo.json` y `data/logs/escaneo_rutinario.log` — escaneo incremental:
  solo se reprocesan carpetas nuevas o modificadas (método `mtime_size` por defecto;
  `sha256` opcional). `--fuerza` reprocesa todo pero conserva el estado para la siguiente corrida.

## Configuración (`config.json`)

| Sección | Contenido |
| :--- | :--- |
| `rutas` | Origen OneDrive, BD Etapa Productiva, salidas CSV/JSON/MD, logs y cache. |
| `ingesta` | Modalidad, exclusiones, extensiones válidas, páginas de texto, idempotencia. |
| `clasificacion` | Patrones extra opcionales y bonus del código de formulario. |
| `firmas` | DPI, umbral de densidad (3.5%), anclas y geometría de las zonas ROI. |
| `reglas` | 6 bitácoras mensuales, compuertas activables de firmas y carta empresa. |
| `bd` | Mapeo de columnas de la BD Etapa Productiva. |

Ninguna ruta se hardcodea en el código; los campos ausentes usan valores por defecto seguros.

## Dataset `revision_auditoria.csv`

Columnas núcleo (MEMORY.md §4): `NUMERO_DOCUMENTO`, `NOMBRE_APRENDIZ`, `FICHA_FORMACION`,
`ESTADO_AUDITORIA` (`AL_DIA`/`INCOMPLETO`/`RECHAZADO`/`EN_REVISION`), `F165_EXISTE`,
`F165_FIRMADO`, `F023_EXISTE`, `F023_FIRMA_APRENDIZ`, `F023_FIRMA_INSTRUCTOR`,
`F023_FIRMA_EMPRESA`, `BITACORAS_ENCONTRADAS`, `BITACORAS_COMPLETAS`, `ARL_VALIDA`,
`CARTA_EMPRESA_EXISTE`, `OBSERVACIONES_COORDINADOR`, más columnas de diagnóstico
(`MOTIVO_ESTADO`, fechas, listas de bitácoras, etc.). Codificación `UTF-8-SIG` para Power BI.

## Pruebas

```powershell
pytest
```

La suite incluye pruebas de clasificación por contenido (nombres aleatorios), detección de
firmas (densidad, bordes, imágenes), reglas de negocio (ARL, bitácoras, firmas) e
integración de punta a punta con idempotencia.

## Integración con Power BI (PBIP)

El proyecto Power BI vive dentro de este mismo proyecto en **`pbi_tablero/`**
(abre `pbi_tablero\Tablero_Auditoria_EP.pbip` con Power BI Desktop). El pipeline
entrega en `pbi_tablero\revision_auditoria.csv` el CSV con el contrato exacto de la
consulta M del modelo semántico (`Fact_Auditoria_Aprendices`): `NUMERO_IDENTIFICACION`,
`ESTADO_GLOBAL`, `BITACORAS_CARGADAS`, `BITACORAS_FALTANTES` (entero),
`FIRMA_INSTRUCTOR_F023`, `FIRMA_F023_COMPLETA`, `ARL_VALIDA`,
`OBSERVACIONES_RECOMENDACIONES` y `FECHA_ESCANEO`. El parámetro `pRutaProyecto` del
modelo ya apunta a esta carpeta.

Para validar la integración y generar un dashboard HTML de verificación:

```powershell
python scripts\validar_integracion_pbi.py --carpeta-pbi "C:\Users\capatino\Documents\Sistema de auditoria etapa productiva ASTIN\pbi_tablero"
```

Genera `informes/dashboard_integracion.html` (KPIs, distribución de estados y seguimiento
por aprendiz) e `informes/informe_integracion_pbi.md`. Para ver los datos en el tablero,
abre `pbi_tablero\Tablero_Auditoria_EP.pbip` con Power BI Desktop y actualiza.

## Dashboard web estático (GitHub Pages)

Cada corrida reescribe `index.html` (Tailwind CSS), `app.js` (ES6) y
`data_dashboard.json` en la raíz del repositorio. El dataset incluye los datos
reales del pipeline (sin tokenizar), por lo que el sitio es de uso interno.
Ver `README_DESPLIEGUE.md`.

Para validar el pipeline a escala (modo lectura, salidas a temporal, sin tocar producción):

```powershell
python scripts\preparar_config_prueba_escala.py
python main.py --config "%TEMP%\opencode\astin_prueba_escala\config_prueba_escala.json" --modalidad titulada_virtual --fuerza
```

## Notas de diseño

- **Idempotencia**: un hash del contenido del expediente evita re-analizar carpetas sin cambios.
- **OneDrive**: los placeholders solo-nube se copian a disco temporal cuando es necesario.
- **Hallucination-free**: un dato ausente siempre se reporta como ausente (estado
  `EN_REVISION` para indeterminados, `RECHAZADO` con motivo `RECHAZADO_RIESGO_ARL` para
  violaciones legales de ARL).
- **Power BI**: el CSV se consume con un modelo Star Schema (dimensión Aprendiz, dimensión
  Ficha, hechos de auditoría).
=======
# Proyecto Lista de Chequeo Etapa Productiva — SENA Centro ASTIN

Sistema de automatización en Python para el seguimiento semanal de los aprendices de
**Etapa Productiva en modalidad VIRTUAL** de la Coordinación de Etapa Productiva.

El script procesa la base de datos `BASE DE DATOS ETAPA PRODUCTIVA.csv`, escanea la
carpeta sincronizada de **OneDrive** en busca de los entregables digitales de cada
aprendiz y genera un **Dashboard HTML interactivo** (Lista de Chequeo) con semáforo
de cumplimiento.

---

## Estructura del proyecto

```
Proyecto Lista de Chequeo Etapa Productiva/
├── scripts/
│   └── 07_generar_dashboard_etapa_productiva.py   # Script principal (ejecutable e idempotente)
├── data/
│   └── onedrive_index.json                        # Caché del escaneo de OneDrive (auto-generada)
├── outputs/
│   └── resumen_ultima_generacion.json             # Trazabilidad del corte semanal (auto-generado)
├── dashboard_etapa_productiva_virtual.html        # SALIDA: Dashboard autónomo
├── requirements.txt
└── README.md
```

## Instalación

```powershell
python -m pip install pandas
```

## Ejecución

```powershell
cd "C:\Users\capatino\Documents\Proyecto Lista de Chequeo Etapa Productiva"
python scripts/07_generar_dashboard_etapa_productiva.py
```

Luego abra `dashboard_etapa_productiva_virtual.html` en cualquier navegador.

El dashboard tiene dos pestañas:
1. **👥 Aprendices** — Lista de chequeo por aprendiz con semáforo de cumplimiento.
2. **🧑🏫 Instructores EP** — Vista de seguimiento a los instructores de Etapa Productiva
   (líder, seguimiento 1·2·3, técnico y consultorio) con su carga asignada y el estado
   de los aprendices a su cargo.

### Comandos de prueba

```powershell
# Validar la lectura de aprendices virtuales (no genera HTML)
python scripts/07_generar_dashboard_etapa_productiva.py --solo-validar

# Corrida completa (usa caché de OneDrive si existe)
python scripts/07_generar_dashboard_etapa_productiva.py

# Forzar reescaneo completo de OneDrive
python scripts/07_generar_dashboard_etapa_productiva.py --rescan
```

## Reglas de negocio implementadas

| # | Regla | Implementación |
|---|-------|----------------|
| 1 | Exclusividad VIRTUAL | Filtro estricto `MODALIDAD == 'VIRTUAL'` (ignora presenciales y vacías) |
| 2 | Identificación del aprendiz | Clave única `(FICHA, NUMERO_DOCUMENTO)`; duplicados omitidos |
| 3 | Verificación en OneDrive | Escaneo recursivo de `.pdf/.docx/.doc` cuyo nombre o ruta contenga FICHA o CÉDULA |
| 4 | Matriz de estado (semáforo) | Ver tabla siguiente |

### Semáforo de cumplimiento (con fechas de vencimiento)

Fechas reglamentarias consideradas:

| Fecha | Fuente / Cálculo | Norma |
|-------|------------------|-------|
| Venc. Selección Alternativa EP | Columna del CSV; si falta: **Fin Lectiva + 6 meses** | Acuerdo 9 de 2024 (Reglamento del Aprendiz) |
| VENCIMIENTO (EP) | Columna del CSV; si falta: **Terminación Ficha + 7 meses** | Circular 120 — Reglamento del Aprendiz |

| Estado | Color | Condición |
|--------|-------|-----------|
| AL DÍA | 🟢 `#39A900` | Alternativa + ARL + seguimientos 1, 2 y 3 realizados (GFPI-F-023 V6) |
| EN PROCESO | 🟡 Amarillo | Alternativa registrada con seguimientos pendientes, **o** sin alternativa pero con plazo de selección aún vigente |
| ALERTA | 🔴 Rojo | Sin alternativa con plazo de selección vencido, sin ARL, sin documentos, o EP vencida sin cierre |

### Fuente de datos

El script usa como **fuente primaria** el Excel oficial de SharePoint
(`BASE DE DATOS ETAPA PRODUCTIVA.xlsx`, carpeta "coordinacion" del sitio CentroAstin),
leído desde su copia local sincronizada por OneDrive. Si el Excel no existe o está
bloqueado, usa la copia temporal del archivo; el CSV queda como respaldo automático.

## Seguimientos — formato GFPI-F-023 V6

Un seguimiento (1, 2 o 3) se considera **realizado** únicamente cuando existe para el
aprendiz el formato **GFPI-F-023 V6** "Planeación, Seguimiento y Evaluación de Etapa
Productiva" diligenciado y firmado por las tres partes (aprendiz, instructor de
seguimiento y ente co-formador).

- **Detección por contenido**: el script lee el texto interno de TODOS los archivos
  .pdf/.docx/.doc (los nombres varían: S1_Junio.pdf, escaneos, etc.) y busca el texto
  `GFPI-F-023 V6`. Los resultados se cachean por mtime (corridas semanales rápidas).
- **Detección por nombre**: `S1_`, `S2_`, `S3_`, `GFPI-F-023`, `F-023`, `F023` +
  número de seguimiento en el nombre o en el contenido (Momentos 2/3/4 → Seg 1/2/3).
- **Asociación al aprendiz**: por cédula/ficha en el nombre, o por los identificadores
  leídos DENTRO del PDF (cédula y "No. Grupo").
- **Validación de diligenciamiento**: el formato se evalúa contra el ejemplo oficial:
  campos críticos (nombre, cédula, ficha, alternativa, fechas de EP, instructor,
  ente co-formador) deben estar diligenciados; campos no críticos (correos, fecha
  Sofia Plus, ARL, póliza, jefe inmediato) se reportan como observaciones; la firma
  digital del PDF se valida, y si no existe se deja observación para revisión manual.

Estados de la columna Seguimiento:

| Estado | Visual | Significado |
|--------|--------|-------------|
| Realizado | ✅ | GFPI-F-023 V6 completo (campos críticos diligenciados) |
| Incompleto | ⚠️ | GFPI existe pero faltan campos críticos (ver tooltip) |
| Asignado | ⚠️ | Instructor/fecha en CSV, sin formato GFPI |
| Pendiente | ❌ | Sin formato GFPI y sin asignación |

La asignación de instructor/fecha en el CSV **ya no** acredita el seguimiento.

Preaviso: las fechas a **30 días o menos** de vencer se marcan como ⚠️ "Próximo a vencer".

### Fin de Etapa Lectiva — atención inmediata

La fecha `FECHA FIN LECTIVA` se clasifica según su **año** frente al corte:

| Clasificación | Criterio | Visual |
|---------------|----------|--------|
| Atención inmediata | Año de fin lectiva **anterior** al año del corte | 🔴 |
| Año en curso | Fin lectiva en el año del corte | 🟡 |
| A futuro | Fin lectiva en años posteriores | 🟢 |

El dashboard incluye KPI propio, columna "Fin Lectiva", **filtro multi-año** (casillas de verificación para seleccionar varios años a la vez) y botón rápido **🔴 Atención**.

Fuentes combinadas: columnas del CSV **+** archivos encontrados en OneDrive.

### Categorías de entregables detectadas en OneDrive

- **🚀 Inicio**: registro de alternativa, carta de aceptación, afiliación ARL.
- **📒 Bitácoras y seguimientos**: bitácoras 1–12, formatos de seguimiento 1, 2 y 3.
- **🏁 Cierre y certificación**: acta de cierre lectiva/productiva, evaluación RAP, paz y salvo.

## Configuración

Las rutas se ajustan en la sección `CONFIG` al inicio del script:

- `csv_path`: ruta del CSV de Etapa Productiva.
- `onedrive_root`: raíz del escaneo de entregables.
- `extensiones`: formatos permitidos (`.pdf`, `.docx`, `.doc`).
- `excluir_dirnames`: carpetas a omitir del escaneo.

## Notas técnicas

- Codificación: el CSV se lee con `encoding='utf-8-sig'` (preserva tildes/ñ); si falla,
  se reintenta con `latin-1`.
- Manejo defensivo de nulos: todos los valores `NaN`/vacíos se normalizan a `''`.
- Idempotencia: cada ejecución regenera el HTML completo desde cero (corte semanal).
- El dashboard es **autónomo**: un único archivo HTML con datos embebidos en JSON,
  sin dependencias externas ni conexión a internet.
>>>>>>> d2dfb0d5ea6bee8cb02d83b85957d706c1f6322b
