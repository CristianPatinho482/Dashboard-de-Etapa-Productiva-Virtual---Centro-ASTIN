"""Fixtures compartidas: generacion de documentos PDF sinteticos para pruebas.

Se usa PyMuPDF (fitz) para fabricar documentos con el contenido estructural
que el sistema clasifica: textos oficiales SENA, anclas de firma, trazos
simulados (bezier), bordes de caja e imagenes incrustadas.
"""

from __future__ import annotations

import io
import random
from pathlib import Path

import pytest

try:
    import pymupdf as fitz  # API moderna de PyMuPDF (sin FutureWarning)
except ImportError:  # pragma: no cover - versiones antiguas
    import fitz  # type: ignore[no-redef]


def _nuevo_documento():
    doc = fitz.open()
    pagina = doc.new_page(width=595, height=842)  # A4 en puntos
    return doc, pagina


def _insertar_lineas(pagina, lineas: list[str], x: float = 50, y0: float = 60,
                     paso: float = 20, tamano: int = 10) -> float:
    y = y0
    for linea in lineas:
        pagina.insert_text((x, y), linea, fontsize=tamano)
        y += paso
    return y


def dibujar_garabato(pagina, rect, curvas: int = 18, ancho: float = 1.6):
    """Dibuja trazos tipo firma (curvas bezier) dentro de `rect` (fitz.Rect)."""
    rnd = random.Random(42)  # determinista
    for _ in range(curvas):
        puntos = [
            fitz.Point(rect.x0 + rnd.uniform(0.05, 0.95) * rect.width,
                       rect.y0 + rnd.uniform(0.05, 0.95) * rect.height)
            for _ in range(4)
        ]
        pagina.draw_bezier(puntos[0], puntos[1], puntos[2], puntos[3],
                           width=ancho, color=(0.1, 0.1, 0.4))


def _imagen_garabato_png(ancho: int = 280, alto: int = 110) -> bytes:
    """PNG en memoria con un garabato (simula firma escaneada incrustada)."""
    from PIL import Image, ImageDraw

    imagen = Image.new("RGB", (ancho, alto), (255, 255, 255))
    dibujo = ImageDraw.Draw(imagen)
    rnd = random.Random(7)
    for _ in range(14):
        puntos = [(rnd.uniform(10, ancho - 10), rnd.uniform(10, alto - 10)) for _ in range(6)]
        dibujo.line(puntos, fill=(20, 20, 120), width=4)
    buffer = io.BytesIO()
    imagen.save(buffer, format="PNG")
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Generadores por tipo documental
# ---------------------------------------------------------------------------
def crear_f023(ruta: str | Path, *, firmas: dict[str, bool] | None = None,
               solo_bordes: bool = False, con_imagen_firma: bool = False,
               incluir_fecha_arl: bool = True) -> Path:
    """Crea un GFPI-F-023 con las 3 cajas de firma al pie.

    Args:
        firmas: dict {"aprendiz": bool, "instructor": bool, "coformador": bool}.
        solo_bordes: si es True, dibuja solo los bordes de las cajas (sin tinta).
        con_imagen_firma: si es True, incrusta una imagen de firma en la caja del instructor.
        incluir_fecha_arl: incluye el campo 'Fecha de afiliación a la ARL: dd/mm/aaaa'.
    """
    ruta = Path(ruta)
    doc, pagina = _nuevo_documento()
    lineas = [
        "GFPI-F-023 Versión: 06",
        "FORMATO DE PLANEACIÓN, SEGUIMIENTO Y EVALUACIÓN ETAPA PRODUCTIVA",
        "Regional: VALLE   Centro de formación: Centro Nacional de Asistencia Técnica a la Industria - ASTIN",
        "Nombre completo: Vanesa Galindo González   N° de identificación: 1012916660",
        "Fecha inicio etapa productiva: 08/05/2026",
        "Fecha fin de etapa productiva: 08/11/2026",
    ]
    if incluir_fecha_arl:
        lineas.append("Fecha de afiliación a la ARL: 05/05/2026")
    _insertar_lineas(pagina, lineas)

    # Zonas de firma al pie (pagina final)
    anclas = {
        "aprendiz": ("Firma del aprendiz", 60.0),
        "instructor": ("Firma del instructor de seguimiento", 230.0),
        "coformador": ("Firma del ente co-formador", 400.0),
    }
    y_ancla = 700.0
    firmas = firmas or {}
    for clave, (texto, x) in anclas.items():
        pagina.insert_text((x, y_ancla), texto, fontsize=10)
        caja = fitz.Rect(x - 6, y_ancla - 72, x + 170, y_ancla - 8)
        pagina.draw_rect(caja, width=1, color=(0.6, 0.6, 0.6))
        if solo_bordes:
            continue
        if clave == "instructor" and con_imagen_firma:
            pagina.insert_image(fitz.Rect(x - 2, y_ancla - 66, x + 150, y_ancla - 12),
                                stream=_imagen_garabato_png())
        elif firmas.get(clave, False):
            dibujar_garabato(pagina, fitz.Rect(x - 2, y_ancla - 66, x + 150, y_ancla - 12))

    doc.save(str(ruta))
    doc.close()
    return ruta


