"""Agent-OCR-Signature: deteccion de firmas por densidad de trazado en cajas ROI.

Estrategia hibrida (MEMORY.md seccion 3):
1. Localiza la caja de firma por ANCLAS TEXTUALES ("Firma del aprendiz", etc.),
   con normalizacion de espacios y busqueda insensible a mayusculas.
2. Recorta la Region of Interest (ROI) sobre la linea de firma.
3. Evalua TRES evidencias independientes:
   a. Densidad de pixeles no blancos (umbral > 3.5% por defecto).
   b. Objetos /XObject tipo /Image incrustados en la ROI.
   c. Trazados vectoriales /Drawing en la ROI (descartando lineas delgadas de borde).
"""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

try:
    import pymupdf as fitz  # API moderna de PyMuPDF (sin FutureWarning)
except ImportError:  # pragma: no cover - versiones antiguas
    import fitz  # type: ignore[no-redef]

log = logging.getLogger("astin.firmas")

# Valores por defecto alineados con MEMORY.md
DPI_DEFAULT = 150
UMBRAL_DENSIDAD_DEFAULT = 0.035  # 3.5% de pixeles no blancos
UMBRAL_INTENSIDAD_DEFAULT = 230
FRACCION_LINEA_LLENA = 0.85  # filas/columnas con >=85% de tinta se consideran lineas de borde


@dataclass
class ResultadoFirma:
    """Resultado del analisis de una zona de firma."""

    zona: str
    tiene_firma: bool = False
    ancla_localizada: bool = False
    pagina: Optional[int] = None
    roi_pt: Optional[tuple[float, float, float, float]] = None  # x0, y0, x1, y1 en puntos
    densidad: float = 0.0
    umbral_densidad: float = UMBRAL_DENSIDAD_DEFAULT
    evidencias: list[str] = field(default_factory=list)  # densidad_pixeles | objeto_imagen | trazos_vectoriales
    detalle: str = ""

    @property
    def metodo(self) -> str:
        if not self.ancla_localizada:
            return "zona_no_localizada"
        return "+".join(self.evidencias) if self.evidencias else "sin_evidencia"


def _abrir_pdf(ruta: str | Path):
    """Abre el PDF con tolerancia a placeholders de OneDrive (solo-nube)."""
    try:
        import pymupdf as fitz  # API moderna sin FutureWarning
    except ImportError:  # pragma: no cover
        import fitz

    ruta = Path(ruta)
    limpiar_temp = False
    ruta_lectura = ruta
    try:
        doc = fitz.open(str(ruta_lectura))
    except PermissionError:
        ruta_lectura = Path(tempfile.gettempdir()) / "astin_placeholder" / ruta.name
        ruta_lectura.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(ruta), str(ruta_lectura))
        limpiar_temp = True
        doc = fitz.open(str(ruta_lectura))
    doc._astin_limpiar_temp = limpiar_temp  # type: ignore[attr-defined]
    doc._astin_ruta_temp = ruta_lectura if limpiar_temp else None  # type: ignore[attr-defined]
    return doc


def _cerrar_pdf(doc) -> None:
    ruta_temp = getattr(doc, "_astin_ruta_temp", None)
    doc.close()
    if ruta_temp:
        try:
            Path(ruta_temp).unlink(missing_ok=True)
        except OSError:
            pass


def _texto_normalizado_pagina(pagina) -> tuple[str, dict[int, object]]:
    """Devuelve el texto de la pagina normalizado y el mapeo indice->rect de palabra.

    El mapeo permite reconstruir la geometria (rect) del texto encontrado.
    """
    palabras = pagina.get_text("words")  # (x0, y0, x1, y1, word, block, line, word_no)
    # Reconstruccion directa caracter a caracter con mapeo indice -> rect de palabra:
    caracteres: list[str] = []
    mapa_char: dict[int, object] = {}
    pos = 0
    for palabra in palabras:
        rect = palabra[:4]
        for ch in palabra[4]:
            caracteres.append(ch)
            mapa_char[pos] = rect
            pos += 1
        if palabra is not palabras[-1]:
            caracteres.append(" ")
            mapa_char[pos] = rect
            pos += 1
    return re.sub(r"\s+", " ", "".join(caracteres)).lower(), mapa_char


