"""Escaneo incremental / aperiódico de expedientes (control de cambios).

Los aprendices y coordinadores suben archivos de forma aperiódica. Para
optimizar cada corrida, el escáner registra una huella por expediente y solo
reprocesa las carpetas nuevas o modificadas:

- metodo 'mtime_size' (defecto): combina ruta relativa + tamaño + mtime_ns de
  cada archivo; no lee contenido, por lo que no fuerza la descarga de archivos
  OneDrive solo-nube.
- metodo 'sha256': lee el contenido completo (exacto, más costoso).

El estado se persiste en JSON y cada corrida rutinaria queda registrada en
`data/logs/escaneo_rutinario.log`.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

log = logging.getLogger("astin.incremental")


class EscaneoIncremental:
    """Gestiona la deteccion de cambios y la reutilizacion de resultados."""

    # Version del analisis: al cambiarla se invalidan filas de versiones previas
    # (p. ej. identificaciones SIN_IDENTIFICAR generadas antes de una correccion).
    VERSION_ANALISIS = 3

    def __init__(self, ruta_estado: str | Path, metodo: str = "mtime_size",
                 log_rutinario: Optional[str | Path] = None):
        self.ruta_estado = Path(ruta_estado)
        self.metodo = metodo if metodo in ("mtime_size", "sha256") else "mtime_size"
        self.log_rutinario = Path(log_rutinario) if log_rutinario else None
        self.estado: dict = {}
        self._cargar()

    # ------------------------------------------------------------------ estado
    def _cargar(self) -> None:
        try:
            with self.ruta_estado.open("r", encoding="utf-8") as fh:
                self.estado = json.load(fh)
        except (OSError, json.JSONDecodeError):
            self.estado = {}

    def guardar(self) -> None:
        try:
            self.ruta_estado.parent.mkdir(parents=True, exist_ok=True)
            with self.ruta_estado.open("w", encoding="utf-8") as fh:
                json.dump(self.estado, fh, ensure_ascii=False, indent=2, default=str)
        except OSError as exc:  # noqa: BLE001
            log.warning("No se pudo guardar el estado incremental: %s", exc)

    # ---------------------------------------------------------------- huellas
    def huella(self, archivos: list[Path], base: Optional[Path] = None) -> str:
        """Calcula la huella de un conjunto de archivos segun el metodo configurado."""
        digesto = hashlib.sha256()
        for archivo in sorted(archivos, key=lambda p: str(p).lower()):
            try:
                stat = archivo.stat()
            except OSError:
                continue
            relativo = str(archivo.relative_to(base)) if base else archivo.name
            if self.metodo == "sha256":
                try:
                    contenido = archivo.read_bytes()
                except OSError:
                    contenido = b""
                digesto.update(relativo.lower().encode("utf-8"))
                digesto.update(contenido)
            else:
                digesto.update(relativo.lower().encode("utf-8"))
                digesto.update(str(stat.st_size).encode("utf-8"))
                digesto.update(str(stat.st_mtime_ns).encode("utf-8"))
        return digesto.hexdigest()

    # -------------------------------------------------------------- consulta
    def consultar(self, clave: str, huella: str) -> Optional[dict]:
        """Devuelve la fila cacheada si la huella coincide; None si hay que reprocesar."""
        entrada = self.estado.get(clave)
        if (entrada and entrada.get("version") == self.VERSION_ANALISIS
                and entrada.get("huella") == huella and entrada.get("fila")):
            return dict(entrada["fila"])
        return None

    def registrar(self, clave: str, huella: str, fila: dict) -> None:
        self.estado[clave] = {
            "version": self.VERSION_ANALISIS,
            "huella": huella,
            "fila": fila,
            "ts": datetime.now().isoformat(timespec="seconds"),
        }

    def procesados(self) -> int:
        return len(self.estado)

    # ------------------------------------------------------------------- log
    def registrar_log_rutinario(self, clave: str, accion: str, detalle: str = "") -> None:
        """Anexa una entrada al log de escaneo rutinario."""
        if not self.log_rutinario:
            return
        try:
            self.log_rutinario.parent.mkdir(parents=True, exist_ok=True)
            marca = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            linea = f"{marca} | {accion:<10} | {clave} | {detalle}\n"
            with self.log_rutinario.open("a", encoding="utf-8") as fh:
                fh.write(linea)
        except OSError as exc:  # noqa: BLE001
            log.warning("No se pudo escribir el log rutinario: %s", exc)
