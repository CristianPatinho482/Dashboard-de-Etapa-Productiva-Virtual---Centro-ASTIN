"""Script principal de orquestacion e ingesta masiva (Agent-Architect).

Flujo:
1. Carga config.json (sin rutas hardcodeadas).
2. Carga la Base de Datos Etapa Productiva (cruce por NUMERO_DOCUMENTO).
3. Descubre expedientes (subcarpetas por aprendiz o archivos planos).
4. Por cada expediente: clasifica archivos por contenido, detecta firmas,
   evalua reglas de negocio y genera la fila del dataset.
5. Emite revision_auditoria.csv + auditoria_detallada.json + informe Markdown.

Soporta idempotencia (cache por hash de archivos) y logging dual
(consola + archivo en logs/ con UTF-8).

Uso:
    python main.py
    python main.py --config otra_config.json --modalidad plano --fuerza
    python main.py --carpeta "C:\\ruta\\expedientes" --solo-aprendiz 1012916660
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from src.auditor_engine import (
    Expediente,
    construir_fila_sin_evidencias,
    evaluar_expediente,
)
from src.classifier import clasificar_archivo
from src.config_loader import cargar_config
from src.incremental_scanner import EscaneoIncremental
from src.reporter import (
    escribir_csv,
    escribir_csv_powerbi,
    escribir_json_detallado,
    generar_informe_markdown,
    imprimir_resumen_consola,
    resumen_estadistico,
)
from src.signature_detector import detectar_firmas_formato
from src.virtual_ingestor import descubrir_estructura, normalizar
from src.web_dashboard_generator import construir_dataset, generar_sitio

log = logging.getLogger("astin.main")


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
def configurar_logging(carpeta_logs: str, verbose: bool) -> None:
    """Configura logging dual: consola + archivo UTF-8."""
    nivel = logging.DEBUG if verbose else logging.INFO
    formato = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
    raiz = logging.getLogger()
    raiz.setLevel(nivel)
    raiz.handlers.clear()

    consola = logging.StreamHandler(sys.stdout)
    consola.setLevel(nivel)
    consola.setFormatter(logging.Formatter("%(levelname)-7s | %(message)s"))
    raiz.addHandler(consola)

    try:
        ruta_logs = Path(carpeta_logs)
        ruta_logs.mkdir(parents=True, exist_ok=True)
        archivo = logging.FileHandler(
            ruta_logs / f"auditoria_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log",
            encoding="utf-8",
        )
        archivo.setLevel(nivel)
        archivo.setFormatter(logging.Formatter(formato))
        raiz.addHandler(archivo)
    except OSError as exc:  # noqa: BLE001
        log.warning("No se pudo crear el archivo de log: %s", exc)


# ---------------------------------------------------------------------------
# Base de Datos Etapa Productiva
# ---------------------------------------------------------------------------
MESES_ES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11,
    "diciembre": 12,
}


def _coaccionar_fecha(valor) -> Optional[datetime]:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor
    texto = str(valor).strip()
    if not texto:
        return None

    # Formato en espanol: "08 de junio 2026" / "08 de junio de 2026"
    match_es = re.fullmatch(
        r"(\d{1,2})\s+de\s+([a-záéíóúñü]+)(?:\s+de\s+|\s+)(\d{2,4})", texto.lower()
    )
    if match_es:
        dia = int(match_es.group(1))
        mes = MESES_ES.get(match_es.group(2))
        anio = int(match_es.group(3))
        if mes:
            if anio < 100:
                anio += 2000
            try:
                return datetime(anio, mes, dia)
            except ValueError:
                return None

    # Recorta el componente horario y normaliza separadores
    texto_fecha = texto.split(" ")[0].replace("-", "/")
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(texto_fecha, formato)
        except ValueError:
            continue
    return None


def _coaccionar_numero_documento(valor) -> Optional[str]:
    if valor is None:
        return None
    if isinstance(valor, float):
        if valor != valor:  # NaN
            return None
        return str(int(valor))
    texto = str(valor).strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto or None


def _coaccionar_texto(valor) -> str:
    """Texto plano desde celda de Excel (elimina el sufijo '.0' de floats enteros)."""
    if valor is None:
        return ""
    if isinstance(valor, float):
        if valor != valor:
            return ""
        if valor.is_integer():
            return str(int(valor))
        return str(valor)
    return str(valor).strip()


def cargar_base_datos(ruta: Optional[str], config_bd: dict) -> dict[str, dict]:
    """Carga la BD Etapa Productiva indexada por NUMERO_DOCUMENTO.

    Tolera archivos placeholder de OneDrive (solo-nube) copiando a temporal.
    Devuelve {} si la BD no existe o no se puede leer (degradacion controlada).
    """
    if not ruta:
        log.info("No se configuro base_datos_aprendices; se omite el cruce con la BD.")
        return {}

    ruta_bd = Path(ruta)
    if not ruta_bd.exists():
        log.warning("Base de datos no encontrada: %s", ruta_bd)
        return {}

    columnas = config_bd.get("columnas", {}) or {}
    col_doc = columnas.get("numero_documento", "NUMERO_DOCUMENTO")
    col_ficha = columnas.get("ficha", "FICHA")
    col_nombre = columnas.get("nombre", "NOMBRE")
    col_apellido1 = columnas.get("primer_apellido", "PRIMER_APELLIDO")
    col_apellido2 = columnas.get("segundo_apellido", "SEGUNDO_APELLIDO")
    col_alternativa = columnas.get("alternativa", "ALTERNATIVA REGISTRADA")
    col_programa = columnas.get("programa", "PROGRAMA")
    col_modalidad = columnas.get("modalidad", "MODALIDAD")
    col_inicio = columnas.get("fecha_inicio_ep", "FECHA INICIO ETAPA PRODUCTIVA")
    col_fin = columnas.get("fecha_fin_ep", "FECHA FIN ETAPA PRODUCTIVA")
    col_arl = columnas.get("fecha_afil_arl", "FECHA DE AFILIACIÓN ARL (SENA)")
    col_inst1 = columnas.get("instructor_seguimiento_1", "INSTRUCTOR DE SEGUIMIENTO 1")
    col_inst2 = columnas.get("instructor_seguimiento_2", "INSTRUCTOR DE SEGUIMIENTO 2")
    col_inst3 = columnas.get("instructor_seguimiento_3", "INSTRUCTOR DE SEGUIMIENTO 3")

    try:
        import pandas as pd

        marco = pd.read_excel(ruta_bd, sheet_name=config_bd.get("hoja") or 0,
                              engine="openpyxl")
    except PermissionError:
        import shutil
        import tempfile

        temporal = Path(tempfile.gettempdir()) / "astin_placeholder" / ruta_bd.name
        temporal.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(ruta_bd), str(temporal))
        import pandas as pd

        marco = pd.read_excel(temporal, sheet_name=config_bd.get("hoja") or 0,
                              engine="openpyxl")
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo leer la base de datos (%s). Se continua sin cruce BD.", exc)
        return {}

    registros: dict[str, dict] = {}
    for _indice, fila in marco.iterrows():
        numero = _coaccionar_numero_documento(fila.get(col_doc))
        if not numero:
            continue
        nombre = " ".join(
            parte for parte in (
                _coaccionar_texto(fila.get(c))
                for c in (col_nombre, col_apellido1, col_apellido2)
            ) if parte
        ).strip()
        ficha = _coaccionar_texto(fila.get(col_ficha))
        if ficha and not ficha.isdigit():
            log.debug("Ficha no numerica '%s' para el documento %s; se ignora.",
                      ficha, numero)
            ficha = ""
        programa = _coaccionar_texto(fila.get(col_programa)).rstrip(". ").strip()
        registros[numero] = {
            "numero_documento": numero,
            "nombre": nombre,
            "ficha": ficha,
            "alternativa": _coaccionar_texto(fila.get(col_alternativa)),
            "programa": programa,
            "modalidad": _coaccionar_texto(fila.get(col_modalidad)),
            "instructores": "; ".join(
                t for t in (_coaccionar_texto(fila.get(c)) for c in (col_inst1, col_inst2, col_inst3))
                if t
            ),
            "fecha_inicio_ep": _coaccionar_fecha(fila.get(col_inicio)),
            "fecha_fin_ep": _coaccionar_fecha(fila.get(col_fin)),
            "fecha_afil_arl": _coaccionar_fecha(fila.get(col_arl)),
        }
    log.info("Base de datos cargada: %d aprendices indexados.", len(registros))
    return registros


# ---------------------------------------------------------------------------
# Descubrimiento de expedientes
# ---------------------------------------------------------------------------
def _archivo_valido(ruta: Path, config_ingesta: dict) -> bool:
    extensiones = {e.lower() for e in config_ingesta.get("extensiones_validas", [])}
    if ruta.suffix.lower() not in extensiones:
        return False
    for patron in config_ingesta.get("excluir_archivos", []):
        if fnmatch.fnmatch(ruta.name.lower(), patron.lower()):
            return False
    return True


def descubrir_expedientes(origen: Path, config_ingesta: dict) -> dict[str, list[Path]]:
    """Descubre expedientes: {nombre_expediente: [archivos]}.

    - modalidad 'subcarpetas': cada subcarpeta es un expediente.
    - modalidad 'plano': los archivos sueltos en la raiz son UN expediente.
    """
    modalidad = config_ingesta.get("modalidad", "subcarpetas")
    excluidas = {c.lower() for c in config_ingesta.get("excluir_carpetas", [])}
    expedientes: dict[str, list[Path]] = {}

    if not origen.exists():
        log.warning("El directorio origen no existe: %s", origen)
        return {}

    if modalidad == "plano":
        archivos = [p for p in origen.iterdir() if p.is_file() and _archivo_valido(p, config_ingesta)]
        if archivos:
            expedientes["EXPEDIENTE_RAIZ"] = sorted(archivos)
        return expedientes

    # modalidad subcarpetas
    for subcarpeta in sorted(origen.iterdir()):
        if not subcarpeta.is_dir() or subcarpeta.name.lower() in excluidas:
            continue
        archivos = [
            p for p in subcarpeta.rglob("*")
            if p.is_file() and _archivo_valido(p, config_ingesta)
        ]
        if archivos:
            expedientes[subcarpeta.name] = sorted(archivos)
    return expedientes


def _hash_expediente(archivos: list[Path]) -> str:
    """Hash estable del contenido del expediente (para idempotencia)."""
    digesto = hashlib.sha256()
    for archivo in archivos:
        try:
            stat = archivo.stat()
        except OSError:
            continue
        digesto.update(str(archivo).encode("utf-8"))
        digesto.update(str(stat.st_size).encode("utf-8"))
        digesto.update(str(stat.st_mtime_ns).encode("utf-8"))
    return digesto.hexdigest()


def cargar_cache(ruta_cache: str) -> dict:
    try:
        with open(ruta_cache, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}


def guardar_cache(ruta_cache: str, cache: dict) -> None:
    try:
        Path(ruta_cache).parent.mkdir(parents=True, exist_ok=True)
        with open(ruta_cache, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, ensure_ascii=False, indent=2, default=str)
    except OSError as exc:  # noqa: BLE001
        log.warning("No se pudo guardar la cache de estado: %s", exc)


# ---------------------------------------------------------------------------
# Procesamiento de expedientes
# ---------------------------------------------------------------------------
def _identificar_aprendiz(docs, carpeta: str) -> Optional[str]:
    """Extrae el NUMERO_DOCUMENTO desde los documentos o heuristica de carpeta."""
    import re

    for doc in docs:
        if doc.numero_documento:
            return doc.numero_documento
    tokens = re.findall(r"\d{6,12}", carpeta)
    return tokens[-1] if tokens else None


def procesar_expediente(nombre: str, archivos: list[Path], config: dict,
                        bd: dict[str, dict], analizar_firmas: bool = True) -> dict:
    """Procesa un expediente completo y devuelve la fila del dataset + detalle."""
    ingesta = config.get("ingesta", {})
    max_paginas = int(ingesta.get("max_paginas_texto", 2))
    patrones_extra = config.get("clasificacion", {}).get("patrones_extra") or {}
    bonus = int(config.get("clasificacion", {}).get("bonus_codigo_formulario", 15))
    config_firmas = config.get("firmas", {})
    reglas = config.get("reglas", {})

    expediente = Expediente(carpeta=nombre)
    detalle_documentos: list[dict] = []

    for archivo in archivos:
        doc = clasificar_archivo(archivo, max_paginas=max_paginas,
                                 patrones_extra=patrones_extra, bonus_codigo=bonus)
        expediente.archivos_procesados.append(archivo.name)
        detalle_documentos.append({
            "archivo": archivo.name,
            "tipo": doc.tipo,
            "confianza": doc.confianza,
            "bitacora_numero": doc.bitacora_numero,
            "error": doc.error,
        })
        destino = {
            "F165": expediente.f165,
            "F023": expediente.f023,
            "F147": expediente.f147,
            "ARL": expediente.arl,
            "CARTA_EMPRESA": expediente.carta_empresa,
        }.get(doc.tipo, expediente.desconocidos)
        destino.append(doc)

    # Identificacion y cruce con la BD
    numero_documento = _identificar_aprendiz(
        expediente.f165 + expediente.f023 + expediente.f147 + expediente.arl, nombre
    )
    expediente.numero_documento = numero_documento
    registro_bd = bd.get(numero_documento or "", {})
    if registro_bd:
        expediente.nombre_aprendiz = registro_bd.get("nombre")
        expediente.ficha_formacion = registro_bd.get("ficha")
        expediente.alternativa = registro_bd.get("alternativa")
        expediente.programa_formacion = registro_bd.get("programa")
        expediente.instructor_seguimiento = registro_bd.get("instructores")
        expediente.bd_fecha_inicio_ep = registro_bd.get("fecha_inicio_ep")
        expediente.bd_fecha_fin_ep = registro_bd.get("fecha_fin_ep")
        expediente.bd_fecha_afil_arl = registro_bd.get("fecha_afil_arl")

    # Deteccion de firmas (opcional: --sin-firmas acelera el barrido)
    if analizar_firmas:
        for doc in expediente.f023[:1]:
            expediente.firmas_f023 = detectar_firmas_formato(doc.ruta, "F023", config_firmas)
        for doc in expediente.f165[:1]:
            expediente.firmas_f165 = detectar_firmas_formato(doc.ruta, "F165", config_firmas)
        if reglas.get("requiere_firmas_bitacoras", True):
            for doc in expediente.f147:
                if doc.bitacora_numero is not None:
                    expediente.firmas_f147[str(doc.bitacora_numero)] = detectar_firmas_formato(
                        doc.ruta, "F147", config_firmas
                    )

    fila = evaluar_expediente(expediente, reglas=reglas,
                              fecha_auditoria=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    return {
        "fila": fila,
        "detalle": {
            "carpeta": nombre,
            "numero_documento": expediente.numero_documento,
            "documentos": detalle_documentos,
            "firmas_f023": {z: r.metodo for z, r in expediente.firmas_f023.items()},
            "firmas_f165": {z: r.metodo for z, r in expediente.firmas_f165.items()},
        },
    }


# ---------------------------------------------------------------------------
# Modalidad Titulada Virtual (jerarquia Programa -> Ficha -> Aprendiz)
# ---------------------------------------------------------------------------
def cargar_maestro_cifrado(ruta: Optional[str]) -> list[dict]:
    """Carga el maestro protegido (cifrado) de aprendices activos en EP.

    Fuente: 'BASE DE DATOS ETAPA PRODUCTIVA_cifrado' (.csv preferente; .xlsx
    con hoja 'Datos_Protegidos' como respaldo). Solo se conservan los
    aprendices con FECHA INICIO ETAPA PRODUCTIVA registrada (activos).
    """
    if not ruta:
        log.warning("No se configuro ingesta_virtual.maestro_cifrado; el cruce quedara vacio.")
        return []

    ruta_maestro = Path(ruta)
    if not ruta_maestro.exists():
        log.warning("Maestro cifrado no encontrado: %s", ruta_maestro)
        return []

    marco = None
    try:
        import pandas as pd

        if ruta_maestro.suffix.lower() == ".csv":
            marco = pd.read_csv(ruta_maestro, sep=";", encoding="utf-8-sig", dtype=str)
        else:
            marco = pd.read_excel(ruta_maestro, sheet_name="Datos_Protegidos",
                                  engine="openpyxl")
    except PermissionError:
        import shutil
        import tempfile

        temporal = Path(tempfile.gettempdir()) / "astin_placeholder" / ruta_maestro.name
        temporal.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(ruta_maestro), str(temporal))
        import pandas as pd

        marco = pd.read_csv(temporal, sep=";", encoding="utf-8-sig", dtype=str)
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo leer el maestro cifrado (%s).", exc)
        return []

    registros: list[dict] = []
    for _indice, fila in marco.iterrows():
        token = _coaccionar_numero_documento(fila.get("NUMERO_DOCUMENTO"))
        fecha_inicio = _coaccionar_fecha(fila.get("FECHA INICIO ETAPA PRODUCTIVA"))
        if not token or fecha_inicio is None:
            continue  # solo aprendices activos en Etapa Productiva

        nombre_tkn = " ".join(
            _coaccionar_texto(fila.get(c)) for c in ("NOMBRE", "PRIMER_APELLIDO", "SEGUNDO_APELLIDO")
        ).strip()
        instructores = "; ".join(dict.fromkeys(
            t for t in (_coaccionar_texto(fila.get(c))
                        for c in ("INSTRUCTOR DE SEGUIMIENTO 1",
                                  "INSTRUCTOR DE SEGUIMIENTO 2",
                                  "INSTRUCTOR DE SEGUIMIENTO 3"))
            if t
        ))
        registros.append({
            "token": token,
            "nombre_tkn": nombre_tkn,
            "ficha": _coaccionar_texto(fila.get("FICHA")),
            "programa": _coaccionar_texto(fila.get("PROGRAMA")),
            "alternativa": _coaccionar_texto(fila.get("ALTERNATIVA REGISTRADA")),
            "fecha_inicio_ep": fecha_inicio,
            "fecha_fin_ep": _coaccionar_fecha(fila.get("FECHA FIN ETAPA PRODUCTIVA")),
            "fecha_afil_arl": _coaccionar_fecha(fila.get("FECHA DE AFILIACIÓN ARL (SENA)")),
            "instructores": instructores,
        })

    log.info("Maestro cifrado cargado: %d aprendices activos en EP.", len(registros))
    return registros


def _buscar_documento_por_nombre_bd(nombre_carpeta: str, bd_real: dict[str, dict]) -> Optional[str]:
    """Respaldo de identificacion: cruza el nombre de la carpeta del aprendiz
    (p. ej. '01. VANESA_GALINDO') contra los nombres reales de la BD.

    Devuelve el numero de documento si la coincidencia es UNICA; None si es
    ambigua o no existe (nunca se asume un dato dudoso).
    """
    tokens = [t for t in normalizar(nombre_carpeta).split() if not t.isdigit()]
    if len(tokens) < 2:
        return None
    aguja = " ".join(tokens)
    coincidencias = [
        doc for doc, registro in bd_real.items()
        if aguja in normalizar(registro.get("nombre", ""))
    ]
    if len(coincidencias) == 1:
        return coincidencias[0]
    if len(coincidencias) > 1:
        log.warning("Identificacion ambigua para carpeta '%s': %d candidatos.",
                    nombre_carpeta, len(coincidencias))
    return None


def _buscar_token_por_nombre_en_ficha(vexp, maestro: list[dict]) -> Optional[str]:
    """Respaldo por nombre: cruza los tokens del nombre de la carpeta
    con el maestro, RESTRINGIDO a la misma ficha (evita coincidencias cruzadas).
    Ahora usa nombres reales en lugar de tokens enmascarados."""
    tokens = [t for t in normalizar(vexp.carpeta).split() if not t.isdigit()]
    if len(tokens) < 2:
        return None

    candidatos = [m for m in maestro if m.get("ficha") == vexp.ficha]
    coincidencias: list[str] = []
    for registro in candidatos:
        nombre_tkn = registro.get("nombre_tkn", "")
        aciertos = 0
        for token_palabra in tokens:
            # Búsqueda por nombre real en lugar de token
            nombre_variantes = [token_palabra, token_palabra.title(), token_palabra.upper()]
            match = False
            for variante in nombre_variantes:
                if variante in nombre_tkn:
                    match = True
                    break
            if match:
                aciertos += 1
        if aciertos >= 2 and aciertos == len(tokens):
            coincidencias.append(registro.get("token", ""))
    if len(coincidencias) == 1:
        return coincidencias[0]
    if len(coincidencias) > 1:
        log.warning("Coincidencia de nombre ambigua en ficha %s: %d candidatos.",
                    vexp.ficha, len(coincidencias))
    return None


def _identificador_anonimo(clave: str) -> str:
    """Identificador estable y anonimo para expedientes sin registro en el maestro."""
    import hashlib

    return "EXP-" + hashlib.sha256(clave.encode("utf-8")).hexdigest()[:10].upper()


def _coincide_solo_aprendiz(fila: dict, objetivo: Optional[str]) -> bool:
    """True si la fila corresponde al documento solicitado (o si no hay filtro).

    El filtro debe aplicarse tambien a las filas reutilizadas desde el cache de
    idempotencia y a los aprendices sin carpeta, no solo al procesamiento nuevo.
    """
    if not objetivo:
        return True
    documento = str(fila.get("NUMERO_DOCUMENTO", "") or "").strip()
    return documento == str(objetivo).strip()


def _texto_visible(valor) -> str:
    """Devuelve el texto real y descarta nombres/instructores tokenizados.

    El maestro cifrado historico conserva valores 'TKN_...' que no deben
    publicarse en el dashboard cuando la BD real no tiene el registro.
    """
    texto = str(valor or "").strip()
    return "" if "TKN_" in texto else texto


def _enriquecer_maestro_con_bd(maestro: list[dict],
                               bd_real: dict[str, dict]) -> list[dict]:
    """Reemplaza nombres e instructores tokenizados por los datos reales de la BD.

    La BD Etapa Productiva sin cifrar es la fuente de nombres reales indexada
    por NUMERO_DOCUMENTO; el maestro cifrado legado solo aporta la estructura.
    """
    for registro in maestro:
        token = str(registro.get("token", "") or "")
        real = bd_real.get(token, {})
        if real:
            registro["nombre_tkn"] = real.get("nombre") or _texto_visible(
                registro.get("nombre_tkn"))
            if real.get("instructores"):
                registro["instructores"] = real["instructores"]
            for campo in ("ficha", "programa", "alternativa",
                          "fecha_inicio_ep", "fecha_fin_ep", "fecha_afil_arl"):
                if real.get(campo) is not None:
                    registro[campo] = real[campo]
        registro["nombre_tkn"] = _texto_visible(registro.get("nombre_tkn"))
        registro["instructores"] = _texto_visible(registro.get("instructores"))
    return maestro


def _cargar_maestro_desde_bd(bd_real: dict[str, dict]) -> list[dict]:
    """Construye el maestro de aprendices activos en EP desde la BD real.

    Se usa cuando el maestro cifrado legado tiene documentos y nombres
    tokenizados (sin ninguna coincidencia con la BD), para no perder los
    nombres reales ni duplicar aprendices con y sin carpeta.
    """
    registros: list[dict] = []
    for documento, real in bd_real.items():
        if not real.get("fecha_inicio_ep"):
            continue
        registros.append({
            "token": str(documento),
            "nombre_tkn": str(real.get("nombre", "") or ""),
            "ficha": str(real.get("ficha", "") or ""),
            "programa": str(real.get("programa", "") or ""),
            "alternativa": str(real.get("alternativa", "") or ""),
            "fecha_inicio_ep": real.get("fecha_inicio_ep"),
            "fecha_fin_ep": real.get("fecha_fin_ep"),
            "fecha_afil_arl": real.get("fecha_afil_arl"),
            "instructores": str(real.get("instructores", "") or ""),
        })
    return registros


def _filtrar_maestro_por_modalidad(maestro: list[dict],
                                   bd_real: dict[str, dict],
                                   modalidad: str) -> list[dict]:
    """Conserva solo los aprendices de la modalidad indicada.

    Descarta, por ejemplo, los aprendices presenciales cuando el tablero es de
    Titulada Virtual. Los registros sin contraparte en la BD o sin modalidad
    registrada se conservan para no perder informacion si la BD no trae la
    columna MODALIDAD.
    """
    objetivo = normalizar(modalidad)
    if not objetivo or not bd_real:
        return maestro

    filtrados: list[dict] = []
    for registro in maestro:
        token = str(registro.get("token", "") or "")
        real = bd_real.get(token)
        modalidad_real = normalizar(real.get("modalidad", "")) if real else ""
        if not modalidad_real or modalidad_real == objetivo:
            filtrados.append(registro)
    return filtrados


def _tokens_nombre(nombre: str) -> list[str]:
    """Tokens alfabeticos del nombre de una carpeta o de la BD."""
    return [t for t in normalizar(nombre).split() if not t.isdigit() and len(t) > 1]


def _nombre_desde_carpeta(nombre_carpeta: str) -> str:
    """Nombre visible del aprendiz deducido del nombre de su carpeta.

    Respaldo cuando la BD y el maestro no registran al aprendiz: la carpeta
    "01. BETO_ENRIQUE_CONDE_CONTAR" produce "BETO ENRIQUE CONDE CONTAR".
    """
    texto = re.sub(r"^\s*\d+\s*[.\-)]\s*", "", str(nombre_carpeta or "").strip())
    texto = texto.replace("_", " ")
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto.upper()


def _nombre_coincide_carpeta(nombre_carpeta: str, nombre_bd: str) -> bool:
    """True si el nombre de la carpeta coincide con el nombre real de la BD.

    Evita asignar a un aprendiz el documento de otro cuando la carpeta contiene
    un archivo compartido con varias identificaciones.
    """
    tokens = _tokens_nombre(nombre_carpeta)
    if len(tokens) < 2:
        return True  # sin suficientes datos no se puede validar
    nombre_norm = normalizar(nombre_bd)
    aciertos = sum(1 for token in tokens if token in nombre_norm)
    return aciertos >= 2


def procesar_expediente_virtual(vexp, config: dict,
                                maestro_por_token: dict[str, dict],
                                maestro: list[dict],
                                bd_real: dict[str, dict],
                                analizar_firmas: bool = True) -> tuple[dict, dict, Optional[str]]:
    """Procesa un expediente virtual (Titulada Virtual) y devuelve (fila, detalle, token)."""
    ingesta = config.get("ingesta", {})
    max_paginas = int(ingesta.get("max_paginas_texto", 2))
    patrones_extra = config.get("clasificacion", {}).get("patrones_extra") or {}
    bonus = int(config.get("clasificacion", {}).get("bonus_codigo_formulario", 15))
    config_firmas = config.get("firmas", {})
    reglas = config.get("reglas", {})

    expediente = Expediente(carpeta=vexp.clave,
                            ficha_formacion=vexp.ficha,
                            programa_formacion=vexp.programa)
    detalle_documentos: list[dict] = []

    for archivo in vexp.archivos:
        doc = clasificar_archivo(archivo, max_paginas=max_paginas,
                                 patrones_extra=patrones_extra, bonus_codigo=bonus)
        expediente.archivos_procesados.append(archivo.name)
        detalle_documentos.append({
            "archivo": archivo.name,
            "tipo": doc.tipo,
            "confianza": doc.confianza,
            "bitacora_numero": doc.bitacora_numero,
            "ubicacion": vexp.rol_por_archivo.get(str(archivo), "general"),
            "error": doc.error,
        })
        destino = {
            "F165": expediente.f165,
            "F023": expediente.f023,
            "F147": expediente.f147,
            "ARL": expediente.arl,
            "CARTA_EMPRESA": expediente.carta_empresa,
        }.get(doc.tipo, expediente.desconocidos)
        destino.append(doc)

    # Identificacion: carpeta -> nombre en BD -> PDFs (con validacion de nombre)
    doc_pdf = _identificar_aprendiz(
        expediente.f165 + expediente.f023 + expediente.f147 + expediente.arl, vexp.carpeta
    )
    doc_nombre = _buscar_documento_por_nombre_bd(vexp.carpeta, bd_real)
    numero_real = vexp.documento_carpeta or doc_nombre or doc_pdf

    if not vexp.documento_carpeta and not doc_nombre and doc_pdf:
        registro_pdf = bd_real.get(doc_pdf, {})
        if registro_pdf and not _nombre_coincide_carpeta(
                vexp.carpeta, registro_pdf.get("nombre", "")):
            log.warning(
                "Documento %s de '%s' no coincide con el nombre de la carpeta; "
                "se omite para evitar una identificacion cruzada.",
                doc_pdf, vexp.carpeta,
            )
            numero_real = None

    token = numero_real or _buscar_token_por_nombre_en_ficha(vexp, maestro)

    huerfano = not token
    expediente.numero_documento = token or "SIN_IDENTIFICAR"

    registro_maestro = maestro_por_token.get(token or "", {})
    registro_bd = bd_real.get(token or "", {})
    if registro_bd:
        expediente.nombre_aprendiz = registro_bd.get("nombre")
        expediente.ficha_formacion = registro_bd.get("ficha") or vexp.ficha
        expediente.programa_formacion = registro_bd.get("programa") or vexp.programa
        expediente.alternativa = registro_bd.get("alternativa")
        expediente.instructor_seguimiento = registro_bd.get("instructores")
        expediente.bd_fecha_inicio_ep = registro_bd.get("fecha_inicio_ep")
        expediente.bd_fecha_fin_ep = registro_bd.get("fecha_fin_ep")
        expediente.bd_fecha_afil_arl = registro_bd.get("fecha_afil_arl")
    elif registro_maestro:
        expediente.nombre_aprendiz = _texto_visible(registro_maestro.get("nombre_tkn"))
        expediente.ficha_formacion = registro_maestro.get("ficha") or vexp.ficha
        expediente.programa_formacion = registro_maestro.get("programa") or vexp.programa
        expediente.alternativa = registro_maestro.get("alternativa")
        expediente.instructor_seguimiento = _texto_visible(
            registro_maestro.get("instructores"))
        expediente.bd_fecha_inicio_ep = registro_maestro.get("fecha_inicio_ep")
        expediente.bd_fecha_fin_ep = registro_maestro.get("fecha_fin_ep")
        expediente.bd_fecha_afil_arl = registro_maestro.get("fecha_afil_arl")

    if not expediente.nombre_aprendiz:
        expediente.nombre_aprendiz = _nombre_desde_carpeta(vexp.carpeta)

    # Deteccion de firmas
    if analizar_firmas:
        for doc in expediente.f023[:1]:
            expediente.firmas_f023 = detectar_firmas_formato(doc.ruta, "F023", config_firmas)
        for doc in expediente.f165[:1]:
            expediente.firmas_f165 = detectar_firmas_formato(doc.ruta, "F165", config_firmas)
        if reglas.get("requiere_firmas_bitacoras", True):
            for doc in expediente.f147:
                if doc.bitacora_numero is not None:
                    expediente.firmas_f147[str(doc.bitacora_numero)] = detectar_firmas_formato(
                        doc.ruta, "F147", config_firmas
                    )

    fila = evaluar_expediente(expediente, reglas=reglas,
                              fecha_auditoria=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    if huerfano:
        fila["MOTIVO_ESTADO"] = "SIN_REGISTRO_MAESTRO"
        nota = ("Expediente sin identificación: el aprendiz no se encontró en el maestro "
                "(posible cohorte no registrada o inconsistencia de nombres).")
        fila["OBSERVACIONES_COORDINADOR"] = nota + (
            " | " + fila["OBSERVACIONES_COORDINADOR"]
            if fila["OBSERVACIONES_COORDINADOR"] else ""
        )
    return fila, {
        "carpeta": vexp.clave,
        "numero_documento": expediente.numero_documento,
        "programa": expediente.programa_formacion,
        "ficha": expediente.ficha_formacion,
        "documentos": detalle_documentos,
        "firmas_f023": {z: r.metodo for z, r in expediente.firmas_f023.items()},
        "firmas_f165": {z: r.metodo for z, r in expediente.firmas_f165.items()},
    }, token


def _ejecutar_titulada_virtual(config: dict, args, bd_real: dict[str, dict],
                               ) -> tuple[list[dict], list[dict], Path]:
    """Escaneo rutinario incremental de la jerarquia Titulada Virtual.

    Returns:
        (filas, detalle_expedientes, raiz)
    """
    config_iv = config.get("ingesta_virtual", {})
    raiz = Path(args.carpeta) if args.carpeta else (
        Path(config_iv.get("raiz")) if config_iv.get("raiz") else None)
    if raiz is None or not raiz.exists():
        log.error("Raiz de Titulada Virtual inexistente: %s", raiz)
        return [], [], raiz

    maestro_csv = cargar_maestro_cifrado(config_iv.get("maestro_cifrado"))
    maestro_bd = _cargar_maestro_desde_bd(bd_real)
    if not maestro_csv:
        maestro = maestro_bd
    elif maestro_bd and not any(
            str(m.get("token", "") or "") in bd_real for m in maestro_csv):
        log.warning("El maestro cifrado no coincide con la BD real (datos tokenizados); "
                    "se usa la BD Etapa Productiva como maestro.")
        maestro = maestro_bd
    else:
        maestro = _enriquecer_maestro_con_bd(maestro_csv, bd_real)
        tokens_maestro = {str(m.get("token", "") or "") for m in maestro}
        maestro.extend(r for r in maestro_bd if r["token"] not in tokens_maestro)

    modalidad_maestro = str(config_iv.get("modalidad_maestro", "VIRTUAL") or "").strip()
    if modalidad_maestro:
        antes = len(maestro)
        maestro = _filtrar_maestro_por_modalidad(maestro, bd_real, modalidad_maestro)
        if len(maestro) != antes:
            log.info("Maestro limitado a modalidad %s: %d de %d aprendices.",
                     modalidad_maestro, len(maestro), antes)

    maestro_por_token = {m["token"]: m for m in maestro if m.get("token")}

    extensiones = config.get("ingesta", {}).get("extensiones_validas")
    virtuales = descubrir_estructura(raiz, config_iv, extensiones=extensiones)

    incr_cfg = config.get("incremental", {})
    incremental = EscaneoIncremental(
        incr_cfg.get("estado", "data/estado_escaneo.json"),
        metodo=incr_cfg.get("metodo", "mtime_size"),
        log_rutinario=incr_cfg.get("log_rutinario"),
    )
    incremental_activo = bool(incr_cfg.get("activo", True))
    permitir_reuso = incremental_activo and not args.fuerza

    fecha_auditoria = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    filas: list[dict] = []
    detalle: list[dict] = []
    tokens_vistos: set[str] = set()
    reutilizados = 0

    for vexp in virtuales:
        huella = incremental.huella(vexp.archivos, base=vexp.ruta)
        if permitir_reuso:
            fila_cache = incremental.consultar(vexp.clave, huella)
            if fila_cache is not None:
                fila_cache["FECHA_AUDITORIA"] = fecha_auditoria
                token_cache = str(fila_cache.get("NUMERO_DOCUMENTO", "") or "")
                if token_cache:
                    tokens_vistos.add(token_cache)
                if not _coincide_solo_aprendiz(fila_cache, args.solo_aprendiz):
                    incremental.registrar_log_rutinario(vexp.clave, "REUTILIZADO", "sin cambios")
                    continue
                filas.append(fila_cache)
                reutilizados += 1
                incremental.registrar_log_rutinario(vexp.clave, "REUTILIZADO", "sin cambios")
                continue

        fila, detalle_exp, token = procesar_expediente_virtual(
            vexp, config, maestro_por_token, maestro, bd_real,
            analizar_firmas=not args.sin_firmas,
        )

        # Carpeta no estandar que referencia a un aprendiz ya procesado
        if token and token in tokens_vistos:
            fila["MOTIVO_ESTADO"] = "CARPETA_DUPLICADA"
            nota = ("Carpeta no estándar que referencia a un aprendiz ya auditado; "
                    "verificar ubicación de los documentos.")
            fila["OBSERVACIONES_COORDINADOR"] = nota + (
                " | " + fila["OBSERVACIONES_COORDINADOR"]
                if fila["OBSERVACIONES_COORDINADOR"] else ""
            )

        if token:
            tokens_vistos.add(token)

        if incremental_activo:
            incremental.registrar(vexp.clave, huella, fila)
            incremental.registrar_log_rutinario(vexp.clave, "PROCESADO", fila["ESTADO_AUDITORIA"])
            if incremental.procesados() % 5 == 0:
                incremental.guardar()  # persistencia periodica (corridas retomables)

        if not _coincide_solo_aprendiz(fila, args.solo_aprendiz):
            log.info("[%s] Omitido por filtro --solo-aprendiz.", vexp.clave)
            continue

        filas.append(fila)
        detalle.append(detalle_exp)

    # Aprendices del maestro sin carpeta de evidencias en OneDrive
    if config_iv.get("incluir_sin_carpeta", True):
        bitacoras_requeridas = int(config.get("reglas", {}).get("bitacoras_requeridas", 6))
        sin_carpeta = 0
        for registro in maestro:
            token = registro.get("token")
            if token and token not in tokens_vistos:
                fila_sin_carpeta = construir_fila_sin_evidencias(
                    registro, fecha_auditoria, bitacoras_requeridas=bitacoras_requeridas
                )
                if not _coincide_solo_aprendiz(fila_sin_carpeta, args.solo_aprendiz):
                    continue
                filas.append(fila_sin_carpeta)
                sin_carpeta += 1
        if sin_carpeta:
            log.info("Aprendices activos sin carpeta de evidencias: %d.", sin_carpeta)

    incremental.guardar()
    log.info("Titulada Virtual: %d expedientes escaneados (%d reutilizados), %d filas totales.",
             len(virtuales), reutilizados, len(filas))
    return filas, detalle, raiz, reutilizados


# ---------------------------------------------------------------------------
# Flujo principal
# ---------------------------------------------------------------------------
def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="auditoria_astin",
        description="Sistema Automatizado de Auditoria Documental de Etapa Productiva (SENA Centro ASTIN).",
    )
    parser.add_argument("--config", default="config.json",
                        help="Ruta del archivo config.json (defecto: config.json).")
    parser.add_argument("--carpeta", default=None,
                        help="Sobrescribe rutas.origen_datos / ingesta_virtual.raiz.")
    parser.add_argument("--modalidad", choices=["subcarpetas", "plano", "titulada_virtual"],
                        default=None,
                        help="Sobrescribe ingesta.modalidad de config.json.")
    parser.add_argument("--solo-aprendiz", default=None,
                        help="Filtra por NUMERO_DOCUMENTO del aprendiz.")
    parser.add_argument("--sin-firmas", action="store_true",
                        help="Omite el analisis de firmas (barrido rapido).")
    parser.add_argument("--fuerza", action="store_true",
                        help="Ignora la cache de idempotencia y re-analiza todo.")
    parser.add_argument("--verbose", action="store_true", help="Logs en modo DEBUG.")
    parser.add_argument("--version", action="version", version="1.0.0")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = construir_parser().parse_args(argv)

    try:
        config = cargar_config(args.config)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    configurar_logging(config["rutas"]["carpeta_logs"], args.verbose)
    log.info("Inicio de auditoria (config=%s)", args.config)

    rutas = config["rutas"]
    if args.modalidad:
        config["ingesta"]["modalidad"] = args.modalidad
    modalidad = config["ingesta"].get("modalidad", "subcarpetas")

    
    config_pbi = config.get("pbi", {})
    

    # 1. BD Etapa Productiva (datos reales, uso interno)
    bd = cargar_base_datos(rutas.get("base_datos_aprendices"), config.get("bd", {}))

    filas: list[dict] = []
    detalle_global: dict = {"generado": datetime.now().isoformat(), "origen": "", "expedientes": []}
    reutilizados = 0
    idempotente = bool(config["ingesta"].get("idempotente", True))
    cache: dict = cargar_cache(rutas["cache_estado"]) if idempotente else {}

    # ---------------------------------------------------------------- ingesta
    if modalidad == "titulada_virtual":
        filas, detalle_virtual, raiz_virtual, reutilizados = _ejecutar_titulada_virtual(
            config, args, bd
        )
        detalle_global = {
            "generado": datetime.now().isoformat(),
            "origen": str(raiz_virtual),
            "expedientes": detalle_virtual,
        }
    else:
        origen = Path(args.carpeta) if args.carpeta else (
            Path(rutas["origen_datos"]) if rutas.get("origen_datos") else None)
        if origen is None:
            log.error("No hay directorio origen. Definalo en config.json o use --carpeta.")
            return 2
        detalle_global["origen"] = str(origen)

        # 2. Descubrimiento de expedientes
        expedientes = descubrir_expedientes(origen, config["ingesta"])
        if not expedientes:
            log.warning("No se encontraron expedientes con archivos validos en: %s", origen)
        else:
            log.info("Expedientes descubiertos: %d", len(expedientes))

        # 3. Procesamiento con cache de idempotencia
        for nombre, archivos in expedientes.items():
            hash_actual = _hash_expediente(archivos)
            entrada_cache = cache.get(nombre) if idempotente else None

            if (entrada_cache and entrada_cache.get("hash") == hash_actual
                    and not args.fuerza):
                fila_cache = dict(entrada_cache.get("fila", {}))
                fila_cache["FECHA_AUDITORIA"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                fila_cache["CARPETA_EXPEDIENTE"] = nombre
                if not _coincide_solo_aprendiz(fila_cache, args.solo_aprendiz):
                    log.info("[%s] Omitido por filtro --solo-aprendiz (cache).", nombre)
                    continue
                filas.append(fila_cache)
                reutilizados += 1
                log.info("[%s] Sin cambios: se reutiliza resultado previo (idempotencia).", nombre)
                continue

            resultado = procesar_expediente(nombre, archivos, config, bd,
                                            analizar_firmas=not args.sin_firmas)
            fila = resultado["fila"]

            if not _coincide_solo_aprendiz(fila, args.solo_aprendiz):
                log.info("[%s] Omitido por filtro --solo-aprendiz.", nombre)
                continue

            filas.append(fila)
            detalle_global["expedientes"].append(resultado["detalle"])
            if idempotente:
                cache[nombre] = {"hash": hash_actual, "fila": fila,
                                 "ts": datetime.now().isoformat()}

    # --------------------------------------------------------------- reportes
    if filas:
        escribir_csv(filas, rutas["salida_csv"])
        escribir_json_detallado(detalle_global, rutas["salida_json"])
        generar_informe_markdown(filas, rutas["salida_informe_md"],
                                 origen=detalle_global["origen"])
        imprimir_resumen_consola(filas)
    else:
        log.warning("No se generaron filas; no se escribio el CSV.")

    # 5. Exportacion de integracion con el tablero Power BI (datos reales)
    if config_pbi.get("activo") and filas and config_pbi.get("ruta_salida"):
        escribir_csv_powerbi(
            filas,
            config_pbi["ruta_salida"],
            bitacoras_requeridas=int(config.get("reglas", {}).get("bitacoras_requeridas", 6)),
        )
    elif config_pbi.get("activo") and not filas:
        log.warning("Exportacion PBI omitida: no hay filas de auditoria.")

    # 6. Dashboard web estatico (GitHub Pages, misma raiz publicada)
    config_dash = config.get("dashboard_web", {})
    if config_dash.get("activo") and filas:
        dataset = construir_dataset(
            filas,
            titulo=config_dash.get("titulo", ""),
            subtitulo=config_dash.get("subtitulo", ""),
            fuente=config_dash.get("fuente", ""),
            bitacoras_requeridas=int(config.get("reglas", {}).get("bitacoras_requeridas", 6)),
        )
        generar_sitio(dataset, config_dash.get("dist", "."),
                      plantillas_dir=config_dash.get("plantillas"))

    if idempotente:
        guardar_cache(rutas["cache_estado"], cache)

    log.info("Auditoria finalizada. Expedientes procesados: %d (reutilizados: %d).",
             len(filas), reutilizados)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