def _buscar_subtexto_con_rect(pagina, aguja_norm: str) -> Optional[tuple[float, float, float, float]]:
    """Busca `aguja_norm` en el texto de la pagina y devuelve el rect union de las palabras.

    La busqueda es insensible a mayusculas y normaliza cualquier secuencia de
    espacios (el texto del PDF puede partir las palabras por el layout).
    """
    texto_norm, mapa_char = _texto_normalizado_pagina(pagina)
    if not texto_norm:
        return None

    aguja_norm = re.sub(r"\s+", " ", aguja_norm.lower()).strip()
    inicio = texto_norm.find(aguja_norm)
    if inicio < 0:
        return None

    fin = inicio + len(aguja_norm)
    rects = [mapa_char[i] for i in range(inicio, fin) if i in mapa_char]
    if not rects:
        return None
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects)
    y1 = max(r[3] for r in rects)
    return fitz.Rect(x0, y0, x1, y1)


def localizar_ancla(pagina, anclas: list[str]) -> Optional[tuple[float, float, float, float]]:
    """Prueba cada ancla textual y devuelve el primer rect encontrado."""
    for ancla in anclas:
        rect = _buscar_subtexto_con_rect(pagina, ancla)
        if rect is not None:
            return rect
    return None


def _seleccionar_pagina(doc, regla_pagina: str) -> list[int]:
    """Devuelve la lista de indices de pagina a inspeccionar segun la regla."""
    total = doc.page_count
    if not total:
        return []
    if regla_pagina == "ultima":
        return [total - 1]
    if regla_pagina == "primera":
        return [0]
    return list(range(total))


def _construir_roi(ancla: tuple[float, float, float, float], config: dict,
                   ancho_pagina: float, alto_pagina: float,
                   anclas_vecinas: Optional[list[tuple[float, float, float, float]]] = None
                   ) -> list[tuple[float, float, float, float]]:
    """Construye las bandas candidatas de ROI (arriba y/o abajo del ancla).

    El rango horizontal se recorta contra las anclas vecinas (otras cajas de
    firma de la misma pagina) para evitar que la tinta de una caja adyacente
    se filtre en la zona analizada.

    Devuelve una lista de rects (x0, y0, x1, y1) en puntos PDF.
    """
    rect = fitz.Rect(ancla)
    alto_roi = float(config.get("alto_roi_pt", 64))
    separacion = float(config.get("separacion_ancla_pt", 6))
    expansion = float(config.get("expansion_horizontal_factor", 0.35)) * rect.width

    lim_x0 = max(0.0, rect.x0 - expansion)
    lim_x1 = min(ancho_pagina, rect.x1 + expansion)
    for vecina in (anclas_vecinas or []):
        vecina = fitz.Rect(vecina)
        if vecina.x1 <= rect.x0 + 1.0:      # caja vecina a la izquierda
            lim_x0 = max(lim_x0, (rect.x0 + vecina.x1) / 2.0)
        elif vecina.x0 >= rect.x1 - 1.0:    # caja vecina a la derecha
            lim_x1 = min(lim_x1, (rect.x1 + vecina.x0) / 2.0)

    if lim_x0 >= lim_x1:  # recorte degenerado: usar el ancho del ancla
        lim_x0, lim_x1 = rect.x0, rect.x1

    candidatos: list[tuple[float, float, float, float]] = []
    if config.get("buscar_arriba_del_ancla", True):
        candidatos.append((lim_x0, max(0.0, rect.y0 - separacion - alto_roi),
                           lim_x1, max(0.0, rect.y0 - separacion)))
    if config.get("buscar_abajo_del_ancla", False):
        candidatos.append((lim_x0, min(alto_pagina, rect.y1 + separacion),
                           lim_x1, min(alto_pagina, rect.y1 + separacion + alto_roi)))
    return candidatos


def _renderizar_pagina(doc, indice: int, dpi: int) -> np.ndarray:
    """Renderiza la pagina a una matriz numpy BGR (via PyMuPDF)."""
    pagina = doc[indice]
    matriz = fitz.Matrix(dpi / 72.0, dpi / 72.0)
    pixmap = pagina.get_pixmap(matrix=matriz, colorspace=fitz.csRGB, alpha=False)
    arreglo = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3)
    return np.ascontiguousarray(arreglo)


def _umbralizar(bgr: np.ndarray, umbral_intensidad: int) -> np.ndarray:
    """Devuelve mascara booleana de pixeles 'con tinta' (no blancos).

    Usa OpenCV cuando esta disponible; en caso contrario, numpy puro.
    """
    try:
        import cv2

        gris = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        _umbral, mascara = cv2.threshold(gris, umbral_intensidad, 255, cv2.THRESH_BINARY_INV)
        return mascara > 0
    except Exception:  # noqa: BLE001 - fallback numpy
        gris = bgr.mean(axis=2)
        return gris < umbral_intensidad


