"""Prueba de integracion de punta a punta (orquestacion main.py).

Construye un arbol de expedientes sintetico, una BD Etapa Productiva de prueba
y ejecuta main.main() con un config temporal. Valida:
- Ingesta por subcarpetas.
- Clasificacion por contenido con nombres aleatorios.
- Cruce con la BD por NUMERO_DOCUMENTO.
- Deteccion de firmas y reglas de negocio (estado AL_DIA).
- Generacion de revision_auditoria.csv y cache de idempotencia.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from main import main

# Ruta del config real del proyecto (para probar la configuracion de produccion)
CONFIG_PROYECTO = Path(__file__).resolve().parents[1] / "config.json"


def _crear_bd_prueba(ruta: Path) -> None:
    marco = pd.DataFrame([{
        "FICHA": 2834818,
        "TIPO_DOCUMENTO": "CC",
        "NUMERO_DOCUMENTO": 1012916660,
        "NOMBRE": "VANESA",
        "PRIMER_APELLIDO": "GALINDO",
        "SEGUNDO_APELLIDO": "GONZALEZ",
        "PROGRAMA": "ANÁLISIS Y DESARROLLO DE SOFTWARE",
        "ALTERNATIVA REGISTRADA": "PROYECTO PRODUCTIVO",
        "FECHA INICIO ETAPA PRODUCTIVA": datetime(2026, 5, 8),
        "FECHA FIN ETAPA PRODUCTIVA": datetime(2026, 11, 8),
        "FECHA DE AFILIACIÓN ARL (SENA)": datetime(2026, 5, 5),
        "INSTRUCTOR DE SEGUIMIENTO 1": "SANTIAGO LONDOÑO",
    }])
    marco.to_excel(ruta, index=False, engine="openpyxl")


def _crear_bd_virtual_prueba(ruta: Path) -> None:
    """BD de prueba con los 3 aprendices del arbol virtual (todos activos en EP)."""
    comun = {
        "FICHA": 2834818,
        "TIPO_DOCUMENTO": "CC",
        "PROGRAMA": "ANÁLISIS Y DESARROLLO DE SOFTWARE",
        "MODALIDAD": "VIRTUAL",
        "ALTERNATIVA REGISTRADA": "PROYECTO PRODUCTIVO",
        "FECHA INICIO ETAPA PRODUCTIVA": datetime(2026, 5, 8),
        "FECHA FIN ETAPA PRODUCTIVA": datetime(2026, 11, 8),
        "INSTRUCTOR DE SEGUIMIENTO 1": "SANTIAGO LONDOÑO",
    }
    filas = [
        {**comun, "NUMERO_DOCUMENTO": 1012916660, "NOMBRE": "VANESA",
         "PRIMER_APELLIDO": "GALINDO", "SEGUNDO_APELLIDO": "GONZALEZ"},
        {**comun, "NUMERO_DOCUMENTO": 777777777777, "NOMBRE": "JUAN",
         "PRIMER_APELLIDO": "PEREZ", "SEGUNDO_APELLIDO": "GOMEZ"},
        {**comun, "NUMERO_DOCUMENTO": 111111111111, "NOMBRE": "SIN",
         "PRIMER_APELLIDO": "CARPETA", "SEGUNDO_APELLIDO": ""},
        # Activo en EP, pero PRESENCIAL: no debe aparecer en el tablero virtual.
        {**comun, "MODALIDAD": "PRESENCIAL", "NUMERO_DOCUMENTO": 999999999999,
         "NOMBRE": "PRESENCIAL", "PRIMER_APELLIDO": "FUERA",
         "SEGUNDO_APELLIDO": "ALCANCE"},
    ]
    pd.DataFrame(filas).to_excel(ruta, index=False, engine="openpyxl")


def _crear_expediente_completo(carpeta: Path) -> None:
    """Expediente sintetico completo: F165 firmado, F023 con 3 firmas,
    ARL previa al inicio, carta empresa y 12 bitacoras."""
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
    config["rutas"]["base_datos_aprendices"] = str(tmp_path / "bd_prueba.xlsx")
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
    _crear_bd_prueba(tmp_path / "bd_prueba.xlsx")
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
    assert fila["NOMBRE_APRENDIZ"] == "VANESA GALINDO GONZALEZ"  # cruce con BD
    assert fila["FICHA_FORMACION"] == "2834818"
    assert fila["ESTADO_AUDITORIA"] == "AL_DIA"
    assert fila["F165_EXISTE"] == "TRUE" and fila["F165_FIRMADO"] == "TRUE"
    assert fila["F023_FIRMA_APRENDIZ"] == "TRUE"
    assert fila["F023_FIRMA_INSTRUCTOR"] == "TRUE"
    assert fila["F023_FIRMA_EMPRESA"] == "TRUE"
    assert int(fila["BITACORAS_ENCONTRADAS"]) == 6
    assert fila["BITACORAS_COMPLETAS"] == "TRUE"
    assert fila["ARL_VALIDA"] == "N/A"  # Proyecto Productivo: ARL exenta
    assert fila["ARL_NO_APLICA"] == "TRUE"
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
    assert fila_pbi["ARL_VALIDA"] == "N/A"  # pasa tal cual: PBI muestra 'Sin dato'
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
        "Aprendiz de prueba",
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


def test_coaccionar_fecha_tolera_componente_horario():
    from main import _coaccionar_fecha

    assert _coaccionar_fecha("2026-05-08 00:00:00") == datetime(2026, 5, 8)
    assert _coaccionar_fecha("08/05/2026") == datetime(2026, 5, 8)
    assert _coaccionar_fecha("2026-05-08") == datetime(2026, 5, 8)
    assert _coaccionar_fecha("28-11-2026") == datetime(2026, 11, 28)
    assert _coaccionar_fecha("08 de junio 2026") == datetime(2026, 6, 8)
    assert _coaccionar_fecha("08 de junio de 2026") == datetime(2026, 6, 8)
    assert _coaccionar_fecha(datetime(2026, 5, 8)) == datetime(2026, 5, 8)
    assert _coaccionar_fecha("PTE") is None
    assert _coaccionar_fecha(None) is None
    assert _coaccionar_fecha("") is None


def test_filtrar_maestro_por_modalidad_descarta_presenciales():
    """El tablero virtual no debe incluir aprendices presenciales del maestro."""
    from main import _filtrar_maestro_por_modalidad

    maestro = [
        {"token": "1", "nombre_tkn": "VIRTUAL UNO"},
        {"token": "2", "nombre_tkn": "PRESENCIAL DOS"},
        {"token": "3", "nombre_tkn": "SIN MODALIDAD"},
        {"token": "4", "nombre_tkn": "NO ESTA EN LA BD"},
    ]
    bd = {
        "1": {"modalidad": "VIRTUAL"},
        "2": {"modalidad": "PRESENCIAL"},
        "3": {"modalidad": ""},
    }
    filtrado = _filtrar_maestro_por_modalidad(maestro, bd, "VIRTUAL")
    assert [m["token"] for m in filtrado] == ["1", "3", "4"]

    # Si la BD no trae la columna MODALIDAD, no se descarta ningun aprendiz.
    sin_columna = {token: {"modalidad": ""} for token in bd}
    assert _filtrar_maestro_por_modalidad(maestro, sin_columna, "VIRTUAL") == maestro


# ---------------------------------------------------------------------------
# Integracion modalidad Titulada Virtual (jerarquia + maestro cifrado + dist)
# ---------------------------------------------------------------------------
def _crear_maestro_cifrado_prueba(ruta: Path) -> None:
    filas = [
        {
            "FICHA": 2834818, "NUMERO_DOCUMENTO": "1012916660",
            "NOMBRE": "VANESA", "PRIMER_APELLIDO": "GALINDO", "SEGUNDO_APELLIDO": "GONZALEZ",
            "PROGRAMA": "ANÁLISIS Y DESARROLLO DE SOFTWARE",
            "ALTERNATIVA REGISTRADA": "PROYECTO PRODUCTIVO",
            "FECHA INICIO ETAPA PRODUCTIVA": "2026-05-08",
            "FECHA FIN ETAPA PRODUCTIVA": "2026-11-08",
            "INSTRUCTOR DE SEGUIMIENTO 1": "SANTIAGO LONDOÑO",
            "FECHA DE AFILIACIÓN ARL (SENA)": None,
        },
        {
            "FICHA": 2834818, "NUMERO_DOCUMENTO": "111111111111",
            "NOMBRE": "SIN", "PRIMER_APELLIDO": "CARPETA",
            "PROGRAMA": "ANÁLISIS Y DESARROLLO DE SOFTWARE",
            "ALTERNATIVA REGISTRADA": "PROYECTO PRODUCTIVO",
            "FECHA INICIO ETAPA PRODUCTIVA": "2026-05-08",
            "FECHA FIN ETAPA PRODUCTIVA": "2026-11-08",
            "INSTRUCTOR DE SEGUIMIENTO 1": "SANTIAGO LONDOÑO",
        },
        {
            # Aprendiz identificable por el nombre de su carpeta (misma ficha)
            "FICHA": 2834818, "NUMERO_DOCUMENTO": "777777777777",
            "NOMBRE": "JUAN", "PRIMER_APELLIDO": "PEREZ",
            "PROGRAMA": "ANÁLISIS Y DESARROLLO DE SOFTWARE",
            "ALTERNATIVA REGISTRADA": "PROYECTO PRODUCTIVO",
            "FECHA INICIO ETAPA PRODUCTIVA": "2026-05-08",
            "FECHA FIN ETAPA PRODUCTIVA": "2026-11-08",
            "INSTRUCTOR DE SEGUIMIENTO 1": "SANTIAGO LONDOÑO",
        },
    ]
    pd.DataFrame(filas).to_csv(ruta, sep=";", index=False, encoding="utf-8-sig")


def _crear_arbol_titulada_virtual(carpeta: Path) -> None:
    from tests.conftest import (
        crear_arl, crear_carta_empresa, crear_f023, crear_f147, crear_f165,
    )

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

    # Aprendiz sin documento en los PDFs: identificacion por nombre en la ficha
    from tests.conftest import crear_pdf_generico

    juan = carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "02. JUAN_PEREZ"
    juan.mkdir(parents=True)
    crear_pdf_generico(juan / "hoja_suelta.pdf", ["Documento sin datos de identificación"])

    # Carpeta huerfana: sin documento, sin nombre en maestro ni BD
    huerfano = carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "03. ORFANO_TEST"
    huerfano.mkdir(parents=True)
    crear_pdf_generico(huerfano / "apunte.pdf", ["Notas personales"])

    # Carpeta administrativa: debe EXCLUIRSE
    admin = carpeta / "ANALISIS Y DESARROLLO DE SOFTWARE" / "2834818 - ADSO" / "cierre etapa lectiva"
    admin.mkdir(parents=True)
    crear_pdf_generico(admin / "acta.pdf", ["Acta de seguimiento"])


def _config_prueba_virtual(tmp_path: Path) -> Path:
    config = json.loads(CONFIG_PROYECTO.read_text(encoding="utf-8"))
    config["rutas"]["base_datos_aprendices"] = str(tmp_path / "bd_prueba.xlsx")
    config["rutas"]["salida_csv"] = str(tmp_path / "output" / "revision_auditoria.csv")
    config["rutas"]["salida_json"] = str(tmp_path / "output" / "auditoria_detallada.json")
    config["rutas"]["salida_informe_md"] = str(tmp_path / "output" / "informe_auditoria.md")
    config["rutas"]["carpeta_logs"] = str(tmp_path / "logs")
    config["rutas"]["cache_estado"] = str(tmp_path / "output" / "cache_estado.json")
    config["firmas"]["dpi_render"] = 72
    config["reglas"]["requiere_firmas_bitacoras"] = False

    _crear_maestro_cifrado_prueba(tmp_path / "maestro_cifrado.csv")
    config["ingesta_virtual"] = {
        "raiz": str(tmp_path / "arbol"),
        "maestro_cifrado": str(tmp_path / "maestro_cifrado.csv"),
        "subcarpetas": {"alternativa": ["alternativa", "seleccion"],
                        "bitacora": ["bitacora"], "seguimiento": ["seguimiento"],
                        "proyecto": ["proyecto"]},
        "excluir_carpetas": ["base de datos", "cierre etapa lectiva"],
        "incluir_sin_carpeta": True,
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
    _crear_bd_prueba(tmp_path / "bd_prueba.xlsx")
    config = _config_prueba_virtual(tmp_path)
    return tmp_path, config


def test_titulada_virtual_cruce_maestro_y_sin_carpeta(entorno_virtual):
    tmp_path, config = entorno_virtual
    codigo = main(["--config", str(config), "--modalidad", "titulada_virtual", "--fuerza"])
    assert codigo == 0

    marco = pd.read_csv(tmp_path / "output" / "revision_auditoria.csv",
                        encoding="utf-8-sig", dtype=str)
    # 1 al dia + 1 identificado por nombre + 1 huerfano + 1 sin carpeta
    assert len(marco) == 4

    al_dia = marco[marco["NUMERO_DOCUMENTO"] == "1012916660"].iloc[0]
    assert al_dia["ESTADO_AUDITORIA"] == "AL_DIA"
    assert al_dia["NOMBRE_APRENDIZ"] == "VANESA GALINDO GONZALEZ"
    assert al_dia["PROGRAMA_FORMACION"] == "ANÁLISIS Y DESARROLLO DE SOFTWARE"
    assert al_dia["FICHA_FORMACION"] == "2834818"
    assert al_dia["BITACORAS_ENCONTRADAS"] == "6"
    assert al_dia["F023_FIRMA_INSTRUCTOR"] == "TRUE"

    juan = marco[marco["NUMERO_DOCUMENTO"] == "777777777777"].iloc[0]
    assert juan["NOMBRE_APRENDIZ"] == "JUAN PEREZ"  # identificado por nombre (misma ficha)

    huerfano = marco[marco["MOTIVO_ESTADO"] == "SIN_REGISTRO_MAESTRO"].iloc[0]
    assert huerfano["MOTIVO_ESTADO"] == "SIN_REGISTRO_MAESTRO"
    assert huerfano["NOMBRE_APRENDIZ"] == "ORFANO TEST"  # nombre deducido de la carpeta
    assert "no se encontró en el maestro" in huerfano["OBSERVACIONES_COORDINADOR"]

    sin_carpeta = marco[marco["NUMERO_DOCUMENTO"] == "111111111111"].iloc[0]
    assert sin_carpeta["ESTADO_AUDITORIA"] == "INCOMPLETO"
    assert sin_carpeta["MOTIVO_ESTADO"] == "SIN_CARPETA_EVIDENCIAS"
    assert "Sin carpeta de evidencias en OneDrive" in sin_carpeta["OBSERVACIONES_COORDINADOR"]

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
    assert "SIN_IDENTIFICAR" not in json.dumps(datos, ensure_ascii=False)
    assert datos["kpis"]["al_dia"] == 1
    assert datos["kpis"]["sin_carpeta"] == 1
    texto_datos = json.dumps(datos, ensure_ascii=False)
    assert "1012916660" in texto_datos  # datos reales en el dashboard interno

    # Estado incremental y log rutinario
    estado = json.loads((tmp_path / "data" / "estado_escaneo.json").read_text(encoding="utf-8"))
    assert len(estado) == 3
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


def test_titulada_virtual_filtro_solo_aprendiz_con_cache(entorno_virtual):
    """Regresion: el filtro tambien aplica a filas virtuales cacheadas y sin carpeta."""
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

    # Un aprendiz sin carpeta tambien debe poder consultarse de forma aislada
    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--solo-aprendiz", "111111111111"]) == 0
    sin_carpeta = pd.read_csv(csv_ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(sin_carpeta) == 1
    assert sin_carpeta.iloc[0]["NUMERO_DOCUMENTO"] == "111111111111"
    assert sin_carpeta.iloc[0]["MOTIVO_ESTADO"] == "SIN_CARPETA_EVIDENCIAS"


def test_titulada_virtual_identifica_por_documento_con_maestro_tokenizado(entorno_virtual):
    """Regresion: el documento escaneado manda aunque el maestro tenga nombres TKN_.

    El maestro cifrado legado conserva NOMBRE/APELLIDO como TKN_..., por lo que
    la identificacion por nombre falla. El flujo debe usar el documento de los
    PDFs y los nombres reales de la BD Etapa Productiva.
    """
    tmp_path, config = entorno_virtual
    maestro_csv = tmp_path / "maestro_cifrado.csv"
    maestro = pd.read_csv(maestro_csv, sep=";", dtype=str, keep_default_na=False)
    objetivo = maestro["NUMERO_DOCUMENTO"] == "1012916660"
    maestro.loc[objetivo, "NOMBRE"] = "TKN_nombre"
    maestro.loc[objetivo, "PRIMER_APELLIDO"] = "TKN_apellido"
    maestro.loc[objetivo, "SEGUNDO_APELLIDO"] = "TKN_apellido2"
    maestro.loc[objetivo, "INSTRUCTOR DE SEGUIMIENTO 1"] = "TKN_instructor"
    maestro.to_csv(maestro_csv, sep=";", index=False, encoding="utf-8-sig")

    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--fuerza"]) == 0

    csv_ruta = tmp_path / "output" / "revision_auditoria.csv"
    filas = pd.read_csv(csv_ruta, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    vanesa = filas[filas["NUMERO_DOCUMENTO"] == "1012916660"]
    assert len(vanesa) == 1
    assert vanesa.iloc[0]["NOMBRE_APRENDIZ"] == "VANESA GALINDO GONZALEZ"
    assert "santiago londoño" in vanesa.iloc[0]["INSTRUCTOR_SEGUIMIENTO"].lower()

    datos = json.loads((tmp_path / "dist" / "data_dashboard.json").read_text(encoding="utf-8"))
    publicada = [a for a in datos["aprendices"] if a["identificacion"] == "1012916660"]
    assert len(publicada) == 1
    assert publicada[0]["nombre"] == "VANESA GALINDO GONZALEZ"
    assert "TKN_" not in json.dumps(datos, ensure_ascii=False)


def test_titulada_virtual_reemplaza_maestro_tokenizado_por_bd(entorno_virtual):
    """Si el maestro legado esta completamente tokenizado, manda la BD real.

    Evita duplicar aprendices (con carpeta y sin carpeta) y publicar documentos
    o nombres que en realidad son tokens.
    """
    tmp_path, config = entorno_virtual
    _crear_bd_virtual_prueba(tmp_path / "bd_prueba.xlsx")

    maestro_csv = tmp_path / "maestro_cifrado.csv"
    maestro = pd.read_csv(maestro_csv, sep=";", dtype=str, keep_default_na=False)
    for indice in maestro.index:
        maestro.loc[indice, "NUMERO_DOCUMENTO"] = f"TKN_DOC_{indice}"
        maestro.loc[indice, "NOMBRE"] = "TKN_nombre"
        maestro.loc[indice, "PRIMER_APELLIDO"] = "TKN_apellido"
        maestro.loc[indice, "SEGUNDO_APELLIDO"] = "TKN_apellido2"
        maestro.loc[indice, "INSTRUCTOR DE SEGUIMIENTO 1"] = "TKN_instructor"
    maestro.to_csv(maestro_csv, sep=";", index=False, encoding="utf-8-sig")

    assert main(["--config", str(config), "--modalidad", "titulada_virtual",
                 "--fuerza"]) == 0

    filas = pd.read_csv(tmp_path / "output" / "revision_auditoria.csv",
                        encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(filas) == 4
    assert set(filas["NUMERO_DOCUMENTO"]) == {
        "1012916660", "777777777777", "111111111111", "SIN_IDENTIFICAR"}
    assert "999999999999" not in set(filas["NUMERO_DOCUMENTO"])  # presencial excluido

    vanesa = filas[filas["NUMERO_DOCUMENTO"] == "1012916660"]
    assert len(vanesa) == 1
    assert vanesa.iloc[0]["NOMBRE_APRENDIZ"] == "VANESA GALINDO GONZALEZ"

    sin_carpeta = filas[filas["NUMERO_DOCUMENTO"] == "111111111111"].iloc[0]
    assert sin_carpeta["NOMBRE_APRENDIZ"] == "SIN CARPETA"
    assert sin_carpeta["MOTIVO_ESTADO"] == "SIN_CARPETA_EVIDENCIAS"

    datos = json.loads((tmp_path / "dist" / "data_dashboard.json").read_text(encoding="utf-8"))
    # El huerfano queda en el CSV, pero el dashboard publica solo 3 identidades reales.
    assert datos["kpis"]["total_aprendices"] == 3
    assert "TKN_" not in json.dumps(datos, ensure_ascii=False)
    assert "SIN_IDENTIFICAR" not in json.dumps(datos, ensure_ascii=False)
