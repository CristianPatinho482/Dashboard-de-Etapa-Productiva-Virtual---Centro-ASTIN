"""Agent-ETL-Parser: extraccion de texto y clasificacion estructural de documentos.

La clasificacion se basa EXCLUSIVAMENTE en el contenido textual interno del
archivo (primeras paginas), nunca en el nombre del archivo, de acuerdo con la
matriz de expresiones regulares definida en MEMORY.md seccion 2.

Tipos documentales: F165, F023, F147, ARL, CARTA_EMPRESA, DESCONOCIDO.
"""

from __future__ import annotations

import io
import logging
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

log = logging.getLogger("astin.classifier")

# ---------------------------------------------------------------------------
# Matriz canonica de clasificacion (MEMORY.md seccion 2).
#
# Cada tipo documental tiene:
#   - "fuertes": claves decisivas de inclusion (su coincidencia define el tipo).
#   - "debil":   claves de confirmacion que, POR SI SOLAS, nunca clasifican
#                (evitan falsos positivos cruzados: la bitacora F-147 contiene
#                'Decreto 055', el F-023 contiene 'afiliacion a la ARL' y las
#                cartas de empresa mencionan 'etapa productiva').
#   - "peso":    prioridad del tipo.
#
# Todos los patrones de MEMORY.md se conservan; solo se jerarquizan.
# ---------------------------------------------------------------------------
MATRIZ_PATRONES: dict[str, dict] = {
    "F165": {
        "peso": 30,
        "fuertes": (
            r"GFPI[-\s]?F[-\s]?165",
            r"SELECCI[ÓO]N\s+(?:MODIFICACI[ÓO]N|DE)\s+ALTERNATIVA",
            r"CONTRATO\s+DE\s+APRENDIZAJE",
        ),
        "debil": (),
    },
    "F023": {
        "peso": 25,
        "fuertes": (
            r"GFPI[-\s]?F[-\s]?023",
            r"FORMATO\s+DE\s+PLANEACI[ÓO]N[\s,]+SEGUIMIENTO\s+Y\s+EVALUACI[ÓO]N",
            r"PLANEACI[ÓO]N[\s,]+SEGUIMIENTO\s+Y\s+EVALUACI[ÓO]N",
        ),
        "debil": (
            r"ETAPA\s+PRODUCTIVA",
        ),
    },
    "F147": {
        "peso": 40,
        "fuertes": (
            r"GFPI[-\s]?F[-\s]?147",
            r"BIT[ÁA]CORA\s+DE\s+SEGUIMIENTO",
            r"BIT[ÁA]CORA\s+N[O°]",
        ),
        "debil": (),
    },
    "ARL": {
        "peso": 20,
        "fuertes": (
            r"POSITIVA",
            r"AXA\s+COLPATRIA|COLPATRIA",
            r"\bSURA\b",
            r"RIESGOS\s+LABORALES",
            r"CERTIFICADO\s+DE\s+AFILIACI[ÓO]N",
            r"AFILIACI[ÓO]N[^.]{0,60}ARL",
            r"ADMINISTRADORA\s+DE\s+RIESGOS",
        ),
        "debil": (
            r"DECRETO\s+055",
        ),
    },
    "CARTA_EMPRESA": {
        "peso": 15,
        "fuertes": (
            r"CERTIFICA\s+QUE",
            r"CUMPLI[ÓO]\s+SATISFACTORIAMENTE",
            r"PASANT[ÍI]A",
            r"V[ÍI]NCULO\s+LABORAL",
            r"HORAS\s+PR[ÁA]CTICAS",
        ),
        "debil": (),
    },
}

# Regex de codigo de formulario: su coincidencia otorga un bonus de prioridad
REGEX_CODIGO_FORMULARIO: dict[str, re.Pattern[str]] = {
    tipo: re.compile(config["fuertes"][0], re.IGNORECASE)
    for tipo, config in MATRIZ_PATRONES.items()
}

