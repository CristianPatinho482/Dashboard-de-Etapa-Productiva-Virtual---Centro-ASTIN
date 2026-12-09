"""Agent-Reporter: generacion del dataset revision_auditoria.csv y reportes.

El CSV respeta el esquema de MEMORY.md seccion 4 (columnas nucleo) y anade
columnas de diagnostico complementarias al final. Se codifica en UTF-8-SIG
para compatibilidad total con Power BI Desktop y Excel.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from .auditor_engine import COLUMNAS_NUCLEO, TODAS_LAS_COLUMNAS

log = logging.getLogger("astin.reporter")

ESTADOS_ORDEN = ["AL_DIA", "INCOMPLETO", "EN_REVISION", "RECHAZADO"]


def escribir_csv(filas: list[dict], ruta: str | Path,
                 columnas: Optional[list[str]] = None) -> Path:
    """Escribe el dataset consolidado en revision_auditoria.csv.

    Args:
        filas: lista de filas (dicts) con las columnas del esquema.
        ruta: ruta de salida.
        columnas: orden de columnas; por defecto nucleo + extras.

    Returns:
        Path del archivo escrito.
    """
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    columnas = columnas or TODAS_LAS_COLUMNAS

    try:
        import pandas as pd

        marco = pd.DataFrame(filas, columns=columnas)
        marco.to_csv(ruta, index=False, encoding="utf-8-sig")
    except Exception as exc:  # noqa: BLE001 - fallback stdlib
        log.debug("pandas no disponible (%s); usando csv estandar.", exc)
        import csv

        with ruta.open("w", encoding="utf-8-sig", newline="") as fh:
            escritor = csv.DictWriter(fh, fieldnames=columnas, extrasaction="ignore")
            escritor.writeheader()
            for fila in filas:
                escritor.writerow(fila)

    log.info("Dataset escrito: %s (%d filas)", ruta, len(filas))
    return ruta


def escribir_json_detallado(datos: object, ruta: str | Path) -> Path:
    """Exporta el detalle completo de la auditoria en JSON (trazabilidad)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=2, default=str)
    log.info("Detalle JSON escrito: %s", ruta)
    return ruta


COLUMNAS_CSV_PBI = [
    "NUMERO_IDENTIFICACION", "ESTADO_GLOBAL", "BITACORAS_CARGADAS",
    "BITACORAS_FALTANTES", "FIRMA_INSTRUCTOR_F023", "FIRMA_F023_COMPLETA",
    "ARL_VALIDA", "OBSERVACIONES_RECOMENDACIONES", "FECHA_ESCANEO",
]

# Valor que indica alternativa exenta de certificado ARL (Proyecto Productivo).
# La consulta M de Power BI lo interpreta como "Sin dato" (sin alerta).
ARL_NA = "N/A"


