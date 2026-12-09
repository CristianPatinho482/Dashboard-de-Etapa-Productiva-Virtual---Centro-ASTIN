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
│   ├── anonimizador.py         # Tokenización institucional (GOR-POL-006)
│   ├── virtual_ingestor.py     # Navegación jerárquica Titulada Virtual
│   ├── incremental_scanner.py  # Control de cambios (hashes/mtime) y log rutinario
│   └── web_dashboard_generator.py  # Dashboard web estático para GitHub Pages
├── scripts/            # Utilidades (validación PBI, config de prueba a escala)
├── templates/          # Activos vendored (ECharts, isotipo SENA) copiados a dist/
├── pbi_tablero/        # Proyecto Power BI (PBIP) que consume revision_auditoria.csv
├── informes/           # Informes de integración y validación (HTML/Markdown)
├── bitacoras/          # Bitácoras de trabajo del proyecto
├── tests/              # Suite pytest (75 pruebas)
├── dist/               # (generado) Sitio estático publicable en GitHub Pages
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
clasifica por contenido, cruza contra el **maestro cifrado** de aprendices activos
(identificando aprendices sin carpeta de evidencias) y emite:

- `output/revision_auditoria.csv` — consolidado **tokenizado** (una fila por aprendiz activo).
- CSV de integración Power BI (carpeta del proyecto PBI).
- `dist/` — dashboard web estático (GitHub Pages) reescrito en cada corrida.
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

**Protección de datos (GOR-POL-006):** la identificación se tokeniza con la llave
institucional (`pbi.ruta_llave`, esquema `ANONIMIZADOR_UNIVERSAL_V1`), de modo que el
tablero une el CSV con el libro maestro protegido (hoja `Datos_Protegidos`) sin exponer
números de documento reales. Si la llave no está disponible, la exportación **falla
cerrada** (omite filas) salvo permiso explícito en la configuración.

Para validar la integración y generar un dashboard HTML de verificación:

```powershell
python scripts\validar_integracion_pbi.py --carpeta-pbi "C:\Users\capatino\Documents\Sistema de auditoria etapa productiva ASTIN\pbi_tablero"
```

Genera `informes/dashboard_integracion.html` (KPIs, distribución de estados y seguimiento
por aprendiz) e `informes/informe_integracion_pbi.md`. Para ver los datos en el tablero,
abre `pbi_tablero\Tablero_Auditoria_EP.pbip` con Power BI Desktop y actualiza.

## Dashboard web estático (GitHub Pages)

Cada corrida reescribe `dist/` (`index.html` Tailwind CSS + `app.js` ES6 +
`data_dashboard.json` + ECharts local). El dataset está tokenizado (GOR-POL-006), por lo
que el sitio puede publicarse directamente. Ver `dist/README_DESPLIEGUE.md`.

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
