# MEMORY.md — Memoria Persistente del Proyecto OPENCODE
# Sistema Automatizado de Auditoría de Etapa Productiva (SENA ASTIN)

## 1. Contexto del Proyecto
* **Nombre:** Sistema de Revisión y Auditoría Documental de Etapa Productiva.
* **Institución:** SENA — Centro Nacional de Asistencia Técnica a la Industria (ASTIN), Regional Valle.
* **Objetivo:** Auditar masivamente las carpetas de OneDrive de cada aprendiz en Etapa Productiva, verificando la presencia, diligenciamiento y firmas de los documentos normativos para la certificación final.
* **Problema:** Los aprendices guardan los archivos con nombres aleatorios (ej. `scan_001.pdf`, `doc_juan.pdf`, `foto.jpg`), lo que imposibilita la revisión por nombre de archivo.

---

## 2. Matriz de Clasificación Documental por Contenido (Textual Regex)

| Tipo Documental | Formulario SENA | Expresiones Regulares / Claves Textuales de Inclusión |
| :--- | :--- | :--- |
| **Formato Selección Alternativa** | `GFPI-F-165` | `(?i)GFPI-F-165`, `SELECCI[ÓO]N MODIFICACI[ÓO]N ALTERNATIVA`, `CONTRATO DE APRENDIZAJE` |
| **Formato Planeación y Evaluación** | `GFPI-F-023` | `(?i)GFPI-F-023`, `FORMATO DE PLANEACI[ÓO]N, SEGUIMIENTO Y EVALUACI[ÓO]N`, `ETAPA PRODUCTIVA` |
| **Bitácoras de Seguimiento** | `GFPI-F-147` | `(?i)GFPI-F-147`, `BIT[ÁA]CORA DE SEGUIMIENTO`, `BIT[ÁA]CORA N[O°]` |
| **Afiliación ARL** | `ARL / EPS` | `(?i)POSITIVA`, `AXA COLPATRIA`, `SURA`, `DECRETO 055`, `RIESGOS LABORALES`, `CERTIFICADO DE AFILIACI[ÓO]N` |
| **Certificación de Empresa** | `CARTA_EMPRESA` | `(?i)CERTIFICA QUE`, `CUMPLI[ÓO] SATISFACTORIAMENTE`, `PASANT[ÍI]A`, `V[ÍI]NCULO LABORAL`, `HORAS PR[ÁA]CTICAS` |

---

## 3. Matriz de Reglas de Negocio y Firma

### A. Formato GFPI-F-023 (Planeación y Seguimiento)
* **Requisito:** 1 archivo válido por aprendiz.
* **Firmas requeridas:** 3 zonas de firma obligatorias al pie del documento:
  1. `FIRMA_APRENDIZ` (Coordenadas de caja en Pág. 3 / final).
  2. `FIRMA_INSTRUCTOR` (Coordenadas de caja en Pág. 3 / final).
  3. `FIRMA_COFORMADOR` (Jefe inmediato / Empresa).
* **Umbral de Densidad:** > 3.5% de píxeles no blancos en la caja ROI (Region of Interest) o presencia de objetos `/XObject` tipo `/Image` o trazados vectoriales `/Drawing`.

### B. Bitácoras GFPI-F-147
* **Requisito:** 6 bitácoras para un periodo estándar de 6 meses (1 bitácora MENSUAL, según directiva del centro; antes quincenal).
* **Validación:** El sistema extrae el número de bitácora (`Bitácora 1` a `6`) y verifica la secuencia temporal sin vacíos.
* **Firmas requeridas:** Aprendiz y Co-formador / Instructor.

### C. Afiliación a ARL (Requisito Legal Crítico)
* **Regla:** `Fecha_Afiliacion_ARL <= Fecha_Inicio_Etapa_Productiva`.
* **Alerta:** Si `Fecha_Afiliacion_ARL > Fecha_Inicio_Etapa_Productiva`, el sistema clasifica el expediente con estado `RECHAZADO_RIESGO_ARL`.
* **Excepción (directiva del centro):** si la alternativa de etapa productiva es `PROYECTO PRODUCTIVO`, NO se exige certificado de ARL. En ese caso `ARL_VALIDA = N/A` (no aplica) y no se generan alertas ni penalizaciones por ARL.

### D. Formato GFPI-F-165
* **Requisito:** Debe estar firmado y aprobado por la Coordinación Académica.

---

## 4. Esquema del Dataset Resultante (`revision_auditoria.csv`)

| Campo | Tipo | Descripción / Valores Posibles |
| :--- | :--- | :--- |
| `NUMERO_DOCUMENTO` | String | Identificación del aprendiz (Clave primaria). |
| `NOMBRE_APRENDIZ` | String | Nombre completo leído de los PDFs o deducido de la carpeta del aprendiz. |
| `FICHA_FORMACION` | String | Código de la ficha académica. |
| `ESTADO_AUDITORIA` | Enum | `AL_DIA`, `INCOMPLETO`, `RECHAZADO`, `EN_REVISION` |
| `F165_EXISTE` | Boolean | `TRUE` / `FALSE` |
| `F165_FIRMADO` | Boolean | `TRUE` / `FALSE` |
| `F023_EXISTE` | Boolean | `TRUE` / `FALSE` |
| `F023_FIRMA_APRENDIZ` | Boolean | `TRUE` / `FALSE` |
| `F023_FIRMA_INSTRUCTOR` | Boolean | `TRUE` / `FALSE` |
| `F023_FIRMA_EMPRESA` | Boolean | `TRUE` / `FALSE` |
| `BITACORAS_ENCONTRADAS` | Integer | Número entero (ej. `4` de `6`). |
| `BITACORAS_COMPLETAS` | Boolean | `TRUE` si `BITACORAS_ENCONTRADAS >= 6`. |
| `ARL_VALIDA` | Boolean | `TRUE` / `FALSE`; `N/A` cuando la alternativa es PROYECTO PRODUCTIVO (no exige ARL por directiva del centro). |
| `CARTA_EMPRESA_EXISTE` | Boolean | `TRUE` / `FALSE` |
| `OBSERVACIONES_COORDINADOR` | String | Texto narrativo automático con hallazgos y recomendaciones. |