def escribir_csv_powerbi(filas: list[dict], ruta: str | Path,
                         anonimizador=None,
                         permitir_identificacion_real: bool = False,
                         ya_tokenizado: bool = False,
                         bitacoras_requeridas: int = 6) -> Path:
    """Exporta el CSV de integracion para el tablero Power BI.

    Contrato de columnas esperado por la consulta M del modelo semantico
    (Fact_Auditoria_Aprendices): NUMERO_IDENTIFICACION, ESTADO_GLOBAL,
    BITACORAS_CARGADAS (int), BITACORAS_FALTANTES (int), FIRMA_INSTRUCTOR_F023 /
    FIRMA_F023_COMPLETA (booleano), ARL_VALIDA (booleano),
    OBSERVACIONES_RECOMENDACIONES y FECHA_ESCANEO (datetime).

    La identificacion se TOKENIZA con la llave institucional para poder unirse
    al libro maestro protegido (hoja 'Datos_Protegidos') sin exponer PII.
    Si no hay anonimizador y no se permite identificacion real, la fila se omite.
    `ya_tokenizado=True` indica que las filas YA vienen tokenizadas (modalidad
    Titulada Virtual): se usan tal cual.
    """
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    def _bool(valor) -> bool:
        if isinstance(valor, str):
            return valor.strip().upper() == "TRUE"
        return bool(valor)

    filas_pbi: list[dict] = []
    omitidas = 0
    for fila in filas:
        documento = str(fila.get("NUMERO_DOCUMENTO", "") or "").strip()
        if (not documento or documento == "SIN_IDENTIFICAR"
                or documento.upper().startswith("EXP-")):
            # SIN_IDENTIFICAR y expedientes huerfanos (sin registro en el
            # maestro) no unen con el libro protegido de Power BI.
            omitidas += 1
            continue

        identificacion: Optional[str]
        if ya_tokenizado:
            identificacion = documento
        elif anonimizador is not None and anonimizador.disponible:
            identificacion = anonimizador.tokenizar_documento(documento)
        elif permitir_identificacion_real:
            identificacion = documento
        else:
            identificacion = None

        if not identificacion:
            omitidas += 1
            log.debug("Fila omitida del CSV PBI (sin token): documento=%s", documento)
            continue

        firma_instructor = _bool(fila.get("F023_FIRMA_INSTRUCTOR", "FALSE"))
        firma_completa = (
            firma_instructor
            and _bool(fila.get("F023_FIRMA_APRENDIZ", "FALSE"))
            and _bool(fila.get("F023_FIRMA_EMPRESA", "FALSE"))
        )
        faltantes_cantidad = fila.get("BITACORAS_FALTANTES_CANTIDAD")
        if faltantes_cantidad in (None, ""):
            faltantes_cantidad = bitacoras_requeridas - int(fila.get("BITACORAS_ENCONTRADAS", 0) or 0)
        fecha_escaneo = fila.get("FECHA_AUDITORIA", "")
        fecha_iso = fecha_escaneo.replace(" ", "T") if fecha_escaneo else ""

        # ARL: conservar 'N/A' (alternativa exenta) para que Power BI lo muestre
        # como "Sin dato"; los demas valores se normalizan a TRUE/FALSE.
        arl_valor = fila.get("ARL_VALIDA", "FALSE")
        if isinstance(arl_valor, str) and arl_valor.strip().upper() == ARL_NA:
            arl_csv = ARL_NA
        else:
            arl_csv = "TRUE" if _bool(arl_valor) else "FALSE"

        filas_pbi.append({
            "NUMERO_IDENTIFICACION": identificacion,
            "ESTADO_GLOBAL": fila.get("ESTADO_AUDITORIA", ""),
            "BITACORAS_CARGADAS": int(fila.get("BITACORAS_ENCONTRADAS", 0) or 0),
            "BITACORAS_FALTANTES": int(faltantes_cantidad or 0),
            "FIRMA_INSTRUCTOR_F023": "TRUE" if firma_instructor else "FALSE",
            "FIRMA_F023_COMPLETA": "TRUE" if firma_completa else "FALSE",
            "ARL_VALIDA": arl_csv,
            "OBSERVACIONES_RECOMENDACIONES": fila.get("OBSERVACIONES_COORDINADOR", ""),
            "FECHA_ESCANEO": fecha_iso,
        })

    try:
        import pandas as pd

        marco = pd.DataFrame(filas_pbi, columns=COLUMNAS_CSV_PBI)
        marco.to_csv(ruta, index=False, encoding="utf-8-sig")
    except Exception as exc:  # noqa: BLE001 - fallback stdlib
        log.debug("pandas no disponible (%s); usando csv estandar.", exc)
        import csv

        with ruta.open("w", encoding="utf-8-sig", newline="") as fh:
            escritor = csv.DictWriter(fh, fieldnames=COLUMNAS_CSV_PBI, extrasaction="ignore")
            escritor.writeheader()
            for fila_pbi in filas_pbi:
                escritor.writerow(fila_pbi)

    log.info("CSV Power BI escrito: %s (%d filas, %d omitidas sin token)",
             ruta, len(filas_pbi), omitidas)
    return ruta


