"""Prueba de integracion de punta a punta (orquestacion main.py).

Construye un arbol de expedientes sintetico y ejecuta main.main() con un
config temporal. NO se usa base de datos externa: la identidad del aprendiz
(documento y nombre) se obtiene de la carpeta y del contenido de los PDFs.

Valida:
- Ingesta por subcarpetas y por jerarquia Titulada Virtual.
- Clasificacion por contenido con nombres aleatorios.
- Identificacion sin BD (carpeta + PDFs).
- Deteccion de firmas y reglas de negocio (estado AL_DIA).
- Generacion de revision_auditoria.csv y cache de idempotencia.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from main import main

# Ruta del config real del proyecto (para probar la configuracion de produccion)
CONFIG_PROYECTO = Path(__file__).resolve().parents[1] / "config.json"


def _crear_expediente_completo(carpeta: Path) -> None:
    """Expediente sintetico completo: F165 firmado, F023 con 3 firmas,
    ARL previa al inicio, carta empresa y 6 bitacoras."""
    from tests.conftest import (
        crear_arl,
        crear_carta_empresa,
        crear_f023,
        crear_f147,
        crear_f165,
    )

    carpeta.mkdir(parents=True, exist_ok=True)
    crear_f165(carpeta / "scan_001.pdf", firma_aval=True, firma_aprendiz=True, visto_bueno=True)
    crear_f023(carpeta / "documento_juan.pdf",
               firmas={"aprendiz": True, "instructor": True, "coformador": True})
    crear_arl(carpeta / "foto_celular.pdf", fecha_afiliacion="05/05/2026")
    crear_carta_empresa(carpeta / "final_empresa.pdf")
    for numero in range(1, 7):  # 6 bitacoras mensuales
        crear_f147(carpeta / f"evidencia_{numero}.pdf", numero)


def _config_prueba(tmp_path: Path) -> Path:
    config = json.loads(CONFIG_PROYECTO.read_text(encoding="utf-8"))
    config["rutas"]["origen_datos"] = str(tmp_path / "expedientes")
    config["rutas"]["salida_csv"] = str(tmp_path / "output" / "revision_auditoria.csv")
    config["rutas"]["salida_json"] = str(tmp_path / "output" / "auditoria_detallada.json")
    config["rutas"]["salida_informe_md"] = str(tmp_path / "output" / "informe_auditoria.md")
    config["rutas"]["carpeta_logs"] = str(tmp_path / "logs")
    config["rutas"]["cache_estado"] = str(tmp_path / "output" / "cache_estado.json")
    config["ingesta"]["modalidad"] = "subcarpetas"
    config["firmas"]["dpi_render"] = 72  # acelerar la prueba
    config["reglas"]["requiere_firmas_bitacoras"] = False  # evitar 12 renders extra
    # Aislar el dashboard: las pruebas nunca deben escribir en la raiz publicada
    config["dashboard_web"] = {
        "activo": True,
        "dist": str(tmp_path / "dist"),
        "titulo": "Auditoría EP (prueba)",
        "subtitulo": "Prueba",
        "fuente": "Prueba",
        "plantillas": None,
    }
    # Exportacion PBI de prueba: identificacion real (sin tokenizar)
    config["pbi"] = {
        "activo": True,
        "ruta_salida": str(tmp_path / "output" / "revision_auditoria_pbi.csv"),
    }
    ruta = tmp_path / "config_prueba.json"
    ruta.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return ruta


@pytest.fixture
def entorno_integracion(tmp_path):
    carpeta_aprendiz = tmp_path / "expedientes" / "Aprendiz_Vanesa_Galindo_1012916660"
    _crear_expediente_completo(carpeta_aprendiz)
    config = _config_prueba(tmp_path)
    return tmp_path, config


def test_ejecucion_completa_estado_al_dia(entorno_integracion):
    tmp_path, config = entorno_integracion
    codigo = main(["--config", str(config), "--fuerza"])
    assert codigo == 0

    csv_ruta = tmp_path / "output" / "revision_auditoria.csv"
    assert csv_ruta.exists()
    marco = pd.read_csv(csv_ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(marco) == 1

    fila = marco.iloc[0]
    assert fila["NUMERO_DOCUMENTO"] == "1012916660"
    assert fila["NOMBRE_APRENDIZ"] == "VANESA GALINDO GONZALEZ"  # tomado de los PDFs
    assert fila["FICHA_FORMACION"] == ""  # la modalidad subcarpetas no tiene jerarquia
    assert fila["ESTADO_AUDITORIA"] == "AL_DIA"
    assert fila["F165_EXISTE"] == "TRUE" and fila["F165_FIRMADO"] == "TRUE"
    assert fila["F023_FIRMA_APRENDIZ"] == "TRUE"
    assert fila["F023_FIRMA_INSTRUCTOR"] == "TRUE"
    assert fila["F023_FIRMA_EMPRESA"] == "TRUE"
    assert int(fila["BITACORAS_ENCONTRADAS"]) == 6
    assert fila["BITACORAS_COMPLETAS"] == "TRUE"
    assert fila["ARL_VALIDA"] == "TRUE"  # ARL 05/05/2026 <= inicio 08/05/2026
    assert fila["ARL_NO_APLICA"] == "FALSE"  # sin dato de alternativa: ARL obligatoria
    assert fila["CARTA_EMPRESA_EXISTE"] == "TRUE"
    assert "Listo para certificación" in fila["OBSERVACIONES_COORDINADOR"]

    # Reportes secundarios
    assert (tmp_path / "output" / "auditoria_detallada.json").exists()
    assert (tmp_path / "output" / "informe_auditoria.md").exists()

    # Integracion Power BI: CSV con el contrato de columnas del modelo
    pbi_csv = tmp_path / "output" / "revision_auditoria_pbi.csv"
    assert pbi_csv.exists()
    marco_pbi = pd.read_csv(pbi_csv, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(marco_pbi) == 1
    fila_pbi = marco_pbi.iloc[0]
    assert fila_pbi["NUMERO_IDENTIFICACION"] == "1012916660"  # dato real, sin tokenizar
    assert fila_pbi["ESTADO_GLOBAL"] == "AL_DIA"
    assert fila_pbi["BITACORAS_CARGADAS"] == "6"
    assert fila_pbi["BITACORAS_FALTANTES"] == "0"
    assert fila_pbi["FIRMA_INSTRUCTOR_F023"] == "TRUE"
    assert fila_pbi["FIRMA_F023_COMPLETA"] == "TRUE"
    assert fila_pbi["ARL_VALIDA"] == "TRUE"
    assert "1012916660" in pbi_csv.read_text(encoding="utf-8-sig")


def test_idempotencia_reutiliza_cache(entorno_integracion):
    tmp_path, config = entorno_integracion
    assert main(["--config", str(config), "--fuerza"]) == 0

    cache_ruta = tmp_path / "output" / "cache_estado.json"
    assert cache_ruta.exists()
    cache_primera = json.loads(cache_ruta.read_text(encoding="utf-8"))
    ts_primera = cache_primera["Aprendiz_Vanesa_Galindo_1012916660"]["ts"]

    # Segunda ejecucion SIN --fuerza: debe reutilizar el cache (misma ts)
    assert main(["--config", str(config)]) == 0
    cache_segunda = json.loads(cache_ruta.read_text(encoding="utf-8"))
    ts_segunda = cache_segunda["Aprendiz_Vanesa_Galindo_1012916660"]["ts"]
    assert ts_segunda == ts_primera

    csv_ruta = tmp_path / "output" / "revision_auditoria.csv"
    assert csv_ruta.exists()


def test_filtro_solo_aprendiz(entorno_integracion):
    tmp_path, config = entorno_integracion
    codigo = main(["--config", str(config), "--fuerza", "--solo-aprendiz", "999999999"])
    assert codigo == 0
    csv_ruta = tmp_path / "output" / "revision_auditoria.csv"
    assert not csv_ruta.exists()  # sin filas => no se escribe CSV


def test_filtro_solo_aprendiz_aplica_a_filas_cacheadas(entorno_integracion):
    """Regresion: una segunda corrida con cache debe seguir filtrando la salida."""
    from tests.conftest import crear_pdf_generico

    tmp_path, config = entorno_integracion
    otra = tmp_path / "expedientes" / "Gestion_de_redes_1077665544"
    otra.mkdir(parents=True)
    crear_pdf_generico(otra / "ficha.pdf", [
        "Número de documento: 1077665544",
        "Nombre completo: Gestión de Redes",
    ])

    # Primera corrida: procesa y cachea ambos expedientes
    assert main(["--config", str(config), "--fuerza"]) == 0
    csv_ruta = tmp_path / "output" / "revision_auditoria.csv"
    primera = pd.read_csv(csv_ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert set(primera["NUMERO_DOCUMENTO"]) == {"1012916660", "1077665544"}

    # Segunda corrida SIN --fuerza: ambos vienen de cache, pero solo pasa el filtrado
    assert main(["--config", str(config), "--solo-aprendiz", "1012916660"]) == 0
    filtrada = pd.read_csv(csv_ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(filtrada) == 1
    assert filtrada.iloc[0]["NUMERO_DOCUMENTO"] == "1012916660"
    assert filtrada.iloc[0]["NOMBRE_APRENDIZ"] == "VANESA GALINDO GONZALEZ"


def test_config_inexistente_devuelve_codigo_2(tmp_path):
    codigo = main(["--config", str(tmp_path / "no_existe.json")])
    assert codigo == 2


def test_nombre_desde_carpeta_limpia_numeracion_y_documento():
    from main import _nombre_desde_carpeta

    assert _nombre_desde_carpeta("01. VANESA_GALINDO") == "VANESA GALINDO"
    assert _nombre_desde_carpeta("Aprendiz_Vanesa_Galindo_1012916660") == "VANESA GALINDO"
    assert _nombre_desde_carpeta("02. JUAN_PEREZ") == "JUAN PEREZ"
    assert _nombre_desde_carpeta("Beto Enrique Conde Contar") == "BETO ENRIQUE CONDE CONTAR"


def test_proyecto_sin_dependencia_de_base_datos_externa():
    """El proyecto no debe cargar ni configurar la BD externa ni el maestro cifrado."""
    import main as modulo_main

    config = json.loads(CONFIG_PROYECTO.read_text(encoding="utf-8"))
    assert "base_datos_aprendices" not in config["rutas"]
    assert "bd" not in config
    assert "maestro_cifrado" not in config["ingesta_virtual"]
    assert "modalidad_maestro" not in config["ingesta_virtual"]
    assert "incluir_sin_carpeta" not in config["ingesta_virtual"]
    assert "ruta_llave" not in config["pbi"]
    assert not hasattr(modulo_main, "cargar_base_datos")
    assert not hasattr(modulo_main, "cargar_maestro_cifrado")
    texto = CONFIG_PROYECTO.read_text(encoding="utf-8")
    assert "BASE DE DATOS ETAPA PRODUCTIVA" not in texto


# ---------------------------------------------------------------------------
# Integracion modalidad Titulada Virtual (jerarquia Programa -> Ficha -> Aprendiz)
# ---------------------------------------------------------------------------
def _crear_arbol_titulada_virtual(carpeta: Path) -> None:
    from tests.conftest import (
        crear_arl, crear_carta_empresa, crear_f023, crear_f147, crear_f165,
        crear_pdf_generico,
    )

    # 1. Expediente completo: documento y nombre se leen de los PDFs.
    aprendiz = (carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO"
                / "01. VANESA_GALINDO")
    (aprendiz / "0. ALTERNATIVA").mkdir(parents=True)
    (aprendiz / "1. BITACORAS").mkdir(parents=True)
    (aprendiz / "2. SEGUIMIENTO").mkdir(parents=True)

    crear_f165(aprendiz / "0. ALTERNATIVA" / "scan_001.pdf",
               firma_aval=True, firma_aprendiz=True, visto_bueno=True)
    crear_f023(aprendiz / "2. SEGUIMIENTO" / "doc_juan.pdf",
               firmas={"aprendiz": True, "instructor": True, "coformador": True})
    crear_arl(aprendiz / "foto_arl.pdf", fecha_afiliacion="05/05/2026")
    crear_carta_empresa(aprendiz / "carta_final.pdf")
    for numero in range(1, 7):  # 6 bitacoras mensuales
        crear_f147(aprendiz / "1. BITACORAS" / f"evidencia_{numero}.pdf", numero)

    # 2. Carpeta sin documento en el nombre: se identifica por el PDF.
    juan = (carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO"
            / "02. JUAN_PEREZ")
    juan.mkdir(parents=True)
    crear_pdf_generico(juan / "hoja_suelta.pdf", [
        "Número de documento: 777777777777",
        "Nombre completo: Juan Perez",
    ])

    # 3. Carpeta con documento en el nombre: prevalece sobre el PDF sin datos.
    ana = (carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO"
           / "03. ANA_LOPEZ_111111111111")
    ana.mkdir(parents=True)
    crear_pdf_generico(ana / "apunte.pdf", ["Documento sin datos de identificación"])

    # 4. Carpeta huerfana: sin documento en carpeta ni PDFs.
    huerfano = (carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO"
                / "04. ORFANO_TEST")
    huerfano.mkdir(parents=True)
    crear_pdf_generico(huerfano / "apunte.pdf", ["Notas personales"])

    # 5. Carpeta administrativa: debe EXCLUIRSE
    admin = (carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO"
             / "cierre etapa lectiva")
    admin.mkdir(parents=True)
    crear_pdf_generico(admin / "acta.pdf", ["Acta de seguimiento"])


def _config_prueba_virtual(tmp_path: Path) -> Path:
    config = json.loads(CONFIG_PROYECTO.read_text(encoding="utf-8"))
    config["rutas"]["salida_csv"] = str(tmp_path / "output" / "revision_auditoria.csv")
    config["rutas"]["salida_json"] = str(tmp_path / "output" / "auditoria_detallada.json")
    config["rutas"]["salida_informe_md"] = str(tmp_path / "output" / "informe_auditoria.md")
    config["rutas"]["carpeta_logs"] = str(tmp_path / "logs")
    config["rutas"]["cache_estado"] = str(tmp_path / "output" / "cache_estado.json")
    config["firmas"]["dpi_render"] = 72
    config["reglas"]["requiere_firmas_bitacoras"] = False

    config["ingesta_virtual"] = {
        "raiz": str(tmp_path / "arbol"),
        "subcarpetas": {"alternativa": ["alternativa", "seleccion"],
                        "bitacora": ["bitacora"], "seguimiento": ["seguimiento"],
                        "proyecto": ["proyecto"]},
        "excluir_carpetas": ["base de datos", "cierre etapa lectiva"],
    }
    config["incremental"] = {
        "activo": True, "metodo": "mtime_size",
        "estado": str(tmp_path / "data" / "estado_escaneo.json"),
        "log_rutinario": str(tmp_path / "data" / "logs" / "escaneo_rutinario.log"),
    }
    config["dashboard_web"] = {
        "activo": True,
        "dist": str(tmp_path / "dist"),
        "titulo": "Auditoría EP (prueba)",
        "subtitulo": "Prueba Titulada Virtual",
        "fuente": "Prueba",
        "plantillas": None,
    }
    config["pbi"] = {
        "activo": True,
        "ruta_salida": str(tmp_path / "output" / "revision_auditoria_pbi.csv"),
    }
    ruta = tmp_path / "config_virtual.json"
    ruta.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return ruta


@pytest.fixture
def entorno_virtual(tmp_path):
    _crear_arbol_titulada_virtual(tmp_path / "arbol")
    config = _config_prueba_virtual(tmp_path)
    return tmp_path, config


def test_titulada_virtual_identifica_desde_carpeta_y_pdf(entorno_virtual):
    tmp_path, config = entorno_virtual
    codigo = main(["--config", str(config), "--modalidad", "titulada_virtual", "--fuerza"])
    assert codigo == 0

    marco = pd.read_csv(tmp_path / "output" / "revision_auditoria.csv",
                        encoding="utf-8-sig", dtype=str, keep_default_na=False)
    # 1 completo + 1 identificado por PDF + 1 identificado por carpeta + 1 huerfano
    assert len(marco) == 4

    al_dia = marco[marco["NUMERO_DOCUMENTO"] == "1012916660"].iloc[0]
    assert al_dia["ESTADO_AUDITORIA"] == "AL_DIA"
    assert al_dia["NOMBRE_APRENDIZ"] == "VANESA GALINDO GONZALEZ"
    assert al_dia["PROGRAMA_FORMACION"] == "ANALISIS Y DESARROLLO DE SOFTWARE"
    assert al_dia["FICHA_FORMACION"] == "2834818"
    assert al_dia["BITACORAS_ENCONTRADAS"] == "6"
    assert al_dia["F023_FIRMA_INSTRUCTOR"] == "TRUE"

    juan = marco[marco["NUMERO_DOCUMENTO"] == "777777777777"].iloc[0]
    assert juan["NOMBRE_APRENDIZ"] == "JUAN PEREZ"  # leido del PDF
    assert juan["FICHA_FORMACION"] == "2834818"

    ana = marco[marco["NUMERO_DOCUMENTO"] == "111111111111"].iloc[0]
    assert ana["NOMBRE_APRENDIZ"] == "ANA LOPEZ"  # deducido de la carpeta
    assert ana["MOTIVO_ESTADO"] != "SIN_DOCUMENTO"

    huerfano = marco[marco["MOTIVO_ESTADO"] == "SIN_DOCUMENTO"].iloc[0]
    assert huerfano["NUMERO_DOCUMENTO"] == "SIN_IDENTIFICAR"
    assert huerfano["NOMBRE_APRENDIZ"] == "ORFANO TEST"
    assert "no se encontró número de documento" in huerfano["OBSERVACIONES_COORDINADOR"]

    # Ya no hay filas "sin carpeta" porque no existe un padron externo.
    assert (marco["MOTIVO_ESTADO"] != "SIN_CARPETA_EVIDENCIAS").all()

    # CSV PBI (identificaciones reales; sin huerfanos)
    pbi = pd.read_csv(tmp_path / "output" / "revision_auditoria_pbi.csv",
                      encoding="utf-8-sig", dtype=str)
    assert len(pbi) == 3
    assert "1012916660" in (tmp_path / "output" / "revision_auditoria_pbi.csv") \
        .read_text(encoding="utf-8-sig")

    # Dashboard web estatico en dist/
    assert (tmp_path / "dist" / "index.html").exists()
    assert (tmp_path / "dist" / "app.js").exists()
    datos = json.loads((tmp_path / "dist" / "data_dashboard.json").read_text(encoding="utf-8"))
    # Publica solo identidades reales; el huerfano se conserva en el CSV.
    assert datos["kpis"]["total_aprendices"] == 3
    assert datos["kpis"]["sin_carpeta"] == 0
    assert datos["kpis"]["al_dia"] == 1
    texto_datos = json.dumps(datos, ensure_ascii=False)
    assert "SIN_IDENTIFICAR" not in texto_datos
    assert "1012916660" in texto_datos  # datos reales en el dashboard interno

    # Estado incremental y log rutinario
    estado = json.loads((tmp_path / "data" / "estado_escaneo.json").read_text(encoding="utf-8"))
    assert len(estado) == 4
    log_rutinario = (tmp_path / "data" / "logs" / "escaneo_rutinario.log") \
        .read_text(encoding="utf-8")
    assert "PROCESADO" in log_rutinario


def test_titulada_virtual_incremental_reutiliza_sin_cambios(entorno_virtual):
    tmp_path, config = entorno_virtual
    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--fuerza"]) == 0
    estado_ruta = tmp_path / "data" / "estado_escaneo.json"
    ts_primera = json.loads(estado_ruta.read_text(encoding="utf-8"))["analisis y desarrollo de software/2834818/01 vanesa galindo"]["ts"]

    # Segunda corrida SIN --fuerza: debe reutilizar (misma ts) y registrar REUTILIZADO
    assert main(["--config", str(config), "--modalidad", "titulada_virtual"]) == 0
    ts_segunda = json.loads(estado_ruta.read_text(encoding="utf-8"))["analisis y desarrollo de software/2834818/01 vanesa galindo"]["ts"]
    assert ts_segunda == ts_primera
    log_rutinario = (tmp_path / "data" / "logs" / "escaneo_rutinario.log") \
        .read_text(encoding="utf-8")
    assert "REUTILIZADO" in log_rutinario


def test_titulada_virtual_publica_alternativa_f165_en_dashboard(tmp_path):
    """La alternativa marcada en el GFPI-F-165 llega al CSV y al dashboard."""
    from tests.conftest import crear_f165_xlsx

    carpeta = (tmp_path / "arbol" / "ANALISIS Y DESARROLLO DE SOFTWARE"
               / "Ficha 2834818" / "01. ANA_LOPEZ_111111111111" / "GFPI-F-165")
    carpeta.mkdir(parents=True)
    crear_f165_xlsx(carpeta / "f165.xlsx", [("E", 26, "Asesoría a Pymes")])

    config = _config_prueba_virtual(tmp_path)
    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--sin-firmas", "--fuerza"]) == 0

    filas = pd.read_csv(tmp_path / "output" / "revision_auditoria.csv",
                        encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(filas) == 1
    assert filas.iloc[0]["NUMERO_DOCUMENTO"] == "111111111111"
    assert filas.iloc[0]["ALTERNATIVA_REGISTRADA"] == "Asesoría a Pymes"

    datos = json.loads((tmp_path / "dist" / "data_dashboard.json").read_text(encoding="utf-8"))
    assert datos["aprendices"][0]["alternativa"] == "Asesoría a Pymes"


def test_titulada_virtual_filtro_solo_aprendiz_con_cache(entorno_virtual):
    """Regresion: el filtro tambien aplica a filas virtuales cacheadas."""
    tmp_path, config = entorno_virtual
    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--fuerza"]) == 0

    # Segunda corrida reutiliza todo desde el incremental y limita a un aprendiz
    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--solo-aprendiz", "1012916660"]) == 0
    csv_ruta = tmp_path / "output" / "revision_auditoria.csv"
    filtrada = pd.read_csv(csv_ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(filtrada) == 1
    assert filtrada.iloc[0]["NUMERO_DOCUMENTO"] == "1012916660"

    # Otro aprendiz identificado solo por el nombre de su carpeta
    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--solo-aprendiz", "111111111111"]) == 0
    ana = pd.read_csv(csv_ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(ana) == 1
    assert ana.iloc[0]["NUMERO_DOCUMENTO"] == "111111111111"
    assert ana.iloc[0]["NOMBRE_APRENDIZ"] == "ANA LOPEZ"