# ---------------------------------------------------------------------------
# Extraccion de campos estructurados
# ---------------------------------------------------------------------------
REGEX_DOCUMENTO = re.compile(
    r"(?:N[UÚ]MERO|No\.?|N°|#)\s*(?:DE\s*)?(?:DOCUMENTO|IDENTIFICACI[ÓO]N|C[ÉE]DULA)"
    r"[:\s]*([0-9]{6,12})",
    re.IGNORECASE,
)
REGEX_BITACORA_NUMERO = re.compile(
    r"BIT[ÁA]CORA\s+N[O°]?\s*[°:#.]?\s*(\d{1,2})", re.IGNORECASE
)
REGEX_PERIODO_BITACORA = re.compile(
    r"(?:PER[ÍI]ODO\s+A\s+REPORTAR|DESDE)\s*[:\s]*(\d{1,2}/\d{1,2}/\d{2,4})"
    r"\s*(?:HASTA|AL)\s*(\d{1,2}/\d{1,2}/\d{2,4})",
    re.IGNORECASE,
)
REGEX_FECHA_INICIO_EP = re.compile(
    r"FECHA\s+INICIO\s+(?:DE\s+)?ETAPA\s+PRODUCTIVA\s*[:\s]*(?:\(\s*DD/MM/AA(?:AA)?\s*\)\s*)?(\d{1,2}/\d{1,2}/\d{2,4})",
    re.IGNORECASE,
)
REGEX_FECHA_FIN_EP = re.compile(
    r"FECHA\s+FIN\s+(?:DE\s+)?(?:LA\s+EJECUCI[ÓO]N\s+DE\s+LA\s+)?ETAPA\s+PRODUCTIVA\s*[:\s]*(?:\(\s*DD/MM/AA(?:AA)?\s*\)\s*)?(\d{1,2}/\d{1,2}/\d{2,4})",
    re.IGNORECASE,
)
REGEX_FECHA_AFILIACION_ARL = re.compile(
    r"FECHA\s+DE\s+(?:AFILIACI[ÓO]N|INGRESO)\s+(?:A\s+LA\s+)?ARL(?:\s*\(\s*SI\s+APLICA\s*\))?\s*[:\s]*(?:\(\s*DD/MM/AA(?:AA)?\s*\)\s*)?(\d{1,2}/\d{1,2}/\d{2,4})",
    re.IGNORECASE,
)
# Patrones para certificados de ARL emitidos por la aseguradora
REGEX_FECHA_ARL_DOC = (
    re.compile(r"FECHA\s+DE\s+AFILIACI[ÓO]N\s*[:\s]*(\d{1,2}/\d{1,2}/\d{2,4})", re.IGNORECASE),
    re.compile(r"AFILIACI[ÓO]N[^0-9]{0,40}(\d{1,2}/\d{1,2}/\d{2,4})", re.IGNORECASE),
    re.compile(r"INICIO\s+DE\s+COBERTURA\s*[:\s]*(\d{1,2}/\d{1,2}/\d{2,4})", re.IGNORECASE),
    re.compile(r"VIGENCIA\s+DESDE\s*[:\s]*(\d{1,2}/\d{1,2}/\d{2,4})", re.IGNORECASE),
)
REGEX_FECHA_GENERICA = re.compile(r"\b(\d{1,2}/\d{1,2}/\d{4})\b")
REGEX_VISTO_BUENO = re.compile(r"Vo\.?\s?Bo\.?", re.IGNORECASE)
REGEX_MARCA_X = re.compile(r"\(\s*[xX]\s*\)")

# Nombre del aprendiz en formatos SENA y certificados:
#   "Nombre completo: Vanesa Galindo González"
#   "Nombre completo del aprendiz: Vanesa Galindo Gonzalez"
#   "Nombres y apellidos: Vanesa Galindo Gonzalez"
#   "Nombres: Vanesa Galindo Gonzalez"
REGEX_NOMBRE_APRENDIZ = re.compile(
    r"(?:NOMBRES?\s+Y\s+APELLIDOS?|NOMBRE\s+COMPLETO(?:\s+DEL\s+APRENDIZ)?"
    r"|NOMBRES?\s+DEL\s+APRENDIZ|NOMBRES?)\s*:\s*"
    r"([A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’.\-]*"
    r"(?:\s+[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’.\-]*){1,7})",
    re.IGNORECASE,
)
# Alternativa: "El aprendiz Vanesa Galindo Gonzalez identificado con cédula ..."
REGEX_NOMBRE_APRENDIZ_EN_FRASE = re.compile(
    r"\bAPRENDIZ\s+([A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’.\-]*"
    r"(?:\s+[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’.\-]*){1,5}?)"
    r"\s+IDENTIFICAD[OA]\s+CON\b",
    re.IGNORECASE,
)
_PALABRAS_CORTE_NOMBRE = {
    "n", "no", "nro", "numero", "identificacion", "cedula", "documento",
    "fecha", "programa", "ficha", "regional", "centro", "firma", "nombre",
    "nombres", "apellido", "apellidos", "telefono", "correo", "direccion",
    "domicilio", "administradora", "riesgos", "laborales", "autorizada",
    "certificado", "certifica", "seguros", "compania", "poliza", "afiliacion",
    "sistema", "general", "nit", "datos", "tipo", "aprendiz", "aprendices",
    "contacto", "telefonico", "celular", "electronico", "genero", "estado",
    "civil", "ciudad", "municipio", "departamento", "formato", "proceso",
}


