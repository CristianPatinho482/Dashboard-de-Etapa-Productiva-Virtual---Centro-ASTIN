"""Pruebas unitarias del detector de firmas (Agent-OCR-Signature).

Validan:
- Localizacion de cajas ROI por anclas textuales.
- Densidad de trazado (umbral > 3.5% de pixeles no blancos).
- Que los bordes de la caja NO cuenten como firma.
- Evidencia por objeto /Image incrustado.
- Degradacion controlada cuando el ancla no existe.
"""

from __future__ import annotations

from src.signature_detector import detectar_firmas_formato

CONFIG_FIRMAS = {
    "dpi_render": 150,
    "umbral_densidad": 0.035,
    "umbral_intensidad_pixel": 230,
    "ignorar_lineas_rectas": True,
    "buscar_arriba_del_ancla": True,
    "buscar_abajo_del_ancla": False,
    "zonas": {
        "F023": {
            "pagina": "ultima",
            "alto_roi_pt": 64,
            "separacion_ancla_pt": 6,
            "expansion_horizontal_factor": 0.35,
            "cajas": {
                "FIRMA_APRENDIZ": {"anclas": ["Firma del aprendiz"]},
                "FIRMA_INSTRUCTOR": {"anclas": ["Firma del instructor de seguimiento"]},
                "FIRMA_COFORMADOR": {"anclas": ["Firma del ente co-formador"]},
            },
        },
    },
}


def test_caja_vacia_sin_firma(fabrica_documentos):
    ruta = fabrica_documentos.f023(nombre="f023_vacio.pdf")
    resultados = detectar_firmas_formato(ruta, "F023", CONFIG_FIRMAS)
    assert resultados["FIRMA_APRENDIZ"].ancla_localizada is True
    assert resultados["FIRMA_APRENDIZ"].tiene_firma is False
    assert resultados["FIRMA_INSTRUCTOR"].tiene_firma is False


def test_firma_detectada_por_densidad(fabrica_documentos):
    ruta = fabrica_documentos.f023(
        nombre="f023_firmas.pdf",
        firmas={"aprendiz": True, "instructor": True, "coformador": True},
    )
    resultados = detectar_firmas_formato(ruta, "F023", CONFIG_FIRMAS)
    for zona in ("FIRMA_APRENDIZ", "FIRMA_INSTRUCTOR", "FIRMA_COFORMADOR"):
        res = resultados[zona]
        assert res.tiene_firma is True, f"{zona} deberia tener firma: {res.detalle}"
        assert "densidad_pixeles" in res.evidencias
        assert res.densidad > 0.035


def test_bordes_de_caja_no_cuentan_como_firma(fabrica_documentos):
    """Solo los bordes de la caja ROI: la densidad neta debe ser < umbral."""
    ruta = fabrica_documentos.f023(nombre="f023_bordes.pdf", solo_bordes=True)
    resultados = detectar_firmas_formato(ruta, "F023", CONFIG_FIRMAS)
    res = resultados["FIRMA_INSTRUCTOR"]
    assert res.tiene_firma is False
    assert res.densidad < 0.035


def test_imagen_incrustada_es_evidencia_de_firma(fabrica_documentos):
    ruta = fabrica_documentos.f023(nombre="f023_imagen.pdf", con_imagen_firma=True)
    resultados = detectar_firmas_formato(ruta, "F023", CONFIG_FIRMAS)
    res = resultados["FIRMA_INSTRUCTOR"]
    assert res.tiene_firma is True
    assert "objeto_imagen" in res.evidencias


def test_ancla_no_localizada_degrada_controladamente(fabrica_documentos):
    """Documento sin anclas de firma: resultado zona_no_localizada, sin excepciones."""
    ruta = fabrica_documentos.generico("sin_anclas.pdf", ["Documento sin zonas de firma"])
    resultados = detectar_firmas_formato(ruta, "F023", CONFIG_FIRMAS)
    res = resultados["FIRMA_APRENDIZ"]
    assert res.ancla_localizada is False
    assert res.tiene_firma is False
    assert res.metodo == "zona_no_localizada"


def test_firmas_parciales_solo_detectan_las_presentes(fabrica_documentos):
    ruta = fabrica_documentos.f023(
        nombre="f023_parcial.pdf",
        firmas={"aprendiz": True, "instructor": False, "coformador": True},
    )
    resultados = detectar_firmas_formato(ruta, "F023", CONFIG_FIRMAS)
    assert resultados["FIRMA_APRENDIZ"].tiene_firma is True
    assert resultados["FIRMA_INSTRUCTOR"].tiene_firma is False
    assert resultados["FIRMA_COFORMADOR"].tiene_firma is True
