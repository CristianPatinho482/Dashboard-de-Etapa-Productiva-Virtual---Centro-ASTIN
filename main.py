"""Script principal de orquestacion e ingesta masiva (Agent-Architect).

Flujo:
1. Carga config.json (sin rutas hardcodeadas).
2. Descubre expedientes (jerarquia Programa -> Ficha -> Aprendiz, subcarpetas
   o archivos planos).
3. Por cada expediente: clasifica archivos por contenido, detecta firmas,
   evalua reglas de negocio y genera la fila del dataset.
4. Emite revision_auditoria.csv + auditoria_detallada.json + informe Markdown.

La identidad del aprendiz (documento y nombre) se obtiene exclusivamente de la
carpeta del expediente y del contenido de sus documentos. El sistema NO usa
base de datos externa ni maestro cifrado.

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

from src.auditor_engine import Expediente, evaluar_expediente
from src.classifier import clasificar_archivo
from src.config_loader import cargar_config
from src.incremental_scanner import EscaneoIncremental
from src.reporter import (
    escribir_csv,
    escribir_csv_powerbi,
    escribir_json_detallado,
    generar_informe_markdown,
    imprimir_resumen_consola,
)
from src.signature_detector import detectar_firmas_formato
from src.virtual_ingestor import descubrir_estructura, normalizar
from src.web_dashboard_generator import construir_dataset, generar_sitio

log = logging.getLogger("astin.main")

MOTIVO_SIN_DOCUMENTO = "SIN_DOCUMENTO"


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
# Identidad desde la carpeta y los documentos (sin base de datos externa)
# ---------------------------------------------------------------------------
def _tokens_nombre(nombre: str) -> list[str]:
    """Tokens alfabeticos (normalizados) de un nombre de carpeta o de persona."""
    return [t for t in normalizar(nombre).split() if not t.isdigit() and len(t) > 1]


def _nombre_desde_carpeta(nombre_carpeta: str) -> str:
    """Nombre visible del aprendiz deducido del nombre de su carpeta.

    Ejemplos:
        "01. BETO_ENRIQUE_CONDE_CONTAR" -> "BETO ENRIQUE CONDE CONTAR"
        "Aprendiz_Vanesa_Galindo_1012916660" -> "VANESA GALINDO"
    """
    texto = str(nombre_carpeta or "").strip()
    texto = re.sub(r"^\s*\d+\s*[.\-)]\s*", "", texto)
    texto = re.sub(r"[_\-]+", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    tokens = [t for t in texto.split() if not t.isdigit()]
    if len(tokens) > 1 and tokens[0].lower() in {"aprendiz", "aprendiz:"}:
        tokens = tokens[1:]
    return " ".join(tokens).upper()


def _documento_de_carpeta(nombre_carpeta: str) -> Optional[str]:
    """Extrae un numero de documento (6-12 digitos) del nombre de la carpeta."""
    coincidencias = re.findall(r"(?<!\d)(\d{6,12})(?!\d)", str(nombre_carpeta or ""))
    return coincidencias[-1] if coincidencias else None


def _nombre_coincide_carpeta(nombre_carpeta: str, nombre_doc: str) -> bool:
    """True si el nombre de la carpeta coincide con el nombre leido del PDF.

    Evita asignar a un aprendiz el documento de otro cuando la carpeta contiene
    un archivo compartido con varias identificaciones.
    """
    tokens = _tokens_nombre(nombre_carpeta)
    if len(tokens) < 2:
        return True  # sin suficientes datos no se puede validar
    nombre_norm = normalizar(nombre_doc)
    aciertos = sum(1 for token in tokens if token in nombre_norm)
    return aciertos >= 2


def _documentos_consistentes(docs, nombre_carpeta: str) -> list:
    """Documentos cuyo nombre extraido (si existe) es coherente con la carpeta."""
    consistentes = []
    for doc in docs:
        nombre_doc = getattr(doc, "nombre_aprendiz", None) or ""
        if nombre_doc and not _nombre_coincide_carpeta(nombre_carpeta, nombre_doc):
            continue
        consistentes.append(doc)
    return consistentes


def _documento_mayoritario(docs, nombre_carpeta: str) -> Optional[str]:
    """Numero de documento mas frecuente entre los documentos del expediente."""
    conteo: dict[str, int] = {}
    for doc in _documentos_consistentes(docs, nombre_carpeta):
        numero = doc.numero_documento
        if numero:
            conteo[numero] = conteo.get(numero, 0) + 1
    if not conteo:
        return None
    maximo = max(conteo.values())
    ganadores = [numero for numero, veces in conteo.items() if veces == maximo]
    if len(ganadores) == 1:
        return ganadores[0]
    log.warning("Documento ambiguo en '%s': %d candidatos empatados.",
                nombre_carpeta, len(ganadores))
    return None


def _nombre_mayoritario(docs, nombre_carpeta: str) -> str:
    """Nombre completo leido de los PDFs, si coincide con la carpeta."""
    conteo: dict[str, int] = {}
    for doc in docs:
        nombre_doc = getattr(doc, "nombre_aprendiz", None) or ""
        if not nombre_doc:
            continue
        clave = " ".join(nombre_doc.split()).upper()
        conteo[clave] = conteo.get(clave, 0) + 1
    for nombre, _veces in sorted(conteo.items(), key=lambda p: -p[1]):
        if _nombre_coincide_carpeta(nombre_carpeta, nombre):
            return nombre
    return ""


def _identidad_desde_documentos(docs, nombre_carpeta: str) -> tuple[Optional[str], str]:
    """Devuelve (documento, nombre) usando solo la carpeta y los PDFs."""
    documento = _documento_de_carpeta(nombre_carpeta)
    if not documento:
        documento = _documento_mayoritario(docs, nombre_carpeta)
    nombre = _nombre_mayoritario(docs, nombre_carpeta) or _nombre_desde_carpeta(nombre_carpeta)
    return documento, nombre


def _identificar_aprendiz(docs, carpeta: str) -> Optional[str]:
    """Extrae el NUMERO_DOCUMENTO desde la carpeta o los documentos."""
    documento, _nombre = _identidad_desde_documentos(docs, carpeta)
    return documento


def _alternativa_desde_f165(docs) -> Optional[str]:
    """Alternativa de etapa productiva seleccionada en los GFPI-F-165.

    Prioriza el texto leido de las celdas oficiales del Excel (E21:E31 ->
    D23:D31 o H23:I31 -> G23:G31). Si hay varias alternativas distintas entre
    los F165 del expediente, no se asume ninguna.
    """
    alternativas: list[str] = []
    for doc in docs:
        alternativa = str(getattr(doc, "alternativa", None) or "").strip()
        if alternativa:
            alternativas.append(alternativa)
    unicas = list(dict.fromkeys(alternativas))
    if len(unicas) == 1:
        return unicas[0]
    if len(unicas) > 1:
        log.warning("Varias alternativas distintas en los GFPI-F-165 (%s); "
                    "no se asume ninguna.", " | ".join(unicas))
    return None


# ---------------------------------------------------------------------------
# Procesamiento de expedientes (modalidades subcarpetas / plano)
# ---------------------------------------------------------------------------
def procesar_expediente(nombre: str, archivos: list[Path], config: dict,
                        analizar_firmas: bool = True) -> dict:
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

    todos = (expediente.f165 + expediente.f023 + expediente.f147
             + expediente.arl + expediente.carta_empresa + expediente.desconocidos)
    numero_documento, nombre_aprendiz = _identidad_desde_documentos(todos, nombre)
    expediente.numero_documento = numero_documento
    expediente.nombre_aprendiz = nombre_aprendiz
    expediente.alternativa = _alternativa_desde_f165(expediente.f165)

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
def _coincide_solo_aprendiz(fila: dict, objetivo: Optional[str]) -> bool:
    """True si la fila corresponde al documento solicitado (o si no hay filtro).

    El filtro debe aplicarse tambien a las filas reutilizadas desde el cache de
    idempotencia, no solo al procesamiento nuevo.
    """
    if not objetivo:
        return True
    documento = str(fila.get("NUMERO_DOCUMENTO", "") or "").strip()
    return documento == str(objetivo).strip()


def procesar_expediente_virtual(vexp, config: dict,
                                analizar_firmas: bool = True) -> tuple[dict, dict, Optional[str]]:
    """Procesa un expediente virtual usando solo la jerarquia y sus documentos."""
    ingesta = config.get("ingesta", {})
    max_paginas = int(ingesta.get("max_paginas_texto", 2))
    patrones_extra = config.get("clasificacion", {}).get("patrones_extra") or {}
    bonus = int(config.get("clasificacion", {}).get("bonus_codigo_formulario", 15))
    config_firmas = config.get("firmas", {})
    reglas = config.get("reglas", {})

    programa = str(vexp.programa or "").strip().rstrip(". ").strip()
    expediente = Expediente(carpeta=vexp.clave,
                            ficha_formacion=vexp.ficha,
                            programa_formacion=programa)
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

    # Identificacion: documento de la carpeta o de los PDFs; nombre de los PDFs
    # (si coincide con la carpeta) o de la propia carpeta.
    todos = (expediente.f165 + expediente.f023 + expediente.f147
             + expediente.arl + expediente.carta_empresa + expediente.desconocidos)
    documento, nombre = _identidad_desde_documentos(todos, vexp.carpeta)
    if vexp.documento_carpeta:
        documento = vexp.documento_carpeta

    token = documento
    huerfano = not token
    expediente.numero_documento = token or "SIN_IDENTIFICAR"
    expediente.nombre_aprendiz = nombre
    expediente.alternativa = _alternativa_desde_f165(expediente.f165)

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
        fila["MOTIVO_ESTADO"] = MOTIVO_SIN_DOCUMENTO
        nota = ("Expediente sin identificación: no se encontró número de documento "
                "en el nombre de la carpeta ni en el contenido de los PDFs.")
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


def _ejecutar_titulada_virtual(config: dict, args,
                               ) -> tuple[list[dict], list[dict], Path, int]:
    """Escaneo rutinario incremental de la jerarquia Titulada Virtual.

    Returns:
        (filas, detalle_expedientes, raiz, reutilizados)
    """
    config_iv = config.get("ingesta_virtual", {})
    raiz = Path(args.carpeta) if args.carpeta else (
        Path(config_iv.get("raiz")) if config_iv.get("raiz") else None)
    if raiz is None or not raiz.exists():
        log.error("Raiz de Titulada Virtual inexistente: %s", raiz)
        return [], [], raiz, 0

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
            vexp, config, analizar_firmas=not args.sin_firmas,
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
    parser.add_argument("--version", action="version", version="2.0.0")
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

    filas: list[dict] = []
    detalle_global: dict = {"generado": datetime.now().isoformat(), "origen": "", "expedientes": []}
    reutilizados = 0
    idempotente = bool(config["ingesta"].get("idempotente", True))
    cache: dict = cargar_cache(rutas["cache_estado"]) if idempotente else {}

    # ---------------------------------------------------------------- ingesta
    if modalidad == "titulada_virtual":
        filas, detalle_virtual, raiz_virtual, reutilizados = _ejecutar_titulada_virtual(
            config, args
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

        # Descubrimiento de expedientes
        expedientes = descubrir_expedientes(origen, config["ingesta"])
        if not expedientes:
            log.warning("No se encontraron expedientes con archivos validos en: %s", origen)
        else:
            log.info("Expedientes descubiertos: %d", len(expedientes))

        # Procesamiento con cache de idempotencia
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

            resultado = procesar_expediente(nombre, archivos, config,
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

    # Exportacion de integracion con el tablero Power BI (datos reales)
    if config_pbi.get("activo") and filas and config_pbi.get("ruta_salida"):
        escribir_csv_powerbi(
            filas,
            config_pbi["ruta_salida"],
            bitacoras_requeridas=int(config.get("reglas", {}).get("bitacoras_requeridas", 6)),
        )
    elif config_pbi.get("activo") and not filas:
        log.warning("Exportacion PBI omitida: no hay filas de auditoria.")

    # Dashboard web estatico (GitHub Pages, misma raiz publicada)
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
