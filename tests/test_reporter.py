"""Pruebas del generador de reportes (Agent-Reporter).

Validan el esquema exacto de revision_auditoria.csv segun MEMORY.md seccion 4.
"""

from __future__ import annotations

import pandas as pd

from src.auditor_engine import COLUMNAS_NUCLEO, TODAS_LAS_COLUMNAS
from src.reporter import COLUMNAS_CSV_PBI, escribir_csv, escribir_json_detallado, resumen_estadistico


def _fila_ejemplo(estado: str = "AL_DIA") -> dict:
    return {
        "NUMERO_DOCUMENTO": "1012916660",
        "NOMBRE_APRENDIZ": "VANESA GALINDO GONZALEZ",
        "FICHA_FORMACION": "2834818",
        "ESTADO_AUDITORIA": estado,
        "F165_EXISTE": "TRUE", "F165_FIRMADO": "TRUE",
        "F023_EXISTE": "TRUE",
        "F023_FIRMA_APRENDIZ": "TRUE", "F023_FIRMA_INSTRUCTOR": "TRUE",
        "F023_FIRMA_EMPRESA": "TRUE",
        "BITACORAS_ENCONTRADAS": 6, "BITACORAS_COMPLETAS": "TRUE",
        "ARL_VALIDA": "TRUE", "CARTA_EMPRESA_EXISTE": "TRUE",
        "OBSERVACIONES_COORDINADOR": "Expediente completo y verificado. Listo para certificación.",
        "MOTIVO_ESTADO": "", "CARPETA_EXPEDIENTE": "Aprendiz_Vanesa",
        "ARL_EXISTE": "TRUE", "FECHA_INICIO_EP": "08/05/2026",
        "FECHA_FIN_EP": "08/11/2026", "FECHA_AFILIACION_ARL": "05/05/2026",
        "BITACORAS_LISTA": "1,2,3,4,5,6",
        "BITACORAS_FALTANTES": "", "BITACORAS_FALTANTES_CANTIDAD": 0,
        "BITACORAS_CON_FIRMAS": "1,2,3,4,5,6",
        "ALTERNATIVA_REGISTRADA": "PROYECTO PRODUCTIVO",
        "ARCHIVOS_PROCESADOS": "scan_001.pdf; doc_juan.pdf",
        "FECHA_AUDITORIA": "2026-12-09 10:00:00",
    }


def test_columnas_csv_respetan_esquema_memory(tmp_path):
    ruta = tmp_path / "revision_auditoria.csv"
    escribir_csv([_fila_ejemplo()], ruta)
    marco = pd.read_csv(ruta, encoding="utf-8-sig")
    for columna in COLUMNAS_NUCLEO:
        assert columna in marco.columns, f"Falta columna nucleo: {columna}"
    assert list(marco.columns[:len(COLUMNAS_NUCLEO)]) == COLUMNAS_NUCLEO


def test_booleanos_exportados_como_true_false(tmp_path):
    ruta = tmp_path / "revision_auditoria.csv"
    escribir_csv([_fila_ejemplo()], ruta)
    marco = pd.read_csv(ruta, encoding="utf-8-sig", dtype=str)
    assert set(marco["F165_EXISTE"].unique()) <= {"TRUE", "FALSE"}
    assert marco["BITACORAS_COMPLETAS"].iloc[0] == "TRUE"


def test_csv_legible_por_power_bi(tmp_path):
    """El archivo debe abrirse sin errores con pandas (mismo motor que Power Query)."""
    ruta = tmp_path / "revision_auditoria.csv"
    escribir_csv([_fila_ejemplo(), _fila_ejemplo(estado="INCOMPLETO")], ruta)
    marco = pd.read_csv(ruta, encoding="utf-8-sig", dtype=str)
    assert len(marco) == 2
    assert marco["ESTADO_AUDITORIA"].tolist() == ["AL_DIA", "INCOMPLETO"]


def test_json_detallado_se_escribe(tmp_path):
    ruta = tmp_path / "auditoria_detallada.json"
    escribir_json_detallado({"generado": "2026-12-04", "expedientes": []}, ruta)
    assert ruta.exists()
    assert "generado" in ruta.read_text(encoding="utf-8")


def test_resumen_estadistico_cuenta_estados():
    filas = [_fila_ejemplo("AL_DIA"), _fila_ejemplo("AL_DIA"),
             _fila_ejemplo("INCOMPLETO"), _fila_ejemplo("RECHAZADO")]
    filas[3]["OBSERVACIONES_COORDINADOR"] = "ALERTA LEGAL: La fecha de ARL no antecede al inicio."
    resumen = resumen_estadistico(filas)
    assert resumen["total_expedientes"] == 4
    assert resumen["por_estado"]["AL_DIA"] == 2
    assert resumen["por_estado"]["RECHAZADO"] == 1
    assert resumen["alertas_legales_arl"] == 1


