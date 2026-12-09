"""Configuracion temporal para validacion a escala (modo lectura, sin tocar produccion).

Todas las salidas se redirigen a la carpeta temporal; la raiz escaneada es la
carpeta REAL de Titulada Virtual (solo lectura) y el maestro cifrado real.
"""

import json
import sys
from pathlib import Path

RAIZ_PROYECTO = Path(r"C:\Users\capatino\Documents\Sistema de auditoria etapa productiva ASTIN")
RAIZ_TEMP = Path(r"C:\Users\capatino\AppData\Local\Temp\opencode\astin_prueba_escala")
RAIZ_REAL = Path(r"C:\Users\capatino\OneDrive - Servicio Nacional de Aprendizaje"
                 r"\Coordinacion Académica - TITULADA VIRTUAL")
MAESTRO_REAL = Path(r"C:\Users\capatino\OneDrive - Servicio Nacional de Aprendizaje"
                    r"\BACKUP DISCO\Mis Documentos\AREA LABORAL\SENA\Contrato 2026 - SENA"
                    r"\Seguimiento Etapa Productiva"
                    r"\BASE DE DATOS ETAPA PRODUCTIVA_cifrado.csv")
LLAVE_REAL = Path(r"C:\Users\capatino\OneDrive - Servicio Nacional de Aprendizaje"
                  r"\BACKUP DISCO\Mis Documentos\AREA LABORAL\SENA\Contrato 2026 - SENA"
                  r"\Seguimiento Etapa Productiva"
                  r"\BASE DE DATOS ETAPA PRODUCTIVA_llave.key")


def main() -> int:
    RAIZ_TEMP.mkdir(parents=True, exist_ok=True)
    config = json.loads((RAIZ_PROYECTO / "config.json").read_text(encoding="utf-8"))

    config["rutas"]["salida_csv"] = str(RAIZ_TEMP / "output" / "revision_auditoria.csv")
    config["rutas"]["salida_json"] = str(RAIZ_TEMP / "output" / "auditoria_detallada.json")
    config["rutas"]["salida_informe_md"] = str(RAIZ_TEMP / "output" / "informe_auditoria.md")
    config["rutas"]["carpeta_logs"] = str(RAIZ_TEMP / "logs")
    config["rutas"]["cache_estado"] = str(RAIZ_TEMP / "output" / "cache_estado.json")

    config["ingesta_virtual"]["raiz"] = str(RAIZ_REAL)
    config["ingesta_virtual"]["maestro_cifrado"] = str(MAESTRO_REAL)

    # DPI reducido para la validacion a escala (el umbral relativo de densidad
    # se conserva; en produccion puede usarse 150).
    config["firmas"]["dpi_render"] = 110

    config["incremental"]["estado"] = str(RAIZ_TEMP / "data" / "estado_escaneo.json")
    config["incremental"]["log_rutinario"] = str(RAIZ_TEMP / "data" / "logs" / "escaneo_rutinario.log")

    config["dashboard_web"]["activo"] = True
    config["dashboard_web"]["dist"] = str(RAIZ_TEMP / "dist")

    config["pbi"]["activo"] = True
    config["pbi"]["ruta_salida"] = str(RAIZ_TEMP / "output" / "revision_auditoria_pbi.csv")
    config["pbi"]["ruta_llave"] = str(LLAVE_REAL)

    # Para la validacion a escala se omiten las firmas de bitacoras (rendimiento);
    # en produccion la regla puede activarse.
    config["reglas"]["requiere_firmas_bitacoras"] = False

    ruta = RAIZ_TEMP / "config_prueba_escala.json"
    ruta.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    print(ruta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