def crear_f147(ruta: str | Path, numero: int, *, firmas: dict[str, bool] | None = None,
               incluir_decreto: bool = True) -> Path:
    """Crea una bitacora GFPI-F-147 con numero de bitacora y anclas de firma."""
    ruta = Path(ruta)
    doc, pagina = _nuevo_documento()
    lineas = [
        "GFPI-F-147 Versión: 05",
        "FORMATO BITÁCORA DE SEGUIMIENTO ETAPA PRODUCTIVA",
        f"Bitácora N° {numero}",
        "Nombre completo del aprendiz: Vanesa Galindo Gonzalez",
        "Número de identificación: 1012916660",
        f"Período a reportar: Desde 08/05/2026 hasta 08/06/2026",
    ]
    if incluir_decreto:
        lineas.append("Decreto 055 de 2015, por el cual se reglamenta la afiliación de estudiantes "
                      "al Sistema General de Riesgos Laborales")
    _insertar_lineas(pagina, lineas)

    y_ancla = 700.0
    anclas = {
        "aprendiz": ("Firma del aprendiz", 430.0),
        "coformador": ("Firma del ente co-formador", 230.0),
        "instructor": ("Firma del instructor de seguimiento", 60.0),
    }
    firmas = firmas or {}
    for clave, (texto, x) in anclas.items():
        pagina.insert_text((x, y_ancla), texto, fontsize=10)
        caja = fitz.Rect(x - 6, y_ancla - 72, x + 160, y_ancla - 8)
        pagina.draw_rect(caja, width=1, color=(0.6, 0.6, 0.6))
        if firmas.get(clave, False):
            dibujar_garabato(pagina, fitz.Rect(x - 2, y_ancla - 66, x + 140, y_ancla - 12))

    doc.save(str(ruta))
    doc.close()
    return ruta


def crear_f165(ruta: str | Path, *, firma_aval: bool = False, firma_aprendiz: bool = False,
               visto_bueno: bool = False) -> Path:
    """Crea un GFPI-F-165 de seleccion de alternativa."""
    ruta = Path(ruta)
    doc, pagina = _nuevo_documento()
    lineas = [
        "GFPI-F-165 Versión: 04",
        "Selección de alternativa: ( x )    Modificación de alternativa: (   )",
        "Contrato de aprendizaje (Regular)   Proyecto productivo bajo enfoque empresarial",
        "Número de documento: 1012916660",
        "Nombres y apellidos: Vanesa Galindo Gonzalez",
    ]
    if visto_bueno:
        lineas.append("Se requiere Vo.Bo. de la coordinación académica del centro de formación.")
    _insertar_lineas(pagina, lineas)

    y_ancla = 700.0
    pagina.insert_text((60.0, y_ancla), "Nombre y firma del aprendiz", fontsize=10)
    pagina.insert_text((330.0, y_ancla), "Nombre y firma de quien avala (Coordinador Académico)", fontsize=10)
    caja_aprendiz = fitz.Rect(54, y_ancla - 72, 224, y_ancla - 8)
    caja_aval = fitz.Rect(324, y_ancla - 72, 540, y_ancla - 8)
    pagina.draw_rect(caja_aprendiz, width=1, color=(0.6, 0.6, 0.6))
    pagina.draw_rect(caja_aval, width=1, color=(0.6, 0.6, 0.6))
    if firma_aprendiz:
        dibujar_garabato(pagina, fitz.Rect(56, y_ancla - 66, 208, y_ancla - 12))
    if firma_aval:
        dibujar_garabato(pagina, fitz.Rect(326, y_ancla - 66, 530, y_ancla - 12))

    doc.save(str(ruta))
    doc.close()
    return ruta