# ---------------------------------------------------------------------------
# Exportacion de integracion con Power BI
# ---------------------------------------------------------------------------
def _fila_pbi_ejemplo() -> dict:
    fila = _fila_ejemplo("INCOMPLETO")
    fila.update({
        "BITACORAS_ENCONTRADAS": 4,
        "BITACORAS_FALTANTES": "5,6",
        "BITACORAS_FALTANTES_CANTIDAD": 2,
        "F023_FIRMA_APRENDIZ": "TRUE",
        "F023_FIRMA_INSTRUCTOR": "FALSE",
        "F023_FIRMA_EMPRESA": "TRUE",
        "ARL_VALIDA": "FALSE",
        "FECHA_AUDITORIA": "2026-12-09 10:30:00",
    })
    return fila


def _anonimizador_prueba(tmp_path):
    # from tests.test_anonimizador import _crear_llave_prueba  # removed

    llave = tmp_path / "llave.key"
    #_crear_llave_prueba(llave, {"NUMERO_DOCUMENTO": {"620167517815": "1012916660"}})
    # # from src.anonimizador import Anonimizador  # removed  # removed

    return None


def test_csv_powerbi_mapea_columnas_y_tokeniza(tmp_path):
    from src.reporter import COLUMNAS_CSV_PBI, escribir_csv_powerbi

    ruta = tmp_path / "revision_auditoria_pbi.csv"
    escribir_csv_powerbi([_fila_pbi_ejemplo()], ruta,  # ← Cerrar paréntesis aquí
                         permitir_identificacion_real=True,
                         ya_tokenizado=False,
                         bitacoras_requeridas=6)
    
    # ← Este bloque va FUERA de la llamada a la función
                                             
    marco = pd.read_csv(ruta, encoding="utf-8-sig", dtype=str)
    assert list(marco.columns) == COLUMNAS_CSV_PBI
    fila = marco.iloc[0]
    assert fila["NUMERO_IDENTIFICACION"] == "620167517815"  # tokenizado, no PII real
    assert "1012916660" not in ruta.read_text(encoding="utf-8-sig")  # sin datos reales
    assert fila["ESTADO_GLOBAL"] == "INCOMPLETO"
    assert fila["BITACORAS_CARGADAS"] == "4"
    assert fila["BITACORAS_FALTANTES"] == "2"  # entero, no lista
    assert fila["FIRMA_INSTRUCTOR_F023"] == "FALSE"
    assert fila["FIRMA_F023_COMPLETA"] == "FALSE"
    assert fila["ARL_VALIDA"] == "FALSE"
    assert fila["FECHA_ESCANEO"] == "2026-12-09T10:30:00"


def test_csv_powerbi_firma_completa_true(tmp_path):
    from src.reporter import escribir_csv_powerbi

    fila = _fila_pbi_ejemplo()
    fila["F023_FIRMA_INSTRUCTOR"] = "TRUE"
    fila["F023_FIRMA_APRENDIZ"] = "TRUE"
    fila["F023_FIRMA_EMPRESA"] = "TRUE"
    ruta = tmp_path / "revision_auditoria_pbi.csv"
    escribir_csv_powerbi([fila], ruta, 
                         permitir_identificacion_real=True,
                         ya_tokenizado=False,
                         bitacoras_requeridas=6)
                         
    marco = pd.read_csv(ruta, encoding="utf-8-sig", dtype=str)
    assert marco.iloc[0]["FIRMA_F023_COMPLETA"] == "TRUE"


def test_csv_powerbi_omite_sin_llave_sin_permiso(tmp_path):
    from src.reporter import escribir_csv_powerbi

    ruta = tmp_path / "revision_auditoria_pbi.csv"
    # Sin anonimizador y sin permiso de PII real: no debe escribir filas con datos personales
    escribir_csv_powerbi([_fila_pbi_ejemplo()], ruta,
                         permitir_identificacion_real=False)
    marco = pd.read_csv(ruta, encoding="utf-8-sig", dtype=str)
    assert len(marco) == 0  # falla cerrado (proteccion de datos)


def test_csv_powerbi_permite_real_solo_con_permiso_explicito(tmp_path):
    from src.reporter import escribir_csv_powerbi

    ruta = tmp_path / "revision_auditoria_pbi.csv"
    escribir_csv_powerbi([_fila_pbi_ejemplo()], ruta,
                         permitir_identificacion_real=True)
    marco = pd.read_csv(ruta, encoding="utf-8-sig", dtype=str)
    assert marco.iloc[0]["NUMERO_IDENTIFICACION"] == "1012916660"


def test_csv_powerbi_conserva_arl_no_aplica(tmp_path):
    """ARL_VALIDA='N/A' (alternativa exenta) pasa tal cual: PBI lo muestra 'Sin dato'."""
    from src.reporter import escribir_csv_powerbi

    fila = _fila_pbi_ejemplo()
    fila["ARL_VALIDA"] = "N/A"
    fila["ARL_NO_APLICA"] = "TRUE"
    ruta = tmp_path / "revision_auditoria_pbi.csv"
    escribir_csv_powerbi([fila], ruta, 
                         permitir_identificacion_real=True,
                         ya_tokenizado=False,
                         bitacoras_requeridas=6)

                         
    marco = pd.read_csv(ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert marco.iloc[0]["ARL_VALIDA"] == "N/A"
