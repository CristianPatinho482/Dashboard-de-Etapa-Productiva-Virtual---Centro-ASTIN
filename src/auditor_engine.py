"""Agent-Rules-Engine: motor de reglas de negocio SENA para la auditoria del expediente.

Compuertas de calidad (MEMORY.md seccion 3):
1. GFPI-F-023: 3 firmas tripartitas (aprendiz, instructor de seguimiento, ente co-formador).
2. GFPI-F-147: 12 bitacoras quincenales sin vacios temporales.
3. ARL (Decreto 055 de 2015): Fecha_Afiliacion_ARL <= Fecha_Inicio_Etapa_Productiva.
4. GFPI-F-165: firmado y aprobado por la Coordinacion Academica (visto bueno).
5. CARTA_EMPRESA: certificacion final de la empresa co-formadora.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .classifier import DocumentoClasificado, parsear_fecha
from .signature_detector import ResultadoFirma

log = logging.getLogger("astin.reglas")

# Estados permitidos del esquema (MEMORY.md seccion 4)
ESTADO_AL_DIA = "AL_DIA"
ESTADO_INCOMPLETO = "INCOMPLETO"
ESTADO_RECHAZADO = "RECHAZADO"
ESTADO_EN_REVISION = "EN_REVISION"

# Motivo de rechazo por incumplimiento legal de ARL (MEMORY.md seccion 3.C)
MOTIVO_RECHAZO_ARL = "RECHAZADO_RIESGO_ARL"

# Seguimientos requeridos en Etapa Productiva (directiva del centro):
# 6 bitacoras mensuales (1 por mes del periodo estandar de 6 meses).
BITACORAS_REQUERIDAS_DEFAULT = 6

# Columnas nucleo del dataset (MEMORY.md seccion 4)
COLUMNAS_NUCLEO = [
    "NUMERO_DOCUMENTO", "NOMBRE_APRENDIZ", "FICHA_FORMACION", "ESTADO_AUDITORIA",
    "F165_EXISTE", "F165_FIRMADO", "F023_EXISTE",
    "F023_FIRMA_APRENDIZ", "F023_FIRMA_INSTRUCTOR", "F023_FIRMA_EMPRESA",
    "BITACORAS_ENCONTRADAS", "BITACORAS_COMPLETAS", "ARL_VALIDA",
    "CARTA_EMPRESA_EXISTE", "OBSERVACIONES_COORDINADOR",
]

# Columnas complementarias de diagnostico (posteriores al nucleo)
COLUMNAS_EXTRA = [
    "MOTIVO_ESTADO", "CARPETA_EXPEDIENTE", "ARL_EXISTE", "ARL_NO_APLICA",
    "FECHA_INICIO_EP", "FECHA_FIN_EP", "FECHA_AFILIACION_ARL",
    "BITACORAS_LISTA", "BITACORAS_FALTANTES", "BITACORAS_FALTANTES_CANTIDAD",
    "BITACORAS_CON_FIRMAS",
    "ALTERNATIVA_REGISTRADA", "PROGRAMA_FORMACION", "INSTRUCTOR_SEGUIMIENTO",
    "ARCHIVOS_PROCESADOS", "FECHA_AUDITORIA",
]

# Valor de ARL_VALIDA cuando la alternativa esta exenta del certificado ARL
ARL_NO_APLICA_VALOR = "N/A"


def _normalizar_alternativa(valor: Optional[str]) -> str:
    """Normaliza el nombre de la alternativa (sin acentos, minusculas)."""
    import re
    import unicodedata

    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().lower()


def _alternativa_exenta_arl(alternativa: Optional[str]) -> bool:
    """Directiva del centro: la alternativa PROYECTO PRODUCTIVO no exige ARL."""
    alternativa_norm = _normalizar_alternativa(alternativa)
    return "proyecto productivo" in alternativa_norm

TODAS_LAS_COLUMNAS = COLUMNAS_NUCLEO + COLUMNAS_EXTRA


@dataclass
class Expediente:
    """Estado consolidado del expediente de un aprendiz tras el escaneo."""

    carpeta: str = ""
    numero_documento: Optional[str] = None
    nombre_aprendiz: Optional[str] = None
    ficha_formacion: Optional[str] = None
    alternativa: Optional[str] = None
    programa_formacion: Optional[str] = None
    instructor_seguimiento: Optional[str] = None

    # Datos del aprendiz provenientes de la BD Etapa Productiva
    bd_fecha_inicio_ep: Optional[datetime] = None
    bd_fecha_fin_ep: Optional[datetime] = None
    bd_fecha_afil_arl: Optional[datetime] = None

    # Documentos clasificados por tipo
    f165: list[DocumentoClasificado] = field(default_factory=list)
    f023: list[DocumentoClasificado] = field(default_factory=list)
    f147: list[DocumentoClasificado] = field(default_factory=list)
    arl: list[DocumentoClasificado] = field(default_factory=list)
    carta_empresa: list[DocumentoClasificado] = field(default_factory=list)
    desconocidos: list[DocumentoClasificado] = field(default_factory=list)

    # Firmas detectadas por formato
    firmas_f023: dict[str, ResultadoFirma] = field(default_factory=dict)
    firmas_f165: dict[str, ResultadoFirma] = field(default_factory=dict)
    firmas_f147: dict[str, dict[str, ResultadoFirma]] = field(default_factory=dict)

    archivos_procesados: list[str] = field(default_factory=list)

    @property
    def bitacoras_numeros(self) -> set[int]:
        numeros: set[int] = set()
        for bitacora in self.f147:
            if bitacora.bitacora_numero is not None:
                numeros.add(bitacora.bitacora_numero)
        return numeros


def _bool_csv(valor: bool) -> str:
    """Representacion booleana del CSV segun MEMORY.md: 'TRUE' / 'FALSE'."""
    return "TRUE" if valor else "FALSE"


def _fecha_inicio_etapa(expediente: Expediente) -> Optional[datetime]:
    """Fecha de inicio de etapa productiva: F-023 primero, luego BD."""
    for doc in expediente.f023:
        fecha = parsear_fecha(doc.fecha_inicio_ep)
        if fecha:
            return fecha
    return expediente.bd_fecha_inicio_ep


def _fecha_afiliacion_arl(expediente: Expediente) -> tuple[Optional[datetime], str]:
    """Fecha de afiliacion ARL con su fuente. Prioridad: documento ARL > F-023 > BD."""
    for doc in expediente.arl:
        fecha = parsear_fecha(doc.fecha_afiliacion_arl)
        if fecha:
            return fecha, "DOCUMENTO_ARL"
    for doc in expediente.f023:
        fecha = parsear_fecha(doc.fecha_afiliacion_arl)
        if fecha:
            return fecha, "FORMATO_F023"
    if expediente.bd_fecha_afil_arl:
        return expediente.bd_fecha_afil_arl, "BASE_DATOS"
    return None, ""


def _bitacoras_faltantes(numeros: set[int], requeridas: int) -> list[int]:
    """Bitacoras ausentes en la secuencia 1..requeridas (detecta vacios temporales)."""
    return [n for n in range(1, requeridas + 1) if n not in numeros]


def _bitacoras_con_firma(expediente: Expediente) -> list[int]:
    """Numeros de bitacora que registran al menos firma de aprendiz y co-formador."""
    con_firma: list[int] = []
    for numero in sorted(expediente.bitacoras_numeros):
        firmas = expediente.firmas_f147.get(str(numero), {})
        aprendiz = firmas.get("FIRMA_APRENDIZ")
        coformador = firmas.get("FIRMA_COFORMADOR")
        if aprendiz and coformador and aprendiz.tiene_firma and coformador.tiene_firma:
            con_firma.append(numero)
    return con_firma


def _verdadero(valor) -> bool:
    """Convierte valores booleanos del CSV ('TRUE'/'FALSE') o nativos a bool."""
    if isinstance(valor, str):
        return valor.strip().upper() == "TRUE"
    return bool(valor)


def generar_observacion(row: dict, bitacoras_requeridas: int = BITACORAS_REQUERIDAS_DEFAULT,
                        arl_no_aplica: bool = False) -> str:
    """Motor de observaciones automaticas para el Coordinador Academico.

    Implementa el mapeo de MEMORY.md seccion 5 y lo extiende con los
    hallazgos adicionales del motor de reglas (firma del aprendiz en F-023,
    visto bueno del F-165, vacios de secuencia y firmas de bitacoras).
    Acepta booleanos nativos o las cadenas 'TRUE'/'FALSE' del CSV.

    `arl_no_aplica=True` suprime las alertas de ARL (alternativa exenta:
    Proyecto Productivo, segun directiva del centro).
    """
    observaciones: list[str] = []

    f165_existe = _verdadero(row.get("F165_EXISTE", False))
    f165_firmado = _verdadero(row.get("F165_FIRMADO", False))
    f023_existe = _verdadero(row.get("F023_EXISTE", False))
    firma_aprendiz = _verdadero(row.get("F023_FIRMA_APRENDIZ", False))
    firma_instructor = _verdadero(row.get("F023_FIRMA_INSTRUCTOR", False))
    firma_empresa = _verdadero(row.get("F023_FIRMA_EMPRESA", False))
    arl_valida = _verdadero(row.get("ARL_VALIDA", False))
    arl_existe = _verdadero(row.get("ARL_EXISTE", True))
    carta_existe = _verdadero(row.get("CARTA_EMPRESA_EXISTE", False))
    bitacoras = int(row.get("BITACORAS_ENCONTRADAS", 0) or 0)

    # --- Reglas base de MEMORY.md seccion 5 ---
    if not f165_existe:
        observaciones.append("Falta Formato GFPI-F-165 de selección de alternativa.")
    if f023_existe and not firma_aprendiz:
        observaciones.append("Falta la firma del aprendiz en el Formato GFPI-F-023.")
    if f023_existe and not firma_instructor:
        observaciones.append("Falta la firma del instructor de seguimiento en el Formato GFPI-F-023.")
    if f023_existe and not firma_empresa:
        observaciones.append("Falta la firma del co-formador/empresa en el Formato GFPI-F-023.")
    if bitacoras < bitacoras_requeridas:
        faltantes = bitacoras_requeridas - bitacoras
        observaciones.append(
            f"Faltan {faltantes} bitácoras mensuales (GFPI-F-147). "
            f"Registradas: {bitacoras}/{bitacoras_requeridas}."
        )
    if not arl_no_aplica and not arl_valida:
        observaciones.append("ALERTA LEGAL: La fecha de ARL no antecede al inicio de la etapa productiva.")
    if not carta_existe:
        observaciones.append("Pendiente la certificación final emitida por la empresa.")

    # --- Reglas extendidas (mismos criterios, textos complementarios) ---
    if f165_existe and not f165_firmado:
        observaciones.append("El Formato GFPI-F-165 no registra visto bueno ni firma de la Coordinación Académica.")
    if not arl_no_aplica and not arl_existe:
        observaciones.append("ALERTA LEGAL: No se encontró certificado de afiliación a la ARL (Decreto 055 de 2015).")
    faltantes_seq = row.get("BITACORAS_FALTANTES") or []
    if faltantes_seq:
        lista = ", ".join(str(n) for n in faltantes_seq)
        observaciones.append(f"Se detectan vacíos en la secuencia de bitácoras; faltan: Bitácora(s) N° {lista}.")
    sin_firma = row.get("BITACORAS_SIN_FIRMA") or []
    if sin_firma:
        lista = ", ".join(str(n) for n in sin_firma)
        observaciones.append(f"La(s) Bitácora(s) N° {lista} no registran firmas requeridas (aprendiz y/o ente co-formador).")
    pendientes = row.get("DOCUMENTOS_SIN_CLASIFICAR") or []
    if pendientes:
        observaciones.append(
            f"Hay {len(pendientes)} archivo(s) sin clasificar en el expediente; se requiere revisión manual."
        )

    return " | ".join(observaciones) if observaciones else "Expediente completo y verificado. Listo para certificación."


def evaluar_expediente(expediente: Expediente, reglas: Optional[dict] = None,
                       fecha_auditoria: Optional[str] = None) -> dict:
    """Evalua el expediente completo del aprendiz y produce la fila del dataset.

    Args:
        expediente: estado consolidado del expediente.
        reglas: configuracion de reglas (config.json -> reglas).
        fecha_auditoria: fecha ISO de la ejecucion (para trazabilidad).

    Returns:
        Diccionario con TODAS las columnas del esquema (nucleo + extras).
    """
    reglas = reglas or {}
    bitacoras_requeridas = int(reglas.get("bitacoras_requeridas", BITACORAS_REQUERIDAS_DEFAULT))

    f165_existe = bool(expediente.f165)
    f023_existe = bool(expediente.f023)
    arl_existe = bool(expediente.arl)
    carta_existe = bool(expediente.carta_empresa)

    # --- F-023: firmas tripartitas ---
    firma_aprendiz = bool(expediente.firmas_f023.get("FIRMA_APRENDIZ") and
                          expediente.firmas_f023["FIRMA_APRENDIZ"].tiene_firma)
    firma_instructor = bool(expediente.firmas_f023.get("FIRMA_INSTRUCTOR") and
                            expediente.firmas_f023["FIRMA_INSTRUCTOR"].tiene_firma)
    firma_empresa = bool(expediente.firmas_f023.get("FIRMA_COFORMADOR") and
                         expediente.firmas_f023["FIRMA_COFORMADOR"].tiene_firma)

    # --- F-165: visto bueno de la Coordinacion Academica ---
    f165_firmado = False
    if f165_existe:
        aval = expediente.firmas_f165.get("FIRMA_AVAL")
        if aval and aval.tiene_firma:
            f165_firmado = True
        elif any(doc.visto_bueno for doc in expediente.f165):
            f165_firmado = True

    # --- Bitacoras F-147 ---
    numeros = expediente.bitacoras_numeros
    bitacoras_encontradas = len(numeros)
    bitacoras_completas = bitacoras_encontradas >= bitacoras_requeridas
    faltantes = _bitacoras_faltantes(numeros, bitacoras_requeridas)
    auditar_firmas_bitacoras = bool(reglas.get("requiere_firmas_bitacoras", True))
    con_firma = _bitacoras_con_firma(expediente) if auditar_firmas_bitacoras else []
    sin_firma = [n for n in sorted(numeros) if n not in con_firma] if auditar_firmas_bitacoras else []

    # --- ARL: regla legal critica (con exencion por directiva del centro) ---
    arl_no_aplica = bool(reglas.get("arl_no_aplica_proyecto_productivo", True)) and \
        _alternativa_exenta_arl(expediente.alternativa)
    fecha_inicio = _fecha_inicio_etapa(expediente)
    fecha_arl, fuente_arl = _fecha_afiliacion_arl(expediente)
    arl_valida = False
    arl_riesgo_legal = False
    arl_indeterminada = False
    if arl_no_aplica:
        # Alternativa Proyecto Productivo: no se exige certificado ARL
        arl_valida = False
    elif arl_existe and fecha_arl and fecha_inicio:
        arl_valida = fecha_arl <= fecha_inicio
        arl_riesgo_legal = fecha_arl > fecha_inicio
    elif arl_existe and fecha_arl is None:
        arl_indeterminada = True  # hay documento ARL pero no se pudo extraer la fecha

    # --- Estado del expediente ---
    indeterminado = arl_indeterminada or bool(expediente.desconocidos)
    incompleto = (
        (not f165_existe)
        or (not f023_existe)
        or (f023_existe and reglas.get("requiere_firma_aprendiz_f023", True) and not firma_aprendiz)
        or (f023_existe and reglas.get("requiere_firma_instructor_f023", True) and not firma_instructor)
        or (f023_existe and reglas.get("requiere_firma_empresa_f023", True) and not firma_empresa)
        or (f165_existe and reglas.get("requiere_visto_bueno_f165", True) and not f165_firmado)
        or (not bitacoras_completas)
        or (not arl_existe and not arl_no_aplica)
        or (reglas.get("requiere_carta_empresa", True) and not carta_existe)
    )

    motivo_estado = ""
    if arl_riesgo_legal:
        estado = ESTADO_RECHAZADO
        motivo_estado = MOTIVO_RECHAZO_ARL
    elif incompleto:
        estado = ESTADO_INCOMPLETO
    elif indeterminado:
        estado = ESTADO_EN_REVISION
    else:
        estado = ESTADO_AL_DIA

    if not arl_existe and not arl_no_aplica:
        motivo_estado = "ARL_NO_ENCONTRADA"

    # --- Fila del dataset ---
    fila: dict = {
        "NUMERO_DOCUMENTO": expediente.numero_documento or "SIN_IDENTIFICAR",
        "NOMBRE_APRENDIZ": expediente.nombre_aprendiz or "",
        "FICHA_FORMACION": expediente.ficha_formacion or "",
        "ESTADO_AUDITORIA": estado,
        "F165_EXISTE": _bool_csv(f165_existe),
        "F165_FIRMADO": _bool_csv(f165_firmado),
        "F023_EXISTE": _bool_csv(f023_existe),
        "F023_FIRMA_APRENDIZ": _bool_csv(firma_aprendiz),
        "F023_FIRMA_INSTRUCTOR": _bool_csv(firma_instructor),
        "F023_FIRMA_EMPRESA": _bool_csv(firma_empresa),
        "BITACORAS_ENCONTRADAS": bitacoras_encontradas,
        "BITACORAS_COMPLETAS": _bool_csv(bitacoras_completas),
        "ARL_VALIDA": ARL_NO_APLICA_VALOR if arl_no_aplica else _bool_csv(arl_valida),
        "CARTA_EMPRESA_EXISTE": _bool_csv(carta_existe),
        "OBSERVACIONES_COORDINADOR": "",
    }
    fila["OBSERVACIONES_COORDINADOR"] = generar_observacion({
        "F165_EXISTE": f165_existe,
        "F165_FIRMADO": f165_firmado,
        "F023_EXISTE": f023_existe,
        "F023_FIRMA_APRENDIZ": firma_aprendiz,
        "F023_FIRMA_INSTRUCTOR": firma_instructor,
        "F023_FIRMA_EMPRESA": firma_empresa,
        "BITACORAS_ENCONTRADAS": bitacoras_encontradas,
        "ARL_VALIDA": arl_valida,
        "ARL_EXISTE": arl_existe,
        "CARTA_EMPRESA_EXISTE": carta_existe,
        "BITACORAS_FALTANTES": faltantes,
        "BITACORAS_SIN_FIRMA": sin_firma,
        "DOCUMENTOS_SIN_CLASIFICAR": [d.ruta for d in expediente.desconocidos],
    }, bitacoras_requeridas=bitacoras_requeridas, arl_no_aplica=arl_no_aplica)

    # --- Columnas complementarias ---
    fila.update({
        "MOTIVO_ESTADO": motivo_estado,
        "CARPETA_EXPEDIENTE": expediente.carpeta,
        "ARL_EXISTE": _bool_csv(arl_existe),
        "ARL_NO_APLICA": _bool_csv(arl_no_aplica),
        "FECHA_INICIO_EP": fecha_inicio.strftime("%d/%m/%Y") if fecha_inicio else "",
        "FECHA_FIN_EP": (expediente.bd_fecha_fin_ep.strftime("%d/%m/%Y")
                         if expediente.bd_fecha_fin_ep else ""),
        "FECHA_AFILIACION_ARL": fecha_arl.strftime("%d/%m/%Y") if fecha_arl else "",
        "BITACORAS_LISTA": ",".join(str(n) for n in sorted(numeros)),
        "BITACORAS_FALTANTES": ",".join(str(n) for n in faltantes),
        "BITACORAS_FALTANTES_CANTIDAD": len(faltantes),
        "BITACORAS_CON_FIRMAS": ",".join(str(n) for n in con_firma),
        "ALTERNATIVA_REGISTRADA": expediente.alternativa or "",
        "PROGRAMA_FORMACION": expediente.programa_formacion or "",
        "INSTRUCTOR_SEGUIMIENTO": expediente.instructor_seguimiento or "",
        "ARCHIVOS_PROCESADOS": "; ".join(expediente.archivos_procesados),
        "FECHA_AUDITORIA": fecha_auditoria or "",
    })

    log.info(
        "Expediente %s (doc=%s): estado=%s bitacoras=%d/%d arl_valida=%s",
        expediente.carpeta, expediente.numero_documento, estado,
        bitacoras_encontradas, bitacoras_requeridas, arl_valida,
    )
    return fila


def evaluar_expedientes(expedientes: list[Expediente], reglas: Optional[dict] = None,
                        fecha_auditoria: Optional[str] = None) -> list[dict]:
    """Evalua una lista de expedientes en lote."""
    return [
        evaluar_expediente(expediente, reglas=reglas, fecha_auditoria=fecha_auditoria)
        for expediente in expedientes
    ]


MOTIVO_SIN_CARPETA = "SIN_CARPETA_EVIDENCIAS"


def construir_fila_sin_evidencias(registro: dict, fecha_auditoria: Optional[str] = None,
                                  bitacoras_requeridas: int = BITACORAS_REQUERIDAS_DEFAULT) -> dict:
    """Construye la fila del dataset para un aprendiz del maestro SIN carpeta en OneDrive.

    Args:
        registro: fila del maestro cifrado (token, nombre_tkn, ficha, programa,
                  alternativa, fechas e instructores ya tokenizados).
        bitacoras_requeridas: seguimientos mensuales esperados (6 por directiva).

    Returns:
        Fila con el esquema completo: INCOMPLETO + motivo SIN_CARPETA_EVIDENCIAS.
    """
    bitacoras_requeridas = int(bitacoras_requeridas or BITACORAS_REQUERIDAS_DEFAULT)
    arl_no_aplica = _alternativa_exenta_arl(registro.get("alternativa"))
    observacion = (
        "Sin carpeta de evidencias en OneDrive (Coordinación Titulada Virtual). | "
        f"Faltan {bitacoras_requeridas} bitácoras mensuales (GFPI-F-147). "
        f"Registradas: 0/{bitacoras_requeridas}. | "
        "Pendiente la certificación final emitida por la empresa."
    )
    if not arl_no_aplica:
        observacion += (
            " | ALERTA LEGAL: No se encontró certificado de afiliación a la ARL "
            "(Decreto 055 de 2015)."
        )
    fila: dict = {
        "NUMERO_DOCUMENTO": str(registro.get("token", "") or ""),
        "NOMBRE_APRENDIZ": str(registro.get("nombre_tkn", "") or ""),
        "FICHA_FORMACION": str(registro.get("ficha", "") or ""),
        "ESTADO_AUDITORIA": ESTADO_INCOMPLETO,
        "F165_EXISTE": _bool_csv(False),
        "F165_FIRMADO": _bool_csv(False),
        "F023_EXISTE": _bool_csv(False),
        "F023_FIRMA_APRENDIZ": _bool_csv(False),
        "F023_FIRMA_INSTRUCTOR": _bool_csv(False),
        "F023_FIRMA_EMPRESA": _bool_csv(False),
        "BITACORAS_ENCONTRADAS": 0,
        "BITACORAS_COMPLETAS": _bool_csv(False),
        "ARL_VALIDA": ARL_NO_APLICA_VALOR if arl_no_aplica else _bool_csv(False),
        "CARTA_EMPRESA_EXISTE": _bool_csv(False),
        "OBSERVACIONES_COORDINADOR": observacion,
        "MOTIVO_ESTADO": MOTIVO_SIN_CARPETA,
        "CARPETA_EXPEDIENTE": "",
        "ARL_EXISTE": _bool_csv(False),
        "ARL_NO_APLICA": _bool_csv(arl_no_aplica),
        "FECHA_INICIO_EP": "",
        "FECHA_FIN_EP": "",
        "FECHA_AFILIACION_ARL": "",
        "BITACORAS_LISTA": "",
        "BITACORAS_FALTANTES": ",".join(str(n) for n in range(1, bitacoras_requeridas + 1)),
        "BITACORAS_FALTANTES_CANTIDAD": bitacoras_requeridas,
        "BITACORAS_CON_FIRMAS": "",
        "ALTERNATIVA_REGISTRADA": str(registro.get("alternativa", "") or ""),
        "PROGRAMA_FORMACION": str(registro.get("programa", "") or ""),
        "INSTRUCTOR_SEGUIMIENTO": str(registro.get("instructores", "") or ""),
        "ARCHIVOS_PROCESADOS": "",
        "FECHA_AUDITORIA": fecha_auditoria or "",
    }
    return fila
