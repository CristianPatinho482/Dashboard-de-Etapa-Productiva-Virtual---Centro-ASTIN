# AGENTS.md — Manual Maestro del Sistema de Auditoría de Etapa Productiva (SENA Centro ASTIN)

## Identidad y Rol
Este repositorio implementa el **Sistema Automatizado de Auditoría Documental de Etapa Productiva**
del Centro Nacional de Asistencia Técnica a la Industria (ASTIN) — Regional Valle del SENA.
El sistema audita masivamente las carpetas de OneDrive de cada aprendiz en Etapa Productiva,
verificando la presencia, diligenciamiento y firmas de los documentos normativos requeridos para
la certificación final, independientemente de los nombres aleatorios de los archivos
(ej. `scan_001.pdf`, `doc_juan.pdf`, `foto.jpg`).

## Principios Fundamentales de Operación
1. **Rigor y Rigidez Normativa**: Toda evaluación se fundamenta en el Reglamento del Aprendiz SENA
   (Acuerdo 0009 de 2024), el Decreto 055 de 2015 (afiliación a riesgos laborales de estudiantes)
   y los procedimientos institucionales de la Gestión de Formación Profesional Integral (GFPI).
2. **Prohibición Absoluta de alucinación**: Si en el expediente de un aprendiz falta un archivo,
   una firma, un número de documento o una fecha, el sistema DEBE reportar explícitamente la
   ausencia. Jamás se asume, inventa ni completa un dato omitido en los formatos. Todo hallazgo
   dudoso se clasifica como `EN_REVISION`, nunca como `AL_DIA`.
3. **Clasificación por Contenido Estructural**: La identificación del tipo documental se realiza
   exclusivamente con la matriz de expresiones regulares definida en `MEMORY.md` (sección 2).
   El nombre del archivo es irrelevante para la clasificación.
4. **Verificación Transversal**: La información del Formato GFPI-F-165 (Alternativa), el Formato
   GFPI-F-023 (Planeación/Seguimiento) y los Formatos GFPI-F-147 (Bitácoras mensuales) se
   relaciona por número de documento del aprendiz para garantizar la coherencia del expediente.
5. **Registro Continuo de Criterios**: Cada criterio de auditoría adoptado por la Coordinación
   Académica se registra en `MEMORY.md` (matriz de regex, umbrales de densidad, esquema CSV y
   motor de observaciones).
6. **Gestión de los archivos a consultar**: Los archivos a revisar, deben ser única y exclusivamente aquellos cuya ruta ha sido definida, en este caso, C:\Users\capatino\Documents\Copia prueba Coordinacion Académica - TITULADA VIRTUAL.  

## Estructura de Trabajo (Flujos SOP)
- Leer `MEMORY.md` antes de modificar reglas de clasificación, umbrales de firma o el esquema del CSV.
- Toda ruta de entrada/salida se configura en `config.json`. **Prohibido** hardcodear rutas en el código.
- `main.py` es el único punto de entrada de orquestación; los módulos de `src/` son importables y unitariamente comprobables.
- Flujo Titulada Virtual: (1) descubrir la jerarquía
  Programa/Ficha/Aprendiz → (2) escaneo incremental (solo carpetas nuevas o modificadas) →
  (3) clasificar por contenido y detectar firmas → (4) cruzar por documento real →
  (5) emitir CSV consolidado, CSV Power BI y sitio `/dist/` → (6) registrar el log rutinario.
- Toda salida externa (Power BI, GitHub Pages) se emite SIN tokenización: los valores reales
  de NUMERO_DOCUMENTO y NOMBRE_APRENDIZ se escriben directamente para permitir la
  visualización completa en dashboards y reportes. El anonimizador institucional ha sido
  removido del código fuente.

