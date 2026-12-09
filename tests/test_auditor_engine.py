"""Pruebas unitarias del motor de reglas de negocio (Agent-Rules-Engine).

Validan las 5 compuertas de calidad de MEMORY.md seccion 3:
bitacoras, ARL, firmas F-023, visto bueno F-165 y carta empresa.
"""

from __future__ import annotations

from datetime import datetime

from src.auditor_engine import (
    ESTADO_AL_DIA,
    ESTADO_INCOMPLETO,
    ESTADO_RECHAZADO,
    MOTIVO_RECHAZO_ARL,
    Expediente,
    evaluar_expediente,
    generar_observacion,
)
from src.classifier import DocumentoClasificado, parsear_fecha
from src.signature_detector import ResultadoFirma


def _firma(con_firma: bool) -> ResultadoFirma:
    return ResultadoFirma(zona="x", tiene_firma=con_firma, ancla_localizada=True,
                          densidad=0.2 if con_firma else 0.0,
                          evidencias=["densidad_pixeles"] if con_firma else [])


def _doc(tipo: str, **kwargs) -> DocumentoClasificado:
    return DocumentoClasificado(ruta=f"{tipo}.pdf", tipo=tipo, **kwargs)


def _expediente_completo() -> Expediente:
    expediente = Expediente(
        carpeta="Aprendiz_Vanesa_Galindo_1012916660",
        numero_documento="1012916660",
        nombre_aprendiz="VANESA GALINDO GONZALEZ",
        ficha_formacion="2834818",
        alternativa="PROYECTO PRODUCTIVO",
    )
    expediente.f165 = [_doc("F165", visto_bueno=True)]
    expediente.f023 = [_doc("F023", fecha_inicio_ep="08/05/2026",
                            fecha_afiliacion_arl="05/05/2026")]
    expediente.arl = [_doc("ARL", fecha_afiliacion_arl="05/05/2026")]
    expediente.carta_empresa = [_doc("CARTA_EMPRESA")]
    expediente.f147 = [_doc("F147", bitacora_numero=n) for n in range(1, 7)]  # 6 mensuales
    expediente.firmas_f023 = {
        "FIRMA_APRENDIZ": _firma(True),
        "FIRMA_INSTRUCTOR": _firma(True),
        "FIRMA_COFORMADOR": _firma(True),
    }
    expediente.firmas_f165 = {"FIRMA_AVAL": _firma(True), "FIRMA_APRENDIZ": _firma(True)}
    expediente.firmas_f147 = {
        str(n): {"FIRMA_APRENDIZ": _firma(True), "FIRMA_COFORMADOR": _firma(True)}
        for n in range(1, 7)
    }
    return expediente


def test_expediente_completo_al_dia():
    fila = evaluar_expediente(_expediente_completo())
    assert fila["ESTADO_AUDITORIA"] == ESTADO_AL_DIA
    assert fila["BITACORAS_ENCONTRADAS"] == 6
    assert fila["BITACORAS_COMPLETAS"] == "TRUE"
    # Alternativa PROYECTO PRODUCTIVO: ARL exenta (directiva del centro)
    assert fila["ARL_VALIDA"] == "N/A"
    assert fila["ARL_NO_APLICA"] == "TRUE"
    assert fila["F023_FIRMA_INSTRUCTOR"] == "TRUE"
    assert "Listo para certificación" in fila["OBSERVACIONES_COORDINADOR"]


def test_proyecto_productivo_no_exige_documento_arl():
    """Directiva: con alternativa Proyecto Productivo no se exige certificado ARL."""
    expediente = _expediente_completo()
    expediente.arl = []  # sin documento ARL
    fila = evaluar_expediente(expediente)
    assert fila["ESTADO_AUDITORIA"] == ESTADO_AL_DIA  # no penaliza
    assert fila["ARL_VALIDA"] == "N/A"
    assert fila["ARL_NO_APLICA"] == "TRUE"
    assert fila["ARL_EXISTE"] == "FALSE"
    assert "ALERTA LEGAL" not in fila["OBSERVACIONES_COORDINADOR"]
    assert fila["MOTIVO_ESTADO"] != "ARL_NO_ENCONTRADA"


def test_proyecto_productivo_ignora_fecha_arl_posterior():
    """Aun con un ARL de fecha posterior, la alternativa exenta no se rechaza."""
    expediente = _expediente_completo()
    expediente.arl = [_doc("ARL", fecha_afiliacion_arl="10/05/2026")]
    fila = evaluar_expediente(expediente)
    assert fila["ESTADO_AUDITORIA"] == ESTADO_AL_DIA
    assert fila["MOTIVO_ESTADO"] != MOTIVO_RECHAZO_ARL