def _limpiar_nombre_extraido(valor: str) -> Optional[str]:
    """Recorta etiquetas contiguas (p. ej. 'N° de identificación') y normaliza."""
    tokens = [t for t in (valor or "").split() if t]
    resultado: list[str] = []
    for token in tokens:
        clave = "".join(c for c in unicodedata.normalize("NFKD", token)
                        if not unicodedata.combining(c)).lower()
        if clave in _PALABRAS_CORTE_NOMBRE:
            break
        resultado.append(token)
    while resultado and len(resultado[-1]) <= 1:
        resultado.pop()
    if len(resultado) < 2:
        return None
    return " ".join(resultado).upper()


def _extraer_nombre_aprendiz(texto_norm: str) -> Optional[str]:
    """Extrae el nombre completo del aprendiz de una etiqueta textual del PDF."""
    match = REGEX_NOMBRE_APRENDIZ.search(texto_norm or "")
    if not match:
        match = REGEX_NOMBRE_APRENDIZ_EN_FRASE.search(texto_norm or "")
    if not match:
        return None
    return _limpiar_nombre_extraido(match.group(1))


@dataclass
class DocumentoClasificado:
    """Resultado de la clasificacion de un archivo."""

    ruta: str
    tipo: str = "DESCONOCIDO"  # F165 | F023 | F147 | ARL | CARTA_EMPRESA | DESCONOCIDO
    confianza: float = 0.0
    patrones_coincidentes: list[str] = field(default_factory=list)
    num_paginas: int = 0
    paginas_analizadas: int = 0
    texto_normalizado: str = ""
    # Campos extraidos
    numero_documento: Optional[str] = None
    nombre_aprendiz: Optional[str] = None
    alternativa: Optional[str] = None  # GFPI-F-165: alternativa de etapa productiva
    bitacora_numero: Optional[int] = None
    periodo_desde: Optional[str] = None
    periodo_hasta: Optional[str] = None
    fecha_inicio_ep: Optional[str] = None
    fecha_fin_ep: Optional[str] = None
    fecha_afiliacion_arl: Optional[str] = None
    arl_respondida_si: bool = False
    visto_bueno: bool = False
    seleccion_marcada: bool = False
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None


def normalizar_texto(texto: str) -> str:
    """Colapsa espacios, saltos y tabulaciones a un solo espacio (conserva contenido)."""
    return re.sub(r"\s+", " ", texto or "").strip()


def _extraer_texto_fitz(ruta: Path, max_paginas: int) -> str:
    """Extrae el texto de las primeras `max_paginas` usando PyMuPDF."""
    try:
        import pymupdf as fitz  # API moderna sin FutureWarning
    except ImportError:  # pragma: no cover
        import fitz

    doc = fitz.open(str(ruta))
    try:
        if doc.needs_pass:
            raise ValueError("documento cifrado o protegido con contrasena")
        partes: list[str] = []
        for indice in range(min(max_paginas, doc.page_count)):
            partes.append(doc[indice].get_text("text"))
        return "\n".join(partes)
    finally:
        doc.close()


def _extraer_texto_pdfplumber(ruta: Path, max_paginas: int) -> str:
    """Extraccion de respaldo con pdfplumber (solo si PyMuPDF falla)."""
    import pdfplumber

    partes: list[str] = []
    with pdfplumber.open(str(ruta)) as pdf:
        for pagina in pdf.pages[:max_paginas]:
            partes.append(pagina.extract_text() or "")
    return "\n".join(partes)


