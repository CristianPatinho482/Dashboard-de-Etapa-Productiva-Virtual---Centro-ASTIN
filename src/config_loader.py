"""Cargador de configuracion del sistema.

Lee config.json y aplica valores por defecto seguros para cualquier campo ausente,
de modo que el sistema nunca falle por una configuracion incompleta. Ninguna ruta
se hardcodea en el codigo: todo entra por este modulo.
"""

from __future__ import annotations

import json
import logging
from copy import deepcopy
from pathlib import Path

log = logging.getLogger("astin.config")

# Valores por defecto (alineados con MEMORY.md)
CONFIG_DEFAULT: dict = {
    "rutas": {
        "origen_datos": None,
        "base_datos_aprendices": None,
        "salida_csv": "output/revision_auditoria.csv",
        "salida_json": "output/auditoria_detallada.json",
        "salida_informe_md": "output/informe_auditoria.md",
        "carpeta_logs": "logs",
        "cache_estado": "output/cache_estado.json",
        "carpeta_temporal": None,
    },
    "ingesta": {
        "modalidad": "subcarpetas",
        "excluir_carpetas": ["SENA_Agente_ASTIN", "logs", "output", ".git"],
        "excluir_archivos": ["*cifrado*", "BASE DE DATOS*"],
        "extensiones_validas": [".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"],
        "max_paginas_texto": 2,
        "idempotente": True,
    },
    "clasificacion": {
        "patrones_extra": {},
        "bonus_codigo_formulario": 15,
    },
    "firmas": {
        "dpi_render": 150,
        "umbral_densidad": 0.035,
        "umbral_intensidad_pixel": 230,
        "ignorar_lineas_rectas": True,
        "buscar_arriba_del_ancla": True,
        "buscar_abajo_del_ancla": False,
        "zonas": {},
    },
    "reglas": {
        "bitacoras_requeridas": 6,
        "arl_no_aplica_proyecto_productivo": True,
        "requiere_firma_aprendiz_f023": True,
        "requiere_firma_instructor_f023": True,
        "requiere_firma_empresa_f023": True,
        "requiere_visto_bueno_f165": True,
        "requiere_firmas_bitacoras": True,
        "requiere_carta_empresa": True,
    },
    "bd": {
        "hoja": None,
        "columnas": {},
    },
    "ingesta_virtual": {
        "raiz": None,
        "maestro_cifrado": None,
        "subcarpetas": {},
        "excluir_carpetas": ["base de datos", "bd", "reuniones"],
        "incluir_sin_carpeta": True,
    },
    "incremental": {
        "activo": True,
        "metodo": "mtime_size",
        "estado": "data/estado_escaneo.json",
        "log_rutinario": "data/logs/escaneo_rutinario.log",
    },
    "dashboard_web": {
        "activo": False,
        "dist": "dist",
        "titulo": "Auditoría Documental de Etapa Productiva",
        "subtitulo": "ETAPA PRODUCTIVA  |  CENTRO ASTIN · SENA",
        "fuente": "",
        "plantillas": None,
    },
    "pbi": {
        "activo": False,
        "ruta_salida": None,
        "ruta_llave": None,
        "permitir_identificacion_real_sin_llave": False,
    },
}


def _fusionar(por_defecto: dict, actual: dict) -> dict:
    """Fusiona dos diccionarios de forma recursiva. `actual` gana sobre `por_defecto`."""
    resultado = deepcopy(por_defecto)
    for clave, valor in (actual or {}).items():
        if clave in resultado and isinstance(resultado[clave], dict) and isinstance(valor, dict):
            resultado[clave] = _fusionar(resultado[clave], valor)
        else:
            resultado[clave] = valor
    return resultado


def cargar_config(ruta: str | Path) -> dict:
    """Carga config.json desde `ruta` y lo fusiona con los valores por defecto.

    Raises:
        FileNotFoundError: si el archivo no existe.
    """
    ruta = Path(ruta)
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontro el archivo de configuracion: {ruta}")

    with ruta.open("r", encoding="utf-8-sig") as fh:
        contenido = json.load(fh)

    config = _fusionar(CONFIG_DEFAULT, contenido)

    # Resolver rutas relativas contra el directorio raiz del proyecto
    raiz = ruta.parent
    for clave in ("salida_csv", "salida_json", "salida_informe_md", "carpeta_logs", "cache_estado", "carpeta_temporal"):
        valor = config["rutas"].get(clave)
        if valor:
            config["rutas"][clave] = str(raiz / valor)
    for clave in ("estado", "log_rutinario"):
        valor = config["incremental"].get(clave)
        if valor:
            config["incremental"][clave] = str(raiz / valor)
    for clave in ("dist", "plantillas"):
        valor = config["dashboard_web"].get(clave)
        if valor:
            config["dashboard_web"][clave] = str(raiz / valor)
    for clave in ("ruta_salida", "ruta_llave"):
        valor = config["pbi"].get(clave)
        if valor:
            config["pbi"][clave] = str(raiz / valor)

    if not config["rutas"].get("origen_datos"):
        log.warning("config.json no define 'rutas.origen_datos'. Use --carpeta para indicar el origen de datos.")
    return config