---

## 5. Mapeo de Recomendaciones Automáticas para el Coordinador

```python
def generar_observacion(row):
    obs = []
    if not row['F165_EXISTE']:
        obs.append("Falta Formato GFPI-F-165 de selección de alternativa.")
    if row['F023_EXISTE'] and not row['F023_FIRMA_INSTRUCTOR']:
        obs.append("Falta la firma del instructor de seguimiento en el Formato GFPI-F-023.")
    if row['F023_EXISTE'] and not row['F023_FIRMA_EMPRESA']:
        obs.append("Falta la firma del co-formador/empresa en el Formato GFPI-F-023.")
    if row['BITACORAS_ENCONTRADAS'] < 6:
        faltantes = 6 - row['BITACORAS_ENCONTRADAS']
        obs.append(f"Faltan {faltantes} bitácoras mensuales (GFPI-F-147). Registradas: {row['BITACORAS_ENCONTRADAS']}/6.")
    if not row['ARL_VALIDA']:
        obs.append("ALERTA LEGAL: La fecha de ARL no antecede al inicio de la etapa productiva.")
    if not row['CARTA_EMPRESA_EXISTE']:
        obs.append("Pendiente la certificación final emitida por la empresa.")
    
    return " | ".join(obs) if obs else "Expediente completo y verificado. Listo para certificación."
```

---

## 6. Stack Tecnológico de Ejecución
* **Lenguaje:** Python 3.12.
* **Librerías PDF/Texto:** `PyMuPDF` (`fitz`), `pdfplumber`, `re`.
* **Librerías Visión/OCR:** `opencv-python`, `Pillow` (`PIL`), `numpy`.
* **Librerías Datos:** `pandas`, `openpyxl`.
* **Visualización:** Power BI Desktop (Modelo Star Schema alimentado por `revision_auditoria.csv`).

---

## 7. Identificación de Aprendices y Publicación del Dashboard

* **Sin base de datos externa:** el sistema no carga la BD Etapa Productiva ni el maestro cifrado. Toda la información sale de la carpeta de expedientes y del contenido de los documentos.
* **Jerarquía:** en Titulada Virtual, `Programa -> Ficha -> Carpeta del Aprendiz` define programa, ficha y ámbito del expediente. Solo se auditan los expedientes descubiertos (no hay filas "Sin Carpeta").
* **Alternativa (GFPI-F-165):** en el Excel oficial se lee la marca X/x en E21:E31 (texto de la alternativa en D23:D31) o en H23:I31 (texto en G23:G31). Debe haber una sola alternativa marcada; si hay varias distintas no se asume ninguna. El texto se publica en ALTERNATIVA_REGISTRADA y en la columna Alternativa del dashboard, y determina la exención de ARL para Proyecto Productivo.
* **Documento:** se toma del nombre de la carpeta si contiene un número de 6-12 dígitos; si no, del número de documento extraído de los PDFs (el más frecuente entre los documentos cuyo nombre coincide con la carpeta).
* **Nombre:** se toma de las etiquetas del PDF ("Nombre completo", "Nombres y apellidos", "Nombres", "El aprendiz ... identificado con") si al menos dos tokens coinciden con la carpeta; si no, se deduce del nombre de la carpeta (`_nombre_desde_carpeta`), p. ej. "01. BETO_ENRIQUE_CONDE_CONTAR" -> "BETO ENRIQUE CONDE CONTAR".
* **Datos reales:** nombres, ficha, programa y documento son reales; nunca se publican valores `TKN_`.
* **Dashboard:** publica solo identidades reales; las filas `SIN_IDENTIFICAR` (motivo `SIN_DOCUMENTO`) quedan en `output/revision_auditoria.csv` para revisión manual. Consolida programas con y sin tilde y descarta fichas no numéricas.
* **Caché del navegador:** `app.js` descarga `data_dashboard.json` con `cache: "no-store"` y un parámetro de versión para evitar que un JSON antiguo siga visible tras una publicación.
* **Fuente oficial:** `C:\Users\capatino\Documents\proyecto_organizador_expedientes\Expedientes_Aprendices` (jerarquía Programa -> Ficha -> Carpeta de Aprendiz). Es la única carpeta de ingesta desde 2026-12-15; contiene datos de prueba.
* **Publicación:** `.github/workflows/pages.yml` publica la rama `gh-pages` con `index.html`, `app.js`, `data_dashboard.json`, `assets/`, `.nojekyll` y `README_DESPLIEGUE.md`. No publica código fuente, configuración, logs ni CSV internos.