def _extraer_texto_ocr(ruta: Path) -> str:
    """OCR opcional para imagenes (requiere pytesseract + binario Tesseract instalado).

    Si Tesseract no esta disponible, devuelve cadena vacia y registra aviso.
    """
    try:
        import pytesseract
        from PIL import Image

        imagen = Image.open(str(ruta))
        return pytesseract.image_to_string(imagen, lang="spa") or ""
    except Exception as exc:  # noqa: BLE001 - degradacion controlada
        log.warning("OCR no disponible para '%s': %s", ruta.name, exc)
        return ""


def _copiar_placeholder(ruta: Path) -> Path:
    """Copia el archivo a un directorio temporal local.

    Util cuando el archivo vive en OneDrive y aun no esta materializado en disco
    (placeholder solo-nube), lo que puede producir PermissionError al abrirlo.
    """
    destino = Path(tempfile.gettempdir()) / "astin_placeholder" / ruta.name
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(ruta), str(destino))
    return destino


def _formatear_celda_excel(valor) -> str:
    """Convierte un valor de celda Excel a texto legible (fechas -> DD/MM/AAAA)."""
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _extraer_texto_xlsx(ruta: Path) -> str:
    """Extrae texto estructurado de un libro Excel (.xlsx/.xlsm) oficial SENA.

    Prioriza las hojas de formulario diligenciable sobre las de instrucciones y
    emite tanto las filas horizontales como los pares verticales (etiqueta en
    fila N, valor en fila N+1) para preservar la relacion campo->valor de los
    formatos GFPI-F-165 y GFPI-F-147.
    """
    import warnings
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(str(ruta), data_only=True)

    try:
        def _prioridad_hoja(nombre: str) -> int:
            n = nombre.lower()
            if "aviso" in n or "lista" in n or n == "hoja1":
                return 3
            if "instruc" in n:
                return 2
            if any(k in n for k in ("indiv", "bitacora", "bitácora", "formato", "seleccion", "selección")):
                return 0
            return 1

        hojas = sorted(wb.sheetnames, key=_prioridad_hoja)
        partes: list[str] = []
        pares_verticales: list[str] = []

        for nombre in hojas:
            if _prioridad_hoja(nombre) >= 3:
                continue
            ws = wb[nombre]
            max_r = min(ws.max_row or 1, 120)
            max_c = min(ws.max_column or 1, 40)
            for r in range(1, max_r + 1):
                fila_txt: list[str] = []
                for c in range(1, max_c + 1):
                    texto_celda = _formatear_celda_excel(ws.cell(r, c).value)
                    if not texto_celda:
                        continue
                    fila_txt.append(texto_celda)
                    if r < max_r and _prioridad_hoja(nombre) == 0:
                        texto_abajo = _formatear_celda_excel(ws.cell(r + 1, c).value)
                        if texto_abajo and texto_abajo != texto_celda:
                            pares_verticales.append(f"{texto_celda}: {texto_abajo}")
                if fila_txt:
                    partes.append(" ".join(fila_txt))
        return "\n".join(partes + pares_verticales)
    finally:
        wb.close()


def _celda_marcada_x(valor) -> bool:
    """True si la celda contiene una marca 'x' o 'X' (ignorando espacios)."""
    return str(valor or "").strip().upper() == "X"


def _limpiar_texto_celda(valor) -> str:
    if valor is None:
        return ""
    return " ".join(str(valor).split()).strip()


