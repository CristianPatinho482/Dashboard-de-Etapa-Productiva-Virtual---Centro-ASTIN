"""Pruebas del generador del dashboard web estatico (GitHub Pages)."""

from __future__ import annotations

import json

from src.web_dashboard_generator import (
    construir_dataset,
    escribir_dataset,
    estado_dashboard,
    generar_sitio,
)


def _fila(estado="AL_DIA", motivo="", bitacoras=6, arl_valida="TRUE",
          arl_existe="TRUE", arl_no_aplica="FALSE", firma_instructor="TRUE",
          f165=True, carta=True,
          programa="ANÁLISIS Y DESARROLLO DE SOFTWARE", ficha="2834818"):
    return {
        "NUMERO_DOCUMENTO": "1012916660",
        "NOMBRE_APRENDIZ": "VANESA GALINDO GONZALEZ",
        "FICHA_FORMACION": ficha,
        "ESTADO_AUDITORIA": estado,
        "MOTIVO_ESTADO": motivo,
        "F165_EXISTE": "TRUE" if f165 else "FALSE",
        "F165_FIRMADO": "TRUE",
        "F023_EXISTE": "TRUE",
        "F023_FIRMA_APRENDIZ": "TRUE",
        "F023_FIRMA_INSTRUCTOR": firma_instructor,
        "F023_FIRMA_EMPRESA": "TRUE",
        "BITACORAS_ENCONTRADAS": bitacoras,
        "BITACORAS_COMPLETAS": "TRUE" if bitacoras >= 6 else "FALSE",
        "ARL_VALIDA": arl_valida,
        "ARL_EXISTE": arl_existe,
        "ARL_NO_APLICA": arl_no_aplica,
        "CARTA_EMPRESA_EXISTE": "TRUE" if carta else "FALSE",
        "OBSERVACIONES_COORDINADOR": "Expediente completo y verificado. Listo para certificación.",
        "BITACORAS_FALTANTES_CANTIDAD": 6 - bitacoras,
        "ALTERNATIVA_REGISTRADA": "PROYECTO PRODUCTIVO",
        "PROGRAMA_FORMACION": programa,
        "INSTRUCTOR_SEGUIMIENTO": "SANTIAGO LONDOÑO",
        "FECHA_AUDITORIA": "2026-12-09T10:00:00",
        "CARPETA_EXPEDIENTE": "",
    }


def test_estado_dashboard_mapea_sin_carpeta():
    assert estado_dashboard(_fila()) == "Al Día"
    assert estado_dashboard(_fila(estado="INCOMPLETO")) == "Incompleto"
    assert estado_dashboard(_fila(motivo="SIN_CARPETA_EVIDENCIAS")) == "Sin Carpeta"


def test_construir_dataset_kpis_y_agregados():
    filas = [
        _fila(),
        _fila(estado="INCOMPLETO", bitacoras=5, arl_valida="FALSE"),
        _fila(motivo="SIN_CARPETA_EVIDENCIAS", bitacoras=0, arl_valida="FALSE",
              arl_existe="FALSE", f165=False, carta=False),
    ]
    dataset = construir_dataset(filas, titulo="T", subtitulo="S", fuente="F")
    kpis = dataset["kpis"]
    assert kpis["total_aprendices"] == 3
    assert kpis["al_dia"] == 1
    assert kpis["pct_cumplimiento"] == 33.3
    assert kpis["incompletos"] == 1
    assert kpis["sin_carpeta"] == 1
    assert kpis["alertas_arl"] == 2
    assert dataset["por_programa"][0]["total"] == 3
    assert dataset["por_programa"][0]["al_dia"] == 1
    hallazgos = {h["hallazgo"]: h["cantidad"] for h in dataset["hallazgos"]}
    assert hallazgos["Bitácoras mensuales incompletas"] == 2
    assert hallazgos["Sin carpeta de evidencias en OneDrive"] == 1
    assert dataset["aprendices"][0]["identificacion"] == "1012916660"
    assert dataset["metadata"]["bitacoras_requeridas"] == 6