def test_alternativa_contrato_si_exige_arl():
    expediente = _expediente_completo()
    expediente.alternativa = "CONTRATO DE APRENDIZAJE"
    expediente.arl = []
    fila = evaluar_expediente(expediente)
    assert fila["ESTADO_AUDITORIA"] == ESTADO_INCOMPLETO
    assert fila["ARL_VALIDA"] == "FALSE"
    assert fila["ARL_NO_APLICA"] == "FALSE"
    assert "No se encontró certificado de afiliación a la ARL" in fila["OBSERVACIONES_COORDINADOR"]


def test_arl_posterior_al_inicio_rechaza_expediente():
    expediente = _expediente_completo()
    expediente.alternativa = "CONTRATO DE APRENDIZAJE"  # alternativa que SI exige ARL
    expediente.arl = [_doc("ARL", fecha_afiliacion_arl="10/05/2026")]  # inicio 08/05/2026
    fila = evaluar_expediente(expediente)
    assert fila["ESTADO_AUDITORIA"] == ESTADO_RECHAZADO
    assert fila["MOTIVO_ESTADO"] == MOTIVO_RECHAZO_ARL
    assert fila["ARL_VALIDA"] == "FALSE"
    assert "ALERTA LEGAL" in fila["OBSERVACIONES_COORDINADOR"]


def test_arl_ausente_genera_alerta_legal():
    expediente = _expediente_completo()
    expediente.alternativa = "CONTRATO DE APRENDIZAJE"
    expediente.arl = []
    fila = evaluar_expediente(expediente)
    assert fila["ESTADO_AUDITORIA"] == ESTADO_INCOMPLETO
    assert "No se encontró certificado de afiliación a la ARL" in fila["OBSERVACIONES_COORDINADOR"]


def test_bitacoras_incompletas_y_mensaje_faltantes():
    expediente = _expediente_completo()
    expediente.f147 = [_doc("F147", bitacora_numero=n) for n in range(1, 5)]  # 4 de 6
    fila = evaluar_expediente(expediente)
    assert fila["ESTADO_AUDITORIA"] == ESTADO_INCOMPLETO
    assert fila["BITACORAS_ENCONTRADAS"] == 4
    assert fila["BITACORAS_COMPLETAS"] == "FALSE"
    assert "Faltan 2 bitácoras mensuales (GFPI-F-147). Registradas: 4/6." in \
        fila["OBSERVACIONES_COORDINADOR"]
    assert fila["BITACORAS_FALTANTES"] == "5,6"
    assert fila["BITACORAS_FALTANTES_CANTIDAD"] == 2  # columna numerica para Power BI


def test_vacios_en_secuencia_de_bitacoras():
    expediente = _expediente_completo()
    expediente.f147 = [_doc("F147", bitacora_numero=n) for n in (1, 2, 3, 5, 6)]
    fila = evaluar_expediente(expediente)
    assert fila["BITACORAS_ENCONTRADAS"] == 5
    assert fila["BITACORAS_FALTANTES"] == "4"
    assert "vacíos en la secuencia" in fila["OBSERVACIONES_COORDINADOR"]


def test_falta_firma_instructor_genera_observacion_exacta():
    expediente = _expediente_completo()
    expediente.firmas_f023["FIRMA_INSTRUCTOR"] = _firma(False)
    fila = evaluar_expediente(expediente)
    assert fila["F023_FIRMA_INSTRUCTOR"] == "FALSE"
    assert "Falta la firma del instructor de seguimiento en el Formato GFPI-F-023." in \
        fila["OBSERVACIONES_COORDINADOR"]
    assert fila["ESTADO_AUDITORIA"] == ESTADO_INCOMPLETO


def test_falta_firma_aprendiz_f023():
    expediente = _expediente_completo()
    expediente.firmas_f023["FIRMA_APRENDIZ"] = _firma(False)
    fila = evaluar_expediente(expediente)
    assert "Falta la firma del aprendiz en el Formato GFPI-F-023." in \
        fila["OBSERVACIONES_COORDINADOR"]


def test_f165_sin_visto_bueno():
    expediente = _expediente_completo()
    expediente.f165 = [_doc("F165", visto_bueno=False)]
    expediente.firmas_f165 = {"FIRMA_AVAL": _firma(False)}
    fila = evaluar_expediente(expediente)
    assert fila["F165_EXISTE"] == "TRUE"
    assert fila["F165_FIRMADO"] == "FALSE"
    assert "no registra visto bueno ni firma de la Coordinación Académica" in \
        fila["OBSERVACIONES_COORDINADOR"]


def test_sin_carta_empresa():
    expediente = _expediente_completo()
    expediente.carta_empresa = []
    fila = evaluar_expediente(expediente)
    assert fila["CARTA_EMPRESA_EXISTE"] == "FALSE"
    assert "Pendiente la certificación final emitida por la empresa." in \
        fila["OBSERVACIONES_COORDINADOR"]


