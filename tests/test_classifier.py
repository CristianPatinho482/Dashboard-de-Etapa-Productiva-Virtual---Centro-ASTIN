"""Pruebas unitarias del modulo de clasificacion (Agent-ETL-Parser).

Validan que la clasificacion dependa EXCLUSIVAMENTE del contenido interno del
documento y no del nombre del archivo (nombres aleatorios tipo scan_001.pdf).
"""

from __future__ import annotations

from src.classifier import clasificar_archivo, extraer_texto_archivo, parsear_fecha


def test_clasifica_f165_por_contenido_sin_importar_nombre(fabrica_documentos):
    ruta = fabrica_documentos.f165(nombre="scan_001.pdf")
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "F165"
    assert resultado.confianza > 0
    assert resultado.seleccion_marcada is True
    assert resultado.numero_documento == "1012916660"


def test_clasifica_f023(fabrica_documentos):
    ruta = fabrica_documentos.f023(nombre="doc_juan.pdf")
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "F023"
    assert resultado.fecha_inicio_ep == "08/05/2026"
    assert resultado.fecha_afiliacion_arl == "05/05/2026"


def test_clasifica_f147_y_extrae_numero_bitacora(fabrica_documentos):
    ruta = fabrica_documentos.f147(numero=3, nombre="foto.jpg.pdf")
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "F147"
    assert resultado.bitacora_numero == 3
    assert resultado.numero_documento == "1012916660"


def test_bitacora_con_decreto_055_no_se_clasifica_como_arl(fabrica_documentos):
    """La bitacora real contiene 'Decreto 055'; la prioridad F147 debe ganar."""
    ruta = fabrica_documentos.f147(numero=1, incluir_decreto=True)
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "F147"


def test_clasifica_arl_y_extrae_fecha(fabrica_documentos):
    ruta = fabrica_documentos.arl(nombre="img_2026.pdf", fecha_afiliacion="02/05/2026")
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "ARL"
    assert resultado.fecha_afiliacion_arl == "02/05/2026"


def test_clasifica_carta_empresa(fabrica_documentos):
    ruta = fabrica_documentos.carta(nombre="documento_final.pdf")
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "CARTA_EMPRESA"


def test_documento_sin_patrones_es_desconocido(fabrica_documentos):
    ruta = fabrica_documentos.generico(
        "apunte.pdf", ["Notas personales del aprendiz", "Recordar entregar evidencias"]
    )
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "DESCONOCIDO"
    assert resultado.confianza == 0.0


def test_clave_debil_aislada_no_clasifica(fabrica_documentos):
    """'Decreto 055' o 'etapa productiva' solos no definen tipo documental."""
    ruta = fabrica_documentos.generico(
        "hoja_suelta.pdf",
        ["Decreto 055 de 2015", "Referencia normativa de la etapa productiva"],
    )
    resultado = clasificar_archivo(ruta)
    assert resultado.tipo == "DESCONOCIDO"


def test_extraccion_texto_pdf_con_contenido(fabrica_documentos):
    ruta = fabrica_documentos.f165(nombre="scan_001.pdf")
    texto = extraer_texto_archivo(ruta)
    assert "GFPI-F-165" in texto


def test_extrae_nombre_del_aprendiz_desde_pdf(fabrica_documentos):
    """El nombre se toma del contenido del PDF (sin base de datos externa)."""
    assert clasificar_archivo(fabrica_documentos.f023()).nombre_aprendiz == "VANESA GALINDO GONZÁLEZ"
    assert clasificar_archivo(fabrica_documentos.f147(1)).nombre_aprendiz == "VANESA GALINDO GONZALEZ"
    assert clasificar_archivo(fabrica_documentos.f165()).nombre_aprendiz == "VANESA GALINDO GONZALEZ"
    assert clasificar_archivo(fabrica_documentos.arl()).nombre_aprendiz == "VANESA GALINDO GONZALEZ"
    assert clasificar_archivo(fabrica_documentos.carta()).nombre_aprendiz == "VANESA GALINDO GONZALEZ"

    generico = fabrica_documentos.generico(
        "hoja.pdf",
        ["Número de documento: 777777777777", "Nombre completo: Juan Perez"],
    )
    resultado = clasificar_archivo(generico)
    assert resultado.numero_documento == "777777777777"
    assert resultado.nombre_aprendiz == "JUAN PEREZ"


def test_alternativa_f165_xlsx_bloque_e_y_bloque_hi(fabrica_documentos):
    """La alternativa se lee de E21:E31 -> D23:D31 o H23:I31 -> G23:G31."""
    ruta_e = fabrica_documentos.f165_xlsx(
        "alt_bloque_e.xlsx", [("E", 26, "Asesoría a Pymes")]
    )
    doc_e = clasificar_archivo(ruta_e)
    assert doc_e.tipo == "F165"
    assert doc_e.alternativa == "Asesoría a Pymes"
    assert doc_e.seleccion_marcada is True

    ruta_hi = fabrica_documentos.f165_xlsx(
        "alt_bloque_hi.xlsx", [("I", 24, "SENA Proveedor SENA       ")]
    )
    doc_hi = clasificar_archivo(ruta_hi)
    assert doc_hi.alternativa == "SENA Proveedor SENA"


def test_alternativa_f165_xlsx_varias_marcas_no_asume_ninguna(fabrica_documentos):
    ruta = fabrica_documentos.f165_xlsx(
        "alt_multiple.xlsx",
        [("E", 26, "Asesoría a Pymes"), ("H", 23, "SENA Empresa**")],
    )
    doc = clasificar_archivo(ruta)
    assert doc.alternativa is None


def test_parsear_fecha_valida_e_invalida():
    assert parsear_fecha("08/05/2026") is not None
    assert parsear_fecha("2026-05-08") is None
    assert parsear_fecha(None) is None
    assert parsear_fecha("32/13/2026") is None
