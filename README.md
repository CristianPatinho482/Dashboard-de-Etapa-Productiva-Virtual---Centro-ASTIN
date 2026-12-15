# Sistema Automatizado de Auditoría Documental de Etapa Productiva

**SENA — Centro Nacional de Asistencia Técnica a la Industria (ASTIN), Regional Valle**

Sistema de inspección híbrida (texto + visión por computador) que audita las carpetas
de evidencias de los aprendices en Etapa Productiva, clasifica los documentos por su
**contenido estructural interno** (ignorando nombres aleatorios como `scan_001.pdf`),
verifica firmas en las zonas asignadas y emite el dataset consolidado
`revision_auditoria.csv`, el dashboard web y la exportación para Power BI.

> **Sin base de datos externa.** El sistema no lee ningún libro maestro de aprendices.
> La identidad (documento y nombre), la ficha y el programa se obtienen únicamente de
> la jerarquía de carpetas y del contenido de los PDFs del expediente.

## Arquitectura

```
Sistema de auditoria etapa productiva ASTIN/
├── AGENTS.md                 # Manual de roles y reglas de calidad
├── MEMORY.md                 # Matriz de regex, umbrales de firma, esquema CSV
├── config.json               # Configuración única (rutas, umbrales, reglas)
├── main.py                   # Orquestación: ingesta, identificación, reportes
├── src/
│   ├── config_loader.py      # Carga de config.json con valores por defecto
│   ├── classifier.py         # Extracción de texto y clasificación por regex
│   ├── signature_detector.py # Detección de firmas por ROI y densidad
│   ├── auditor_engine.py     # Motor de reglas de negocio SENA
│   ├── reporter.py           # CSV, JSON, informe Markdown y CSV Power BI
│   ├── virtual_ingestor.py   # Navegación jerárquica Titulada Virtual
│   ├── incremental_scanner.py# Cache incremental y log rutinario
│   └── web_dashboard_generator.py # Dashboard estático (GitHub Pages)
├── templates/assets/         # ECharts e isotipo SENA (vendored)
├── pbi_tablero/              # Proyecto Power BI (PBIP) alimentado solo por CSV
├── scripts/                  # Utilidades (config temporal de prueba a escala)
├── tests/                    # Suite pytest
├── index.html                # (generado) Dashboard publicado
├── app.js                    # (generado) Lógica del dashboard
├── data_dashboard.json       # (generado) Dataset del dashboard
└── output/                   # (generado) revision_auditoria.csv + informes
```

## Flujo de auditoría

1. **Ingesta** — modalidad `titulada_virtual` con la jerarquía
   `Programa -> Ficha -> Carpeta de Aprendiz -> Subcarpetas` (por defecto), o
   modalidades `subcarpetas` / `plano` para árboles simples.
2. **Identificación** — sin BD externa:
   - **Documento:** se toma del nombre de la carpeta si contiene un número de 6-12
     dígitos; si no, del número de documento extraído de los PDFs (el más frecuente
     entre los documentos cuyo nombre coincide con la carpeta).
   - **Nombre:** se lee de las etiquetas del PDF (`Nombre completo`, `Nombres y
     apellidos`, `Nombres`, `El aprendiz ... identificado con`) si al menos dos
     tokens coinciden con la carpeta; si no, se deduce del nombre de la carpeta.
   - **Ficha y programa:** se toman de las carpetas de la jerarquía.
   - **Alternativa (GFPI-F-165):** se lee del Excel oficial la marca X/x en
     `E21:E31` (texto en `D23:D31`) o en `H23:I31` (texto en `G23:G31`). Se exige
     una sola alternativa marcada y se publica en la columna `Alternativa` del
     dashboard y en `ALTERNATIVA_REGISTRADA` del CSV.
3. **Clasificación** — se extrae el texto de las primeras páginas y se aplica la
   matriz de expresiones regulares de `MEMORY.md`: `GFPI-F-165`, `GFPI-F-023`,
   `GFPI-F-147`, `ARL` y `CARTA_EMPRESA`.
4. **Firmas** — se localizan las cajas ROI por anclas textuales y se evalúa densidad
   de píxeles no blancos, imágenes incrustadas y trazados vectoriales.
5. **Reglas de negocio** — 6 bitácoras mensuales sin vacíos, `Fecha_ARL <=
   Fecha_Inicio_EP` (Decreto 055 de 2015, exenta para Proyecto Productivo cuando la
   alternativa se registra en el documento), 3 firmas tripartitas en F-023, visto
   bueno de Coordinación en F-165 y carta de certificación de la empresa.
6. **Reporte** — `output/revision_auditoria.csv`, `output/auditoria_detallada.json`,
   `output/informe_auditoria.md`, CSV de Power BI y dashboard estático.

## Instalación

```powershell
cd "C:\Users\capatino\Documents\Sistema de auditoria etapa productiva ASTIN"
pip install -r requirements.txt
```