def test_sin_f165():
    expediente = _expediente_completo()
    expediente.f165 = []
    fila = evaluar_expediente(expediente)
    assert "Falta Formato GFPI-F-165 de selección de alternativa." in \
        fila["OBSERVACIONES_COORDINADOR"]


def test_generar_observacion_acepta_valores_csv_string():
    """El motor acepta booleanos nativos o las cadenas 'TRUE'/'FALSE' del CSV."""
    fila_csv = {
        "F165_EXISTE": "TRUE", "F165_FIRMADO": "TRUE",
        "F023_EXISTE": "TRUE", "F023_FIRMA_APRENDIZ": "TRUE",
        "F023_FIRMA_INSTRUCTOR": "FALSE", "F023_FIRMA_EMPRESA": "TRUE",
        "BITACORAS_ENCONTRADAS": 6, "ARL_VALIDA": "TRUE",
        "CARTA_EMPRESA_EXISTE": "TRUE",
    }
    observacion = generar_observacion(fila_csv)
    assert "Falta la firma del instructor de seguimiento en el Formato GFPI-F-023." in observacion
    assert "Faltan" not in observacion


def test_fecha_arl_igual_al_inicio_es_valida():
    expediente = _expediente_completo()
    expediente.alternativa = "CONTRATO DE APRENDIZAJE"
    expediente.f023[0].fecha_inicio_ep = "05/05/2026"
    expediente.arl = [_doc("ARL", fecha_afiliacion_arl="05/05/2026")]
    fila = evaluar_expediente(expediente)
    assert fila["ARL_VALIDA"] == "TRUE"
    assert fila["ESTADO_AUDITORIA"] == ESTADO_AL_DIA


def test_arl_sin_fecha_extraible_no_es_rechazo_sino_estado_por_definir():
    """ARL sin fecha extraible en NINGUNA fuente => EN_REVISION (no inventar datos)."""
    expediente = _expediente_completo()
    expediente.alternativa = "CONTRATO DE APRENDIZAJE"
    expediente.arl = [_doc("ARL", fecha_afiliacion_arl=None)]
    expediente.f023[0].fecha_afiliacion_arl = None  # anular fallback F-023
    fila = evaluar_expediente(expediente)
    assert fila["ARL_VALIDA"] == "FALSE"
    assert fila["MOTIVO_ESTADO"] != MOTIVO_RECHAZO_ARL
    assert fila["ESTADO_AUDITORIA"] != "RECHAZADO"


def test_arl_sin_fecha_en_doc_pero_presente_en_f023_es_valida():
    """Fallback: si el certificado ARL no trae fecha, el campo del F-023 aplica."""
    expediente = _expediente_completo()
    expediente.alternativa = "CONTRATO DE APRENDIZAJE"
    expediente.arl = [_doc("ARL", fecha_afiliacion_arl=None)]
    fila = evaluar_expediente(expediente)
    assert fila["ARL_VALIDA"] == "TRUE"
    assert fila["ESTADO_AUDITORIA"] == ESTADO_AL_DIA


def test_bitacora_sin_firmas_se_reporta():
    expediente = _expediente_completo()
    expediente.firmas_f147 = {
        str(n): {"FIRMA_APRENDIZ": _firma(True), "FIRMA_COFORMADOR": _firma(True)}
        for n in range(1, 5)
    }
    expediente.firmas_f147["5"] = {"FIRMA_APRENDIZ": _firma(False), "FIRMA_COFORMADOR": _firma(True)}
    expediente.firmas_f147["6"] = {"FIRMA_APRENDIZ": _firma(True), "FIRMA_COFORMADOR": _firma(False)}
    fila = evaluar_expediente(expediente)
    assert fila["BITACORAS_CON_FIRMAS"] == "1,2,3,4"
    assert "Bitácora(s) N° 5, 6" in fila["OBSERVACIONES_COORDINADOR"]


def test_sin_carpeta_proyecto_productivo_sin_alerta_arl():
    from src.auditor_engine import construir_fila_sin_evidencias

    registro_pp = {"token": "T1", "nombre_tkn": "TKN_A",
                   "ficha": "2834818", "programa": "P",
                   "alternativa": "PROYECTO PRODUCTIVO", "instructores": ""}
    fila_pp = construir_fila_sin_evidencias(registro_pp)
    assert fila_pp["ARL_VALIDA"] == "N/A"
    assert fila_pp["ARL_NO_APLICA"] == "TRUE"
    assert "ALERTA LEGAL" not in fila_pp["OBSERVACIONES_COORDINADOR"]

    registro_contrato = dict(registro_pp, alternativa="CONTRATO DE APRENDIZAJE")
    fila_contrato = construir_fila_sin_evidencias(registro_contrato)
    assert fila_contrato["ARL_VALIDA"] == "FALSE"
    assert fila_contrato["ARL_NO_APLICA"] == "FALSE"
    assert "ALERTA LEGAL" in fila_contrato["OBSERVACIONES_COORDINADOR"]