def test_construir_dataset_consolida_variantes_de_tilde_en_programas():
    """Un mismo programa con y sin tilde no debe fragmentar el grafico."""
    filas = [
        _fila(programa="ANÁLISIS Y DESARROLLO DE SOFTWARE"),
        _fila(programa="ANALISIS Y DESARROLLO DE SOFTWARE"),
        _fila(programa="PROGRAMACIÓN DE APLICACIONES PARA DISPOSITIVOS MOVILES"),
        _fila(programa="PROGRAMACION DE APLICACIONES PARA DISPOSITIVOS MOVILES"),
    ]
    dataset = construir_dataset(filas)
    assert len(dataset["por_programa"]) == 2
    assert sum(p["total"] for p in dataset["por_programa"]) == 4
    assert {a["programa"] for a in dataset["aprendices"]} == {
        "ANÁLISIS Y DESARROLLO DE SOFTWARE",
        "PROGRAMACIÓN DE APLICACIONES PARA DISPOSITIVOS MOVILES",
    }


def test_dataset_serializable_con_datos_reales():
    dataset = construir_dataset([_fila()])
    texto = json.dumps(dataset, ensure_ascii=False)
    assert "1012916660" in texto  # identificacion real, sin tokenizar
    assert "VANESA GALINDO GONZALEZ" in texto
    assert "TKN_" not in texto


def test_dataset_omite_filas_sin_identificar_o_tokenizadas():
    """El tablero nunca publica SIN_IDENTIFICAR ni valores TKN_ del maestro."""
    sin_identificar = _fila()
    sin_identificar["NUMERO_DOCUMENTO"] = "SIN_IDENTIFICAR"
    sin_identificar["NOMBRE_APRENDIZ"] = ""

    tokenizada = _fila()
    tokenizada["NUMERO_DOCUMENTO"] = "TKN_DOC_1"
    tokenizada["NOMBRE_APRENDIZ"] = "TKN_nombre TKN_apellido"

    dataset = construir_dataset([_fila(), sin_identificar, tokenizada])
    texto = json.dumps(dataset, ensure_ascii=False)
    assert dataset["kpis"]["total_aprendices"] == 1
    assert len(dataset["aprendices"]) == 1
    assert "SIN_IDENTIFICAR" not in texto
    assert "TKN_" not in texto


def test_generar_sitio_crea_artefactos_completos(tmp_path):
    dist = tmp_path / "dist"
    dataset = construir_dataset([_fila()], titulo="Auditoría EP",
                                subtitulo="SENA ASTIN · Prueba")
    escritos = generar_sitio(dataset, dist)
    nombres = {p.name for p in escritos}
    assert {"index.html", "app.js", "data_dashboard.json", "CNAME", ".nojekyll",
            "README_DESPLIEGUE.md"} <= nombres

    index = (dist / "index.html").read_text(encoding="utf-8")
    assert "Auditoría EP" in index
    assert "app.js" in index
    assert "tailwindcss" in index
    assert "grafico-programa" in index and "grafico-hallazgos" in index
    assert "tabla-seguimiento" in index
    # Activos vendored: isotipo y ECharts local, sin depender del CDN.
    assert (dist / "assets" / "isotipo_sena_astin.png").exists()
    assert (dist / "assets" / "echarts.min.js").exists()
    assert 'src="assets/echarts.min.js"' in index

    app = (dist / "app.js").read_text(encoding="utf-8")
    assert 'fetch("data_dashboard.json?v=" + Date.now(), { cache: "no-store" })' in app
    assert "echarts" in app
    # Legibilidad del anillo de hallazgos: etiquetas externas cortas con
    # alineacion, ocultamiento de solapes y umbral minimo de porcion.
    assert "hideOverlap" in app
    assert "minShowLabelAngle" in app
    assert 'alignTo: "labelLine"' in app
    assert 'orient: "horizontal"' in app  # leyenda al pie, no a la derecha

    # Observaciones completas: sin recorte por caracteres y con ajuste de linea
    # para que la fila crezca de alto y el texto sea legible.
    assert "obs.slice(0, 160)" not in app
    assert 'obs.split(" | ")' in app
    assert "whitespace-normal break-words" in app
    assert "min-w-[360px]" in app
    assert "max-h-[75vh]" in index

    datos = json.loads((dist / "data_dashboard.json").read_text(encoding="utf-8"))
    assert datos["kpis"]["total_aprendices"] == 1