def resumen_estadistico(filas: list[dict]) -> dict:
    """Agrega contadores por estado de auditoria y alertas legales."""
    total = len(filas)
    por_estado = {estado: 0 for estado in ESTADOS_ORDEN}
    alertas_arl = 0
    expedientes_al_dia = 0
    for fila in filas:
        estado = fila.get("ESTADO_AUDITORIA", "EN_REVISION")
        por_estado[estado] = por_estado.get(estado, 0) + 1
        observaciones = fila.get("OBSERVACIONES_COORDINADOR", "")
        if "ALERTA LEGAL" in observaciones:
            alertas_arl += 1
        if estado == "AL_DIA":
            expedientes_al_dia += 1
    return {
        "total_expedientes": total,
        "por_estado": por_estado,
        "al_dia": expedientes_al_dia,
        "alertas_legales_arl": alertas_arl,
    }


def _escapan_md(texto: str) -> str:
    return texto.replace("|", "\\|").replace("\n", " ")


def generar_informe_markdown(filas: list[dict], ruta: str | Path,
                             origen: Optional[str] = None) -> Path:
    """Genera un informe narrativo en Markdown para la Coordinacion Academica."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    resumen = resumen_estadistico(filas)

    lineas: list[str] = []
    lineas.append("# Informe de Auditoría Documental de Etapa Productiva")
    lineas.append("")
    lineas.append(f"- **Centro:** ASTIN — Regional Valle (SENA)")
    lineas.append(f"- **Fecha de generación:** {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    if origen:
        lineas.append(f"- **Origen de datos:** `{origen}`")
    lineas.append(f"- **Expedientes auditados:** {resumen['total_expedientes']}")
    lineas.append(f"- **Expedientes al día:** {resumen['al_dia']}")
    lineas.append(f"- **Alertas legales ARL:** {resumen['alertas_legales_arl']}")
    lineas.append("")
    lineas.append("## Resumen por estado")
    lineas.append("")
    lineas.append("| Estado | Expedientes |")
    lineas.append("| :--- | ---: |")
    for estado in ESTADOS_ORDEN:
        lineas.append(f"| {estado} | {resumen['por_estado'].get(estado, 0)} |")
    lineas.append("")
    lineas.append("## Detalle por aprendiz")
    lineas.append("")
    lineas.append("| Documento | Aprendiz | Ficha | Estado | Bitácoras | Observaciones |")
    lineas.append("| :--- | :--- | :--- | :--- | ---: | :--- |")
    for fila in filas:
        lineas.append(
            f"| {_escapan_md(str(fila.get('NUMERO_DOCUMENTO', '')))} "
            f"| {_escapan_md(str(fila.get('NOMBRE_APRENDIZ', '')))} "
            f"| {_escapan_md(str(fila.get('FICHA_FORMACION', '')))} "
            f"| {fila.get('ESTADO_AUDITORIA', '')} "
            f"| {fila.get('BITACORAS_ENCONTRADAS', 0)}/12 "
            f"| {_escapan_md(str(fila.get('OBSERVACIONES_COORDINADOR', '')))} |"
        )
    lineas.append("")
    lineas.append("---")
    lineas.append("*Este informe fue generado automáticamente por el Sistema Automatizado de "
                  "Auditoría Documental de Etapa Productiva (SENA Centro ASTIN). La toma de "
                  "decisiones disciplinarias es competencia exclusiva de los funcionarios "
                  "autorizados del Centro.*")

    ruta.write_text("\n".join(lineas), encoding="utf-8")
    log.info("Informe Markdown escrito: %s", ruta)
    return ruta


def imprimir_resumen_consola(filas: list[dict]) -> None:
    """Imprime un resumen legible en consola (ASCII seguro)."""
    resumen = resumen_estadistico(filas)
    print("")
    print("=" * 62)
    print(" RESUMEN DE AUDITORIA - SENA CENTRO ASTIN")
    print("=" * 62)
    print(f" Expedientes auditados ....... {resumen['total_expedientes']}")
    print(f" Al dia ...................... {resumen['al_dia']}")
    for estado in ESTADOS_ORDEN:
        if estado != "AL_DIA":
            print(f" {estado:<24} {resumen['por_estado'].get(estado, 0)}")
    print(f" Alertas legales ARL ......... {resumen['alertas_legales_arl']}")
    print("=" * 62)