def extraer_alternativa_f165_xlsx(ruta: str | Path) -> Optional[str]:
    """Lee la alternativa seleccionada en la seccion 3 del GFPI-F-165 (Excel).

    Coordenadas oficiales del formato:
      - Marca en E21:E31 -> texto de la alternativa a la izquierda en D23:D31.
      - Marca en H23:I31 -> texto de la alternativa a la izquierda en G23:G31.

    El aprendiz debe marcar una y solo una alternativa. Si hay varias
    alternativas distintas marcadas, no se asume ninguna y se registra un aviso.
    """
    ruta = Path(ruta)
    ruta_lectura = ruta
    limpiar_temp = False
    try:
        import warnings
        import openpyxl

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                wb = openpyxl.load_workbook(str(ruta_lectura), data_only=True)
        except PermissionError:
            ruta_lectura = _copiar_placeholder(ruta)
            limpiar_temp = True
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                wb = openpyxl.load_workbook(str(ruta_lectura), data_only=True)

        try:
            seleccionadas: list[str] = []
            for ws in wb.worksheets:
                # Bloque E21:E31; etiqueta en D23:D31
                for fila in range(21, 32):
                    if not _celda_marcada_x(ws.cell(fila, 5).value):
                        continue
                    if fila < 23:
                        log.warning("GFPI-F-165 '%s': marca en E%d sin alternativa asociada.",
                                    ruta.name, fila)
                        continue
                    etiqueta = _limpiar_texto_celda(ws.cell(fila, 4).value)
                    if etiqueta:
                        seleccionadas.append(etiqueta)
                # Bloque H23:I31; etiqueta en G23:G31
                for fila in range(23, 32):
                    marca_h = _celda_marcada_x(ws.cell(fila, 8).value)
                    marca_i = _celda_marcada_x(ws.cell(fila, 9).value)
                    if not (marca_h or marca_i):
                        continue
                    etiqueta = _limpiar_texto_celda(ws.cell(fila, 7).value)
                    if etiqueta:
                        seleccionadas.append(etiqueta)

            if not seleccionadas:
                return None
            unicas = list(dict.fromkeys(seleccionadas))
            if len(unicas) > 1:
                log.warning(
                    "GFPI-F-165 '%s': se encontraron varias alternativas marcadas (%s); "
                    "no se asume ninguna.", ruta.name, " | ".join(unicas),
                )
                return None
            return unicas[0]
        finally:
            wb.close()
    except Exception as exc:  # noqa: BLE001 - degradacion controlada
        log.warning("No se pudo leer la alternativa del GFPI-F-165 '%s': %s",
                    ruta.name, exc)
        return None
    finally:
        if limpiar_temp and ruta_lectura != ruta:
            try:
                ruta_lectura.unlink(missing_ok=True)
            except OSError:
                pass


def _extraer_texto_docx(ruta: Path) -> str:
    """Extrae texto de parrafos y tablas de un documento Word (.docx) oficial SENA."""
    from docx import Document

    doc = Document(str(ruta))
    partes: list[str] = []
    for parrafo in doc.paragraphs:
        txt = parrafo.text.strip()
        if txt:
            partes.append(txt)
    for tabla in doc.tables[:15]:
        for fila in tabla.rows:
            vistos: set[int] = set()
            celdas_fila: list[str] = []
            for celda in fila.cells:
                ident = id(celda._tc)
                if ident in vistos:
                    continue
                vistos.add(ident)
                txt = celda.text.strip()
                if txt:
                    celdas_fila.append(txt)
            if celdas_fila:
                partes.append(" ".join(celdas_fila))
    return "\n".join(partes)


def extraer_texto_archivo(ruta: str | Path, max_paginas: int = 2) -> str:
    """Extrae el texto de un PDF, Word (.docx), Excel (.xlsx) o imagen con tolerancia a fallos.

    Estrategia:
    - PDF: PyMuPDF -> pdfplumber (fallback PDF).
    - Excel (.xlsx/.xlsm): openpyxl con priorizacion de hojas de formulario y pares verticales.
    - Word (.docx): python-docx (parrafos + tablas principales).
    - Imagenes: OCR opcional via pytesseract.
    Si el archivo es un placeholder de OneDrive, se copia a disco local primero.
    """
    ruta = Path(ruta)
    extension = ruta.suffix.lower()
    limpiar_temp = False
    ruta_lectura = ruta

    try:
        if extension == ".pdf":
            try:
                texto = _extraer_texto_fitz(ruta_lectura, max_paginas)
            except PermissionError:
                # Intentar copiar el placeholder de OneDrive primero
                ruta_lectura = _copiar_placeholder(ruta)
                limpiar_temp = True
                texto = _extraer_texto_fitz(ruta_lectura, max_paginas)
            if not texto.strip():
                try:
                    texto = _extraer_texto_pdfplumber(ruta_lectura, max_paginas)
                except Exception as exc:  # noqa: BLE001
                    # Si pdfplumber también falla, podría ser un PDF cifrado/contrasena
                    log.warning(
                        "No fue posible extraer texto del PDF '%s': posible archivo cifrado o protegido con contrasena. Error: %s",
                        ruta.name,
                        exc,
                    )
                    return "[ARCHIVO PDF PROTEGIDO: No se pudo extraer texto - archivo cifrado o protegido con contrasena]"
            return texto
        if extension in {".xlsx", ".xlsm"}:
            try:
                return _extraer_texto_xlsx(ruta_lectura)
            except PermissionError:
                ruta_lectura = _copiar_placeholder(ruta)
                limpiar_temp = True
                return _extraer_texto_xlsx(ruta_lectura)
        if extension == ".docx":
            try:
                return _extraer_texto_docx(ruta_lectura)
            except PermissionError:
                ruta_lectura = _copiar_placeholder(ruta)
                limpiar_temp = True
                return _extraer_texto_docx(ruta_lectura)
        if extension in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
            return _extraer_texto_ocr(ruta)
        return ""
    except Exception as exc:  # noqa: BLE001 - captura general controlada
        log.warning("No fue posible extraer texto de '%s': %s", ruta.name, exc)
        return ""
    finally:
        if limpiar_temp and ruta_lectura != ruta:
            try:
                ruta_lectura.unlink(missing_ok=True)
            except OSError:
                pass