def test_encabezado_institucional_legible_y_orden_de_tailwind(tmp_path):
    """El encabezado debe ser fondo oscuro con texto blanco (como el PBI) y la
    configuracion de Tailwind debe ir ANTES del CDN para registrar la paleta."""
    dist = tmp_path / "dist"
    dataset = construir_dataset([_fila()], titulo="Auditoría EP",
                                subtitulo="ETAPA PRODUCTIVA  |  CENTRO ASTIN · SENA")
    generar_sitio(dataset, dist)
    index = (dist / "index.html").read_text(encoding="utf-8")

    # Orden critico: config ANTES del CDN de Tailwind
    pos_config = index.index("tailwind.config")
    pos_cdn = index.index("cdn.tailwindcss.com")
    assert pos_config < pos_cdn

    # Encabezado institucional: fondo azul #00304D + titulo blanco + isotipo
    assert "background:#00304D" in index
    assert "AUDITORÍA DOCUMENTAL" in index
    assert "color:#FFFFFF" in index
    assert "isotipo_sena_astin.png" in index
    assert "ETAPA PRODUCTIVA  |  CENTRO ASTIN · SENA" in index
    # Fondo de pagina y cabecera de tabla con el tema SENA ASTIN 2026
    assert "#F6F6F6" in index
    # La paleta debe tener un solo '#' (evita '##006633' y colores invalidos)
    assert "sena: '#006633'" in index
    assert "##006633" not in index


def test_generar_sitio_reescribe_al_repetir(tmp_path):
    dist = tmp_path / "dist"
    dataset1 = construir_dataset([_fila()], titulo="Version 1")
    dataset2 = construir_dataset([_fila(), _fila(estado="INCOMPLETO")], titulo="Version 2")
    generar_sitio(dataset1, dist)
    generar_sitio(dataset2, dist)  # reescritura sin errores
    datos = json.loads((dist / "data_dashboard.json").read_text(encoding="utf-8"))
    assert datos["kpis"]["total_aprendices"] == 2
    assert "Version 2" in (dist / "index.html").read_text(encoding="utf-8")


def test_arl_no_aplica_neutraliza_alertas(tmp_path):
    """Con ARL_NO_APLICA=TRUE el ARL no cuenta como alerta ni hallazgo."""
    filas = [
        _fila(arl_valida="N/A", arl_existe="FALSE", arl_no_aplica="TRUE"),
    ]
    dataset = construir_dataset(filas)
    assert dataset["kpis"]["alertas_arl"] == 0
    assert dataset["aprendices"][0]["arl_estado"] == "No aplica"
    hallazgos = {h["hallazgo"]: h["cantidad"] for h in dataset["hallazgos"]}
    assert hallazgos["Sin certificado de afiliación ARL"] == 0
    assert hallazgos["ARL inválida (fecha posterior al inicio)"] == 0


def test_datos_embebidos_permiten_apertura_local(tmp_path):
    """El index.html embebe los datos: sin fetch (file://) el dashboard funciona."""
    dist = tmp_path / "dist"
    dataset = construir_dataset([_fila()], titulo="Auditoría EP")
    generar_sitio(dataset, dist)
    index = (dist / "index.html").read_text(encoding="utf-8")
    app = (dist / "app.js").read_text(encoding="utf-8")

    assert "window.__DATOS_DASHBOARD__ = {" in index
    assert "window.__DATOS_DASHBOARD__" in app  # fallback en el catch de fetch

    # El JSON embebido debe ser valido y equivalente al dataset
    marca = "window.__DATOS_DASHBOARD__ = "
    inicio = index.index(marca) + len(marca)
    fin = index.index("</script>", inicio)
    embebido = index[inicio:fin].rstrip().rstrip(";").replace("<\\/", "</")
    datos = json.loads(embebido)
    assert datos["kpis"]["total_aprendices"] == 1
    assert datos["metadata"]["bitacoras_requeridas"] == 6


def test_escribir_dataset(tmp_path):
    ruta = tmp_path / "datos.json"
    escribir_dataset({"kpis": {"total_aprendices": 1}}, ruta)
    assert json.loads(ruta.read_text(encoding="utf-8"))["kpis"]["total_aprendices"] == 1


def test_referencia_echarts_local_si_existe(tmp_path):
    from src.web_dashboard_generator import _referencia_echarts

    dist = tmp_path / "dist"
    assert _referencia_echarts(dist).startswith("https://")  # CDN por defecto
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / "echarts.min.js").write_text("// echarts", encoding="utf-8")
    assert _referencia_echarts(dist) == "assets/echarts.min.js"
