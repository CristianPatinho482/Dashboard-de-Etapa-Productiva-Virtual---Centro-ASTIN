"""Pruebas de la ingesta jerarquica de Titulada Virtual."""

from __future__ import annotations

from src.virtual_ingestor import (
    asignar_rol,
    descubrir_estructura,
    esta_excluida,
    extraer_documento,
    extraer_ficha,
    normalizar,
)


def test_normalizar_tolera_acentos_y_prefijos():
    assert normalizar("0. ALTERNATIVA") == "0 alternativa"
    assert normalizar("1. BITÁCORAS") == "1 bitacoras"
    assert normalizar("2. Seguimiento") == "2 seguimiento"


def test_asignar_rol_con_variaciones():
    assert asignar_rol("0. ALTERNATIVA") == "alternativa"
    assert asignar_rol("Selección") == "alternativa"
    assert asignar_rol("1. BITACORAS") == "bitacora"
    assert asignar_rol("Bitácoras quincenales") == "bitacora"
    assert asignar_rol("2. SEGUIMIENTO") == "seguimiento"
    assert asignar_rol("F-023 Planeación") == "seguimiento"
    assert asignar_rol("3. PROYECTO PRODUCTIVO") == "proyecto"
    assert asignar_rol("Documentos varios") is None


def test_extraer_ficha_con_formatos_distintos():
    assert extraer_ficha("2834818 - ADSO") == "2834818"
    assert extraer_ficha("Ficha 2977697") == "2977697"
    assert extraer_ficha("2977129") == "2977129"
    assert extraer_ficha("Sin numero") is None


def test_extraer_documento():
    assert extraer_documento("01. VANESA_GALINDO") is None
    assert extraer_documento("Aprendiz_1012916660") == "1012916660"


def test_exclusion_base_de_datos():
    assert esta_excluida("Base de datos") is True
    assert esta_excluida("Base de datos-Etapa productiva") is True
    assert esta_excluida("cierre etapa lectiva") is True
    assert esta_excluida("3186266-Reporte de Juicios Evaluativos") is True
    assert esta_excluida("documentos soporte e p") is True
    assert esta_excluida("SOPORTE EP") is True
    assert esta_excluida("01. VANESA_GALINDO") is False


def _crear_arbol_prueba(tmp_path):
    """Crea un arbol sintetico con variaciones de nombres."""
    arbol = tmp_path / "Coordinacion"
    (arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "01. VANESA_GALINDO"
     / "0. ALTERNATIVA").mkdir(parents=True)
    (arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "01. VANESA_GALINDO"
     / "1. BITACORAS").mkdir(parents=True)
    (arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "01. VANESA_GALINDO"
     / "2. SEGUIMIENTO").mkdir(parents=True)
    (arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "02. JAIRO_PARRA"
     / "Selección").mkdir(parents=True)
    (arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "Base de datos").mkdir(parents=True)
    (arbol / "COORDINACION DE PROCESOS LOGISTICOS" / "Ficha 2977697" / "Aprendiz_1004580275"
     / "bitácoras").mkdir(parents=True)

    def _pdf(ruta):
        from tests.conftest import crear_pdf_generico

        return crear_pdf_generico(ruta, ["Documento de prueba"])

    _pdf(arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "01. VANESA_GALINDO"
         / "0. ALTERNATIVA" / "f165.pdf")
    _pdf(arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "01. VANESA_GALINDO"
         / "1. BITACORAS" / "b1.pdf")
    _pdf(arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "01. VANESA_GALINDO"
         / "2. SEGUIMIENTO" / "f023.pdf")
    _pdf(arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "02. JAIRO_PARRA"
         / "Selección" / "scan.pdf")
    _pdf(arbol / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "Base de datos"
         / "bd.pdf")
    _pdf(arbol / "COORDINACION DE PROCESOS LOGISTICOS" / "Ficha 2977697" / "Aprendiz_1004580275"
         / "bitácoras" / "b1.pdf")
    return arbol


def test_descubrir_estructura_jerarquica(tmp_path):
    arbol = _crear_arbol_prueba(tmp_path)
    expedientes = descubrir_estructura(arbol)
    assert len(expedientes) == 3  # excluye 'Base de datos'

    por_carpeta = {e.carpeta: e for e in expedientes}
    vanesa = por_carpeta["01. VANESA_GALINDO"]
    assert vanesa.programa == "ANALISIS Y DESARROLLO DE SOFTWARE"
    assert vanesa.ficha == "2834818"
    assert set(vanesa.subcarpetas.keys()) == {"alternativa", "bitacora", "seguimiento"}
    assert vanesa.rol_por_archivo[str(vanesa.subcarpetas["alternativa"][0])] == "alternativa"

    jairo = por_carpeta["02. JAIRO_PARRA"]
    assert jairo.subcarpetas.get("alternativa") is not None  # 'Selección' mapea

    otra_ficha = por_carpeta["Aprendiz_1004580275"]
    assert otra_ficha.ficha == "2977697"
    assert otra_ficha.programa == "COORDINACION DE PROCESOS LOGISTICOS"
    assert otra_ficha.documento_carpeta == "1004580275"


def test_descubrir_estructura_raiz_inexistente(tmp_path):
    assert descubrir_estructura(tmp_path / "no_existe") == []