def _evaluar_tipo(texto_norm: str, patrones_extra: Optional[dict[str, list[str]]] = None,
                  bonus_codigo: int = 15) -> tuple[str, float, list[str]]:
    """Evalua la matriz de patrones contra el texto y devuelve (tipo, confianza, coincidencias).

    Un tipo solo compite si coincide al menos UNA clave fuerte. Las claves
    debiles solo suman puntos de confirmacion cuando el tipo ya es candidato.
    """
    puntajes: dict[str, float] = {}
    coincidencias: list[str] = []

    for tipo, config in MATRIZ_PATRONES.items():
        peso = config["peso"]
        fuertes_coinciden = 0
        for patron in config["fuertes"]:
            if re.search(patron, texto_norm, re.IGNORECASE):
                fuertes_coinciden += 1
                coincidencias.append(f"{tipo}::{patron}")
        if fuertes_coinciden == 0:
            continue  # sin clave fuerte, el tipo no compite

        puntaje = float(peso)
        if REGEX_CODIGO_FORMULARIO[tipo].search(texto_norm):
            puntaje += bonus_codigo
        for patron in config["debil"]:
            if re.search(patron, texto_norm, re.IGNORECASE):
                puntaje += 3.0
                coincidencias.append(f"{tipo}::(debil)::{patron}")
        puntajes[tipo] = puntaje

    for tipo, patrones in (patrones_extra or {}).items():
        for patron in patrones:
            if re.search(patron, texto_norm, re.IGNORECASE):
                coincidencias.append(f"{tipo}::EXTRA::{patron}")
                puntajes[tipo] = puntajes.get(tipo, 0.0) + 5.0

    if not puntajes:
        return "DESCONOCIDO", 0.0, coincidencias

    tipo_ganador = max(puntajes, key=puntajes.get)
    max_puntaje = puntajes[tipo_ganador]
    total_puntajes = sum(p for p in puntajes.values() if p > 0)
    confianza = round(max_puntaje / total_puntajes, 3) if total_puntajes else 0.0
    return tipo_ganador, confianza, coincidencias