def _remover_lineas_rectas(mascara: np.ndarray, fraccion: float = FRACCION_LINEA_LLENA) -> np.ndarray:
    """Elimina filas/columnas casi completamente llenas (bordes de cajas y lineas de firma)."""
    resultado = mascara.copy()
    alto, ancho = resultado.shape
    if ancho > 0:
        filas_llenas = resultado.sum(axis=1) >= fraccion * ancho
        resultado[filas_llenas, :] = False
    if alto > 0:
        columnas_llenas = resultado.sum(axis=0) >= fraccion * alto
        resultado[:, columnas_llenas] = False
    return resultado


def densidad_ink(imagen_bgr: np.ndarray, umbral_intensidad: int = UMBRAL_INTENSIDAD_DEFAULT,
                 ignorar_lineas: bool = True) -> float:
    """Calcula la fraccion de pixeles no blancos (densidad de trazado) de una imagen."""
    if imagen_bgr.size == 0:
        return 0.0
    mascara = _umbralizar(imagen_bgr, umbral_intensidad)
    if ignorar_lineas:
        mascara = _remover_lineas_rectas(mascara)
    return float(mascara.mean())


def _evidencia_estructural(pagina, roi_pt: tuple[float, float, float, float]) -> dict[str, bool]:
    """Detecta imagenes incrustadas y trazados vectoriales DENTRO de la ROI.

    Se exige que el CENTRO del objeto caiga dentro de la banda ROI: los
    objetos que solo rozan el borde (sangrado de cajas vecinas) no cuentan.
    """
    roi = fitz.Rect(roi_pt)

    def _centro_dentro(rect) -> bool:
        return roi.contains(fitz.Point((rect.x0 + rect.x1) / 2.0,
                                       (rect.y0 + rect.y1) / 2.0))

    evidencias = {"objeto_imagen": False, "trazos_vectoriales": False}

    try:
        for info in pagina.get_image_info():
            bbox = fitz.Rect(info.get("bbox", (0, 0, 0, 0)))
            if not bbox.is_empty and roi.intersects(bbox) and _centro_dentro(bbox):
                evidencias["objeto_imagen"] = True
                break
    except Exception:  # noqa: BLE001
        pass

    try:
        for dibujo in pagina.get_drawings():
            rect = fitz.Rect(dibujo.get("rect", (0, 0, 0, 0)))
            if rect.is_empty or not roi.intersects(rect) or not _centro_dentro(rect):
                continue
            # Descartar bordes y lineas rectas: trazos puramente lineales sin
            # relleno (rectangulos 're' y lineas 'l') son el marco de la caja.
            tipos_items = {item[0] for item in dibujo.get("items", [])}
            if tipos_items <= {"re", "l"} and not dibujo.get("fill"):
                continue
            # Descartar lineas delgadas residuales (bordes de la caja de firma)
            if rect.width < 2.0 or rect.height < 2.0:
                continue
            evidencias["trazos_vectoriales"] = True
            break
    except Exception:  # noqa: BLE001
        pass

    return evidencias