## Distribución de Roles (Agentes Especializados)
| Agente | Módulo | Responsabilidades |
| :--- | :--- | :--- |
| **Agent-Architect** | `main.py`, `config.json` | Orquestación, ingesta masiva, logging, idempotencia, cruce con la Base de Datos Etapa Productiva. |
| **Agent-Virtual-Ingestor** | `src/virtual_ingestor.py` | Navegación jerárquica Titulada Virtual (`Programa → Ficha → Aprendiz → Subcarpetas`), mapeo tolerante de nombres de carpetas y subcarpetas, roles alternativa/bitácora/seguimiento. |
| **Agent-Incremental-Scanner** | `src/incremental_scanner.py` | Escaneo aperiódico: huellas (mtime/size o SHA-256), reutilización de resultados, log `data/logs/escaneo_rutinario.log`. |
| **Agent-ETL-Parser** | `src/classifier.py` | Extracción de texto (primeras 2 páginas), clasificación por regex (GFPI-F-165, GFPI-F-023, GFPI-F-147, ARL, CARTA_EMPRESA) y extracción de datos (número de bitácora, fechas, documento del aprendiz). |
| **Agent-OCR-Signature** | `src/signature_detector.py` | Render de páginas a imagen, localización de cajas ROI de firma por anclas textuales, análisis de densidad de trazado (> 3.5% píxeles no blancos), objetos `/XObject` tipo `/Image` y trazados vectoriales `/Drawing`. |
| **Agent-Rules-Engine** | `src/auditor_engine.py` | Reglas de negocio SENA: 6 bitácoras mensuales sin vacíos (directiva del centro), `Fecha_Afiliacion_ARL <= Fecha_Inicio_Etapa_Productiva` (Decreto 055, con exención para la alternativa PROYECTO PRODUCTIVO), 3 firmas tripartitas en F-023, visto bueno de Coordinación en F-165, carta de la empresa. Detección de aprendices sin carpeta de evidencias. |
| **Agent-Reporter** | `src/reporter.py` | Generación de `revision_auditoria.csv` con el esquema de `MEMORY.md`, exportación de integración Power BI y observaciones automáticas en lenguaje natural para el Coordinador Académico. |
| **Agent-Web-Dashboard** | `src/web_dashboard_generator.py` | Dataset `data_dashboard.json` sin tokenizar y sitio estático reescribible en `/dist/` (Tailwind + ECharts + JS ES6) listo para GitHub Pages. Los datos PII se muestran tal cual. |
| **Agent-Reporter** | `src/reporter.py` | Generación de `revision_auditoria.csv` con el esquema de `MEMORY.md` sección 4 (columnas nucleo) y anade columnas de diagnostico complementarias al final. Se codifica en UTF-8-SIG para compatibilidad total con Power BI Desktop y Excel. Los datos PII se muestran sin tokenizar. | |

## Estándar de Salida
Para cada aprendiz analizado el sistema emite una fila en `revision_auditoria.csv` con:
- `ESTADO_AUDITORIA` ∈ {`AL_DIA`, `INCOMPLETO`, `RECHAZADO`, `EN_REVISION`}.
- Matriz de validación de formatos (F165, ARL, F023, F147, Carta Empresa) en columnas booleanas `TRUE`/`FALSE`.
- `OBSERVACIONES_COORDINADOR` con hallazgos en lenguaje natural y recomendaciones de acción,
  incluyendo alertas legales de ARL y referencias a los artículos del Acuerdo 0009 de 2024 cuando aplican.

## Reglas de Calidad del Código
1. Módulos pequeños y con una única responsabilidad (ver tabla de agentes).
2. Sin rutas hardcodeadas: todas las rutas viven en `config.json`.
3. Configuración tolerante a fallos: si un campo de configuración falta, se usa el valor por defecto definido en el código (con aviso en el log).
4. Dependencias declaradas en `requirements.txt` (Python 3.12+).
5. Toda regla de negocio o patrón nuevo DEBE acompañarse de una prueba unitaria en `tests/`.
6. Los logs se escriben en `logs/` con codificación UTF-8; la consola nunca debe bloquear la ejecución por problemas de codificación.

## Protección de Datos Personales
El sistema es un instrumento de apoyo analítico: la toma de decisiones
disciplinarias y la evaluación final son competencia exclusiva de los funcionarios e instructores
autorizados del Centro ASTIN.

## Dos reglas importantes
1. Si falta un dato, repórtalo en vez de inventarlo.
2. Registra en `MEMORY.md` todo criterio nuevo que se adopte durante la operación.
