"""Ingesta jerarquica para la modalidad Titulada Virtual.

Navega la estructura de OneDrive:
    [Programa de Formacion] -> [Ficha] -> [Carpeta de Aprendiz] -> Subcarpetas:
        alternativa (o Seleccion) | bitacora (o Bitacoras) | seguimiento (o F-023)

La correspondencia de carpetas es TOLERANTE a variaciones de nombre:
- Prefijos numerados ("0. ALTERNATIVA", "1. BITACORAS", "2. SEGUIMIENTO").
- Acentos y mayusculas ("bitácoras" == "BITACORAS").
- Fichas con formato "2834818 - ADSO", "Ficha 2977697" o solo "2977129".

La carpeta del aprendiz puede no contener el numero de documento; en ese caso la
identificacion se resuelve desde el contenido de los PDFs o, como respaldo,
comparando el nombre de la carpeta con la base de datos real de aprendices.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

log = logging.getLogger("astin.virtual")

REGEX_FICHA = re.compile(r"(\d{6,8})")
REGEX_DOCUMENTO = re.compile(r"(?<!\d)(\d{6,12})(?!\d)")

# Roles de subcarpeta con sus claves textuales de inclusion (normalizadas)
ROLES_POR_DEFECTO: dict[str, list[str]] = {
    "alternativa": ["alternativa", "seleccion"],
    "bitacora": ["bitacora"],
    "seguimiento": ["seguimiento", "planeacion"],
    "proyecto": ["proyecto"],
}

EXCLUIDAS_POR_DEFECTO: list[str] = [
    "base de datos", "bd", "reuniones",
    "cierre etapa lectiva", "juicios evaluativos", "consultorio de proyectos",
    "documentos soporte", "soporte ep",
]


def normalizar(nombre: str) -> str:
    """Normaliza un nombre de carpeta: minusculas, sin acentos, sin simbolos."""
    texto = unicodedata.normalize("NFKD", nombre or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = texto.lower()
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def asignar_rol(nombre_carpeta: str, subcarpetas: Optional[dict[str, list[str]]] = None) -> Optional[str]:
    """Devuelve el rol de una subcarpeta (alternativa/bitacora/seguimiento/proyecto) o None."""
    config = subcarpetas or ROLES_POR_DEFECTO
    nombre_norm = normalizar(nombre_carpeta)
    if not nombre_norm:
        return None
    for rol, claves in config.items():
        for clave in claves:
            clave_norm = normalizar(clave)
            if clave_norm and clave_norm in nombre_norm:
                return rol
    return None


def extraer_ficha(nombre_carpeta: str) -> Optional[str]:
    """Extrae el numero de ficha de nombres como '2834818 - ADSO' o 'Ficha 2977697'."""
    match = REGEX_FICHA.search(nombre_carpeta or "")
    return match.group(1) if match else None


def extraer_documento(nombre_carpeta: str) -> Optional[str]:
    """Extrae un numero de documento (6-12 digitos) del nombre de la carpeta."""
    coincidencias = REGEX_DOCUMENTO.findall(nombre_carpeta or "")
    return coincidencias[-1] if coincidencias else None


def esta_excluida(nombre_carpeta: str, excluidas: Optional[list[str]] = None) -> bool:
    """Indica si la carpeta debe ignorarse (p. ej. 'Base de datos')."""
    nombre_norm = normalizar(nombre_carpeta)
    for patron in (excluidas or EXCLUIDAS_POR_DEFECTO):
        patron_norm = normalizar(patron)
        if patron_norm and patron_norm in nombre_norm:
            return True
    return False


@dataclass
class ExpedienteVirtual:
    """Expediente de un aprendiz dentro de la jerarquia Programa -> Ficha."""

    programa: str
    ficha: str
    carpeta: str                 # nombre de la carpeta del aprendiz
    ruta: Path                   # ruta absoluta de la carpeta del aprendiz
    archivos: list[Path] = field(default_factory=list)          # todos los validos
    subcarpetas: dict[str, list[Path]] = field(default_factory=dict)  # rol -> rutas
    rol_por_archivo: dict[str, str] = field(default_factory=dict)     # str(ruta) -> rol
    documento_carpeta: Optional[str] = None

    @property
    def clave(self) -> str:
        """Clave relativa estable (para incrementalidad)."""
        return f"{normalizar(self.programa)}/{self.ficha}/{normalizar(self.carpeta)}"


def _es_archivo_valido(ruta: Path, extensiones: set[str]) -> bool:
    if ruta.name.startswith("~$"):
        return False
    return ruta.is_file() and ruta.suffix.lower() in extensiones


def descubrir_estructura(raiz: str | Path, config: Optional[dict] = None,
                         extensiones: Optional[list[str]] = None) -> list[ExpedienteVirtual]:
    """Recorre la jerarquia y devuelve los expedientes virtuales descubiertos.

    Args:
        raiz: carpeta raiz de la Coordinacion de Titulada Virtual.
        config: seccion 'ingesta_virtual' de config.json (subcarpetas, exclusiones).
        extensiones: extensiones de archivo validas (defecto PDF, Excel, Word e imagenes).

    Returns:
        Lista ordenada de ExpedienteVirtual.
    """
    config = config or {}
    raiz = Path(raiz)
    extensiones_set = {e.lower() for e in (extensiones or
                                           [".pdf", ".xlsx", ".xlsm", ".docx",
                                            ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"])}
    subcarpetas_cfg = config.get("subcarpetas") or ROLES_POR_DEFECTO
    excluidas = config.get("excluir_carpetas") or EXCLUIDAS_POR_DEFECTO

    expedientes: list[ExpedienteVirtual] = []
    if not raiz.exists():
        log.warning("La raiz de Titulada Virtual no existe: %s", raiz)
        return []

    for programa_dir in sorted(raiz.iterdir()):
        if not programa_dir.is_dir():
            continue
        programa = programa_dir.name

        for ficha_dir in sorted(programa_dir.iterdir()):
            if not ficha_dir.is_dir():
                continue
            ficha = extraer_ficha(ficha_dir.name)
            if not ficha or esta_excluida(ficha_dir.name, excluidas):
                if not ficha:
                    log.debug("Se omite '%s' (sin numero de ficha).", ficha_dir.name)
                continue

            for aprendiz_dir in sorted(ficha_dir.iterdir()):
                if not aprendiz_dir.is_dir() or esta_excluida(aprendiz_dir.name, excluidas):
                    continue

                expediente = ExpedienteVirtual(
                    programa=programa,
                    ficha=ficha,
                    carpeta=aprendiz_dir.name,
                    ruta=aprendiz_dir,
                    documento_carpeta=extraer_documento(aprendiz_dir.name),
                )
                # Archivos validos directos y dentro de subcarpetas conocidas
                for archivo in sorted(aprendiz_dir.rglob("*")):
                    if not _es_archivo_valido(archivo, extensiones_set):
                        continue
                    relativo = archivo.relative_to(aprendiz_dir)
                    rol: Optional[str] = None
                    if len(relativo.parts) >= 2:
                        rol = asignar_rol(relativo.parts[0], subcarpetas_cfg)
                    expediente.archivos.append(archivo)
                    expediente.rol_por_archivo[str(archivo)] = rol or "general"
                    if rol:
                        expediente.subcarpetas.setdefault(rol, []).append(archivo)

                if expediente.archivos:
                    expedientes.append(expediente)
                    log.debug("Expediente: %s / %s / %s (%d archivos)",
                              programa, ficha, aprendiz_dir.name, len(expediente.archivos))

    log.info("Jerarquia Titulada Virtual: %d expedientes descubiertos en %s.",
             len(expedientes), raiz)
    return expedientes


def archivos_por_rol(expediente: ExpedienteVirtual, rol: str) -> list[Path]:
    """Devuelve los archivos del expediente asociados a un rol de subcarpeta."""
    return expediente.subcarpetas.get(rol, [])


def archivos_generales(expediente: ExpedienteVirtual) -> list[Path]:
    """Archivos sin rol de subcarpeta (soportes transversales: ARL, carta empresa...)."""
    return [Path(r) for r, rol in expediente.rol_por_archivo.items()
            if rol in ("general",)]