def crear_f165_xlsx(ruta: str | Path,
                    selecciones: list[tuple[str, int, str]] | None = None) -> Path:
    """Crea un GFPI-F-165 en Excel con la seccion 3 en las celdas oficiales.

    `selecciones` es una lista de tuplas (columna_marca, fila, etiqueta), p. ej.
    ("E", 26, "Asesoría a Pymes") o ("I", 24, "SENA Proveedor SENA").
    La marca se escribe con "X" en la celda indicada y la etiqueta en D (bloque
    E21:E31) o G (bloque H23:I31).
    """
    import openpyxl

    ruta = Path(ruta)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Selección Modificación F2 Indiv"
    ws["B1"] = "GFPI-F-165 Versión: 04"
    ws["B6"] = "FORMATO SELECCIÓN MODIFICACIÓN ALTERNATIVA ETAPA PRODUCTIVA (INDIVIDUAL)"
    ws["B13"] = "Número de documento: 1012345678"
    ws["F13"] = "Nombres y apellidos: Aprendiz de Prueba"
    ws["B21"] = "3. Selección o modificación de la alternativa de etapa productiva"
    ws["F22"] = "Marque con una X la alternativa que desea ejecutar"
    ws["D23"] = "Contrato de aprendizaje (Regular)"
    ws["G23"] = "SENA Empresa**"
    for columna, fila, etiqueta in (selecciones or []):
        columna = columna.upper()
        if columna in {"H", "I"}:
            ws.cell(row=fila, column=7, value=etiqueta)  # G: texto a la izquierda
        else:
            ws.cell(row=fila, column=4, value=etiqueta)  # D: texto a la izquierda
        ws[f"{columna}{fila}"] = "X"
    wb.save(ruta)
    return ruta


def crear_arl(ruta: str | Path, fecha_afiliacion: str = "05/05/2026",
              aseguradora: str = "POSITIVA") -> Path:
    """Crea un certificado de afiliacion a ARL."""
    ruta = Path(ruta)
    doc, pagina = _nuevo_documento()
    lineas = [
        f"{aseguradora} COMPAÑÍA DE SEGUROS S.A.",
        "CERTIFICADO DE AFILIACIÓN AL SISTEMA GENERAL DE RIESGOS LABORALES",
        f"Fecha de afiliación: {fecha_afiliacion}",
        "Número de documento: 1012916660",
        "Nombres: Vanesa Galindo Gonzalez",
        "Administradora de Riesgos Laborales autorizada",
    ]
    _insertar_lineas(pagina, lineas)
    doc.save(str(ruta))
    doc.close()
    return ruta


def crear_carta_empresa(ruta: str | Path) -> Path:
    """Crea una carta de certificacion emitida por la empresa."""
    ruta = Path(ruta)
    doc, pagina = _nuevo_documento()
    lineas = [
        "CERTIFICA QUE",
        "El aprendiz Vanesa Galindo Gonzalez identificado con cédula 1012916660",
        "cumplió satisfactoriamente su pasantía con un vínculo laboral vigente,",
        "completando 864 horas prácticas durante su etapa formativa.",
    ]
    _insertar_lineas(pagina, lineas)
    doc.save(str(ruta))
    doc.close()
    return ruta


def crear_pdf_generico(ruta: str | Path, lineas: list[str]) -> Path:
    """Crea un PDF con texto arbitrario (para casos DESCONOCIDO)."""
    ruta = Path(ruta)
    doc, pagina = _nuevo_documento()
    _insertar_lineas(pagina, lineas)
    doc.save(str(ruta))
    doc.close()
    return ruta


@pytest.fixture
def fabrica_documentos(tmp_path):
    """Fixture con los generadores de documentos sinteticos apuntando a tmp_path."""

    class Fabrica:
        def f023(self, nombre: str = "scan_023.pdf", **kwargs) -> Path:
            return crear_f023(tmp_path / nombre, **kwargs)

        def f147(self, numero: int, nombre: str | None = None, **kwargs) -> Path:
            return crear_f147(tmp_path / (nombre or f"foto_{numero}.pdf"), numero, **kwargs)

        def f165(self, nombre: str = "scan_001.pdf", **kwargs) -> Path:
            return crear_f165(tmp_path / nombre, **kwargs)

        def f165_xlsx(self, nombre: str = "f165.xlsx", selecciones=None) -> Path:
            return crear_f165_xlsx(tmp_path / nombre, selecciones)

        def arl(self, nombre: str = "doc_arl.pdf", **kwargs) -> Path:
            return crear_arl(tmp_path / nombre, **kwargs)

        def carta(self, nombre: str = "carta_final.pdf", **kwargs) -> Path:
            return crear_carta_empresa(tmp_path / nombre, **kwargs)

        def generico(self, nombre: str, lineas: list[str]) -> Path:
            return crear_pdf_generico(tmp_path / nombre, lineas)

    return Fabrica()