def _detectar_firma_office(ruta: Path, nombre_zona: str, config_zona: dict,
                           umbral_densidad: float) -> ResultadoFirma:
    """Evalua una zona de firma en formatos nativos Office (.xlsx, .docx).

    Localiza el ancla textual en celdas/parrafos/tablas y verifica si existe
    contenido diligenciado o imagenes incrustadas en la zona de firma.
    """
    resultado = ResultadoFirma(zona=nombre_zona, umbral_densidad=umbral_densidad)
    anclas = [a.lower().strip() for a in config_zona.get("anclas", []) if a]
    ext = ruta.suffix.lower()

    try:
        if ext in {".xlsx", ".xlsm"}:
            import warnings
            import openpyxl

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                wb = openpyxl.load_workbook(str(ruta), data_only=True)
            try:
                for idx_h, nombre_hoja in enumerate(wb.sheetnames):
                    if "instruc" in nombre_hoja.lower() or "aviso" in nombre_hoja.lower():
                        continue
                    ws = wb[nombre_hoja]
                    max_r = min(ws.max_row or 1, 120)
                    max_c = min(ws.max_column or 1, 30)
                    for r in range(1, max_r + 1):
                        for c in range(1, max_c + 1):
                            val = ws.cell(r, c).value
                            if val is None:
                                continue
                            txt = re.sub(r"\s+", " ", str(val)).lower().strip()
                            if any(a in txt for a in anclas):
                                resultado.ancla_localizada = True
                                resultado.pagina = idx_h + 1
                                # Revisar celdas vecinas arriba/abajo/derecha (sin ser otra etiqueta)
                                tiene_valor = False
                                for dr in (-2, -1, 1, 2):
                                    nr = r + dr
                                    if 1 <= nr <= max_r:
                                        v_vec = ws.cell(nr, c).value
                                        if v_vec is not None:
                                            s_vec = str(v_vec).strip()
                                            if s_vec and not any(k in s_vec.lower() for k in ("firma", "nota", "rol:", "anexo", "con el diligenciamiento")):
                                                tiene_valor = True
                                                break
                                if tiene_valor:
                                    resultado.evidencias.append("trazos_vectoriales")
                                    resultado.tiene_firma = True
                                    resultado.detalle = "firma/aval registrado en celda de firma Excel"
                                else:
                                    resultado.detalle = "casilla de firma Excel localizada en blanco"
                                return resultado
            finally:
                wb.close()

        elif ext == ".docx":
            import zipfile
            from docx import Document

            doc = Document(str(ruta))
            for tabla in doc.tables[:15]:
                for r_idx, fila in enumerate(tabla.rows):
                    for c_idx, celda in enumerate(fila.cells):
                        txt = re.sub(r"\s+", " ", celda.text or "").lower().strip()
                        if any(a in txt for a in anclas):
                            resultado.ancla_localizada = True
                            resultado.pagina = 1
                            # Verificar si la celda o la fila superior contiene drawing/imagen o firma textual
                            xml_celda = celda._tc.xml
                            tiene_img = ("w:drawing" in xml_celda) or ("w:pict" in xml_celda)
                            if not tiene_img and r_idx > 0:
                                celda_arriba = tabla.rows[r_idx - 1].cells[min(c_idx, len(tabla.rows[r_idx - 1].cells) - 1)]
                                xml_arriba = celda_arriba._tc.xml
                                txt_arriba = (celda_arriba.text or "").strip()
                                if ("w:drawing" in xml_arriba) or ("w:pict" in xml_arriba):
                                    tiene_img = True
                                elif txt_arriba and not any(k in txt_arriba.lower() for k in ("firma", "observacion", "compromiso", "momento", "concertacion")):
                                    tiene_img = True
                            if tiene_img:
                                resultado.evidencias.append("objeto_imagen")
                                resultado.tiene_firma = True
                                resultado.detalle = "firma detectada en tabla Word"
                            else:
                                resultado.detalle = "casilla de firma Word localizada en blanco"
                            return resultado

        resultado.detalle = "no se localizo la ancla textual de la caja de firma"
        return resultado
    except Exception as exc:  # noqa: BLE001
        resultado.detalle = f"error de analisis Office: {exc}"
        return resultado