OCR opcional para imágenes escaneadas: instalar Tesseract y `pip install pytesseract`.
Sin OCR, las imágenes sin texto quedan como `DESCONOCIDO` y el expediente pasa a
`EN_REVISION` (nunca se inventan datos).

## Uso

```powershell
# Auditoría con la raíz y modalidad de config.json
python main.py

# Modalidad Titulada Virtual (jerarquía Programa -> Ficha -> Aprendiz)
python main.py --modalidad titulada_virtual

# Otra raíz y reprocesar todo (ignora el cache incremental)
python main.py --modalidad titulada_virtual --carpeta "C:\ruta\Expedientes" --fuerza

# Modalidad plano (archivos sueltos en la raíz)
python main.py --modalidad plano

# Filtro por documento y barrido rápido sin firmas
python main.py --solo-aprendiz 1012916660 --sin-firmas
```

## Configuración (`config.json`)

| Sección | Contenido |
| :--- | :--- |
| `rutas` | Origen, salidas CSV/JSON/MD, logs y cache. |
| `ingesta` | Modalidad, exclusiones de archivos, extensiones, páginas de texto, idempotencia. |
| `clasificacion` | Patrones extra opcionales y bonus del código de formulario. |
| `firmas` | DPI, umbral de densidad, anclas y geometría de las zonas ROI. |
| `reglas` | Bitácoras requeridas y compuertas de firmas/carta empresa. |
| `ingesta_virtual` | `raiz`, `subcarpetas` y `excluir_carpetas`. |
| `incremental` | Estado, método de huella y log rutinario. |
| `dashboard_web` | Activación, carpeta de salida y textos del tablero. |
| `pbi` | Activación y ruta del CSV de exportación Power BI. |

El proyecto **no incluye** secciones de base de datos ni rutas a libros maestros.

## Dataset `revision_auditoria.csv`

Columnas núcleo: `NUMERO_DOCUMENTO`, `NOMBRE_APRENDIZ`, `FICHA_FORMACION`,
`ESTADO_AUDITORIA` (`AL_DIA`/`INCOMPLETO`/`RECHAZADO`/`EN_REVISION`), `F165_EXISTE`,
`F165_FIRMADO`, `F023_EXISTE`, `F023_FIRMA_APRENDIZ`, `F023_FIRMA_INSTRUCTOR`,
`F023_FIRMA_EMPRESA`, `BITACORAS_ENCONTRADAS`, `BITACORAS_COMPLETAS`, `ARL_VALIDA`,
`CARTA_EMPRESA_EXISTE`, `OBSERVACIONES_COORDINADOR`, más columnas de diagnóstico
(`MOTIVO_ESTADO`, fechas, bitácoras, `PROGRAMA_FORMACION`, etc.). Codificación
`UTF-8-SIG`.

Los expedientes sin documento en la carpeta ni en los PDFs quedan en el CSV con
`NUMERO_DOCUMENTO = SIN_IDENTIFICAR` y motivo `SIN_DOCUMENTO`; el dashboard y el CSV de
Power BI los omiten.

## Dashboard web y GitHub Pages

Cada corrida reescribe `index.html`, `app.js` y `data_dashboard.json` en la raíz.
El workflow `.github/workflows/pages.yml` publica únicamente esos archivos, `assets/`,
`.nojekyll` y `README_DESPLIEGUE.md` en la rama `gh-pages`, que es la fuente configurada
en GitHub Pages. El repositorio y el despliegue no exponen el código fuente ni los CSV
internos. `app.js` descarga `data_dashboard.json` con `cache: "no-store"` para evitar
datos obsoletos en el navegador.

## Integración con Power BI (PBIP)

El proyecto Power BI vive en `pbi_tablero/` (abre `Tablero_Auditoria_EP.pbip`). La
tabla `Fact_Auditoria_Aprendices` lee únicamente `pbi_tablero/revision_auditoria.csv`,
que el pipeline escribe con las 9 columnas de contrato más identidad y contexto
(`NOMBRE_APRENDIZ`, `PROGRAMA_FORMACION`, `FICHA_FORMACION`, `ALTERNATIVA_REGISTRADA`,
`FECHA_INICIO_EP`, `FECHA_FIN_EP`, `INSTRUCTOR_SEGUIMIENTO`). No hay parámetro ni
consulta al libro maestro.

## Pruebas

```powershell
pytest
```

La suite cubre clasificación por contenido (incluida extracción de documento y nombre),
detección de firmas, reglas de negocio, ingesta jerárquica, idempotencia, filtro por
aprendiz y ausencia de dependencias de la base de datos externa.

## Notas de diseño

- **Idempotencia:** hash de archivos (tamaño + mtime) para reutilizar expedientes sin cambios.
- **OneDrive:** los placeholders solo-nube se copian a disco temporal cuando es necesario.
- **Hallucination-free:** un dato ausente se reporta como ausente (`EN_REVISION` o motivo
  explícito); nunca se completa con supuestos.
- **Datos reales:** la identificación se escribe sin tokenizar; no se publican valores `TKN_`.