def _extraer_campos(tipo: str, texto_norm: str, doc: DocumentoClasificado) -> None:
    """Rellena los campos estructurados del documento segun su tipo."""
    match_doc = REGEX_DOCUMENTO.search(texto_norm)
    if match_doc:
        doc.numero_documento = match_doc.group(1)

    doc.nombre_aprendiz = _extraer_nombre_aprendiz(texto_norm)

    if tipo == "F147":
        match_num = REGEX_BITACORA_NUMERO.search(texto_norm)
        if match_num:
            doc.bitacora_numero = int(match_num.group(1))
        match_periodo = REGEX_PERIODO_BITACORA.search(texto_norm)
        if match_periodo:
            doc.periodo_desde = match_periodo.group(1)
            doc.periodo_hasta = match_periodo.group(2)
        if re.search(r"SE\s+ENCUENTRA\s+AFILIADO\s+A\s+LA\s+ARL\?[\s\S]{0,80}\bSI\b",
                     texto_norm, re.IGNORECASE):
            doc.arl_respondida_si = True

    elif tipo == "F023":
        match_inicio = REGEX_FECHA_INICIO_EP.search(texto_norm)
        if match_inicio:
            doc.fecha_inicio_ep = match_inicio.group(1)
        match_fin = REGEX_FECHA_FIN_EP.search(texto_norm)
        if match_fin:
            doc.fecha_fin_ep = match_fin.group(1)
        match_arl = REGEX_FECHA_AFILIACION_ARL.search(texto_norm)
        if match_arl:
            doc.fecha_afiliacion_arl = match_arl.group(1)

    elif tipo == "ARL":
        for patron in REGEX_FECHA_ARL_DOC:
            match_arl = patron.search(texto_norm)
            if match_arl:
                doc.fecha_afiliacion_arl = match_arl.group(1)
                break
        if not doc.fecha_afiliacion_arl:
            fechas = REGEX_FECHA_GENERICA.findall(texto_norm)
            if fechas:
                doc.fecha_afiliacion_arl = fechas[0]
                log.debug("Fecha ARL tomada de la primera fecha generica del documento.")

    elif tipo == "F165":
        if REGEX_VISTO_BUENO.search(texto_norm):
            doc.visto_bueno = True
        if REGEX_MARCA_X.search(texto_norm):
            doc.seleccion_marcada = True


def clasificar_archivo(ruta: str | Path, max_paginas: int = 2,
                       patrones_extra: Optional[dict[str, list[str]]] = None,
                       bonus_codigo: int = 15) -> DocumentoClasificado:
    """Clasifica un archivo PDF/imagen por su contenido estructural interno.

    Args:
        ruta: ruta del archivo.
        max_paginas: paginas a analizar (MEMORY.md: primeras 2).
        patrones_extra: patrones adicionales opcionales desde config.json.
        bonus_codigo: bonus de prioridad por coincidencia del codigo de formulario.

    Returns:
        DocumentoClasificado con tipo, confianza y campos extraidos.
    """
    ruta = Path(ruta)
    resultado = DocumentoClasificado(ruta=str(ruta))

    try:
        texto = extraer_texto_archivo(ruta, max_paginas=max_paginas)
        texto_norm = normalizar_texto(texto)
        resultado.texto_normalizado = texto_norm

        if not texto_norm:
            resultado.error = "sin texto extraible (escaneo sin capa OCR o archivo vacio/cifrado)"
            resultado.tipo = "DESCONOCIDO"
            return resultado

        tipo, confianza, coincidencias = _evaluar_tipo(
            texto_norm, patrones_extra=patrones_extra, bonus_codigo=bonus_codigo
        )
        resultado.tipo = tipo
        resultado.confianza = confianza
        resultado.patrones_coincidentes = coincidencias

        _extraer_campos(tipo, texto_norm, resultado)

        if resultado.tipo == "F165" and ruta.suffix.lower() in {".xlsx", ".xlsm"}:
            alternativa = extraer_alternativa_f165_xlsx(ruta)
            if alternativa:
                resultado.alternativa = alternativa
                resultado.seleccion_marcada = True

        log.debug("Clasificado '%s' como %s (confianza=%.2f)", ruta.name, tipo, confianza)
    except Exception as exc:  # noqa: BLE001
        resultado.error = f"error de procesamiento: {exc}"
        resultado.tipo = "DESCONOCIDO"
        log.warning("Error al clasificar '%s': %s", ruta.name, exc)
    return resultado


def clasificar_lote(archivos: list[str | Path], max_paginas: int = 2,
                    patrones_extra: Optional[dict[str, list[str]]] = None,
                    bonus_codigo: int = 15) -> list[DocumentoClasificado]:
    """Clasifica una lista de archivos en lote."""
    return [
        clasificar_archivo(p, max_paginas=max_paginas,
                           patrones_extra=patrones_extra, bonus_codigo=bonus_codigo)
        for p in archivos
    ]


def parsear_fecha(valor: Optional[str]) -> Optional[datetime]:
    """Convierte 'dd/mm/aaaa' a datetime. Devuelve None si no es valido."""
    if not valor:
        return None
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", valor.strip())
    if not match:
        return None
    dia, mes, anio = (int(parte) for parte in match.groups())
    if anio < 100:
        anio += 2000
    try:
        return datetime(anio, mes, dia)
    except ValueError:
        return None