def detectar_firma_en_zona(ruta_pdf: str | Path, tipo_formato: str, nombre_zona: str,
                           config_zona: dict, config_firmas: dict) -> ResultadoFirma:
    """Analiza UNA zona de firma de un documento PDF, Excel (.xlsx) o Word (.docx).

    Args:
        ruta_pdf: ruta del archivo.
        tipo_formato: F023 | F147 | F165 (define regla de pagina y anclas).
        nombre_zona: identificador de la caja (ej. FIRMA_INSTRUCTOR).
        config_zona: config de la caja {"anclas": [...]}.
        config_firmas: config global de firmas (dpi, umbrales, etc.).

    Returns:
        ResultadoFirma con el veredicto y las evidencias.
    """
    umbral = float(config_firmas.get("umbral_densidad", UMBRAL_DENSIDAD_DEFAULT))
    ruta_path = Path(ruta_pdf)
    if ruta_path.suffix.lower() in {".xlsx", ".xlsm", ".docx"}:
        return _detectar_firma_office(ruta_path, nombre_zona, config_zona, umbral)

    resultado = ResultadoFirma(
        zona=nombre_zona,
        umbral_densidad=umbral,
    )
    doc = _abrir_pdf(ruta_pdf)
    try:
        dpi = int(config_firmas.get("dpi_render", DPI_DEFAULT))
        config_tipo = config_firmas.get("zonas", {}).get(tipo_formato, {})
        regla_pagina = config_tipo.get("pagina", "ultima")
        anclas = list(config_zona.get("anclas", []))

        paginas = _seleccionar_pagina(doc, regla_pagina)
        for indice in paginas:
            pagina = doc[indice]
            ancla = localizar_ancla(pagina, anclas) if anclas else None
            if ancla is None:
                continue

            # Anclas de las cajas vecinas (para recortar la banda ROI y
            # evitar sangrado de tinta entre cajas adyacentes)
            anclas_vecinas: list[tuple[float, float, float, float]] = []
            for zona_vecina, config_vecina in config_tipo.get("cajas", {}).items():
                if zona_vecina == nombre_zona:
                    continue
                rect_vecina = localizar_ancla(pagina, list(config_vecina.get("anclas", [])))
                if rect_vecina is not None:
                    anclas_vecinas.append(rect_vecina)

            resultado.ancla_localizada = True
            resultado.pagina = indice + 1
            rois = _construir_roi(ancla, config_tipo, pagina.rect.width, pagina.rect.height,
                                  anclas_vecinas=anclas_vecinas)
            if not rois:
                continue

            # Render de la pagina (una sola vez por pagina, reutilizado entre zonas)
            imagen_pagina = _renderizar_pagina(doc, indice, dpi)
            escala = dpi / 72.0
            mejor_densidad = 0.0
            mejor_roi: Optional[tuple[float, float, float, float]] = None
            evidencia_roi: dict[str, bool] = {}

            for roi_pt in rois:
                x0 = int(round(roi_pt[0] * escala))
                y0 = int(round(roi_pt[1] * escala))
                x1 = max(x0 + 1, int(round(roi_pt[2] * escala)))
                y1 = max(y0 + 1, int(round(roi_pt[3] * escala)))
                recorte = imagen_pagina[y0:y1, x0:x1]
                densidad = densidad_ink(
                    recorte,
                    umbral_intensidad=int(config_firmas.get("umbral_intensidad_pixel", UMBRAL_INTENSIDAD_DEFAULT)),
                    ignorar_lineas=bool(config_firmas.get("ignorar_lineas_rectas", True)),
                )
                if densidad > mejor_densidad:
                    mejor_densidad = densidad
                    mejor_roi = roi_pt
                    evidencia_roi = _evidencia_estructural(pagina, roi_pt)

            resultado.densidad = round(mejor_densidad, 4)
            resultado.roi_pt = mejor_roi

            if mejor_densidad >= resultado.umbral_densidad:
                resultado.evidencias.append("densidad_pixeles")
            if evidencia_roi.get("objeto_imagen"):
                resultado.evidencias.append("objeto_imagen")
            if evidencia_roi.get("trazos_vectoriales"):
                resultado.evidencias.append("trazos_vectoriales")

            resultado.tiene_firma = bool(resultado.evidencias)
            if resultado.tiene_firma:
                resultado.detalle = (f"firma detectada (densidad={resultado.densidad:.2%}, "
                                     f"evidencias={resultado.metodo})")
            else:
                resultado.detalle = f"sin evidencia de firma (densidad={resultado.densidad:.2%})"
            return resultado

        resultado.detalle = "no se localizo la ancla textual de la caja de firma"
        return resultado
    except Exception as exc:  # noqa: BLE001
        log.warning("Error analizando firma %s/%s en '%s': %s", tipo_formato, nombre_zona, Path(ruta_pdf).name, exc)
        resultado.detalle = f"error de analisis: {exc}"
        return resultado
    finally:
        _cerrar_pdf(doc)


def detectar_firmas_formato(ruta_pdf: str | Path, tipo_formato: str,
                            config_firmas: dict) -> dict[str, ResultadoFirma]:
    """Analiza TODAS las cajas de firma definidas para un tipo de formato.

    Returns:
        Diccionario {nombre_zona: ResultadoFirma}.
    """
    config_tipo = config_firmas.get("zonas", {}).get(tipo_formato, {})
    cajas = config_tipo.get("cajas", {})
    resultados: dict[str, ResultadoFirma] = {}
    for nombre_zona, config_zona in cajas.items():
        resultados[nombre_zona] = detectar_firma_en_zona(
            ruta_pdf, tipo_formato, nombre_zona, config_zona, config_firmas
        )
    return resultados


def tiene_imagenes_pagina(ruta_pdf: str | Path, indice_pagina: int = -1) -> bool:
    """Indica si la pagina contiene objetos /XObject tipo /Image (respaldo estructural)."""
    doc = _abrir_pdf(ruta_pdf)
    try:
        if doc.page_count == 0:
            return False
        pagina = doc[indice_pagina]
        return len(pagina.get_images(full=True)) > 0
    finally:
        _cerrar_pdf(doc)
