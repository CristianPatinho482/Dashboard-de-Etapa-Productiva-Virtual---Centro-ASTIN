"""Pruebas del escaneo incremental / aperiódico."""

from __future__ import annotations

from src.incremental_scanner import EscaneoIncremental


def _crear_archivo(ruta, contenido: bytes = b"contenido"):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    return ruta


def test_huella_cambia_cuando_cambia_el_contenido(tmp_path):
    estado = tmp_path / "estado.json"
    escaneo = EscaneoIncremental(estado, metodo="sha256")
    archivo = _crear_archivo(tmp_path / "exp" / "doc.pdf", b"v1")
    h1 = escaneo.huella([archivo], base=tmp_path / "exp")
    archivo.write_bytes(b"v2")
    h2 = escaneo.huella([archivo], base=tmp_path / "exp")
    assert h1 != h2


def test_huella_mtime_size_estable_y_sensible_a_cambios(tmp_path):
    estado = tmp_path / "estado.json"
    escaneo = EscaneoIncremental(estado, metodo="mtime_size")
    archivo = _crear_archivo(tmp_path / "exp" / "doc.pdf", b"x")
    h1 = escaneo.huella([archivo], base=tmp_path / "exp")
    archivo.write_bytes(b"x" * 100)
    h2 = escaneo.huella([archivo], base=tmp_path / "exp")
    assert h1 != h2  # tamano cambia
    h3 = escaneo.huella([archivo], base=tmp_path / "exp")
    assert h2 == h3  # sin cambios: misma huella


def test_consultar_y_registrar_reutiliza_resultados(tmp_path):
    estado = tmp_path / "estado.json"
    escaneo = EscaneoIncremental(estado, metodo="mtime_size")
    archivo = _crear_archivo(tmp_path / "exp" / "doc.pdf")
    huella = escaneo.huella([archivo], base=tmp_path / "exp")
    fila = {"NUMERO_DOCUMENTO": "TKN", "ESTADO_AUDITORIA": "AL_DIA"}

    assert escaneo.consultar("clave-1", huella) is None
    escaneo.registrar("clave-1", huella, fila)
    escaneo.guardar()

    nuevo = EscaneoIncremental(estado, metodo="mtime_size")
    assert nuevo.consultar("clave-1", huella) == fila  # reutiliza
    assert nuevo.consultar("clave-1", "otra-huella") is None  # cambio detectado


def test_estado_persistido_entre_instancias(tmp_path):
    estado = tmp_path / "estado.json"
    escaneo = EscaneoIncremental(estado)
    escaneo.registrar("k", "h", {"a": 1})
    escaneo.guardar()
    recargado = EscaneoIncremental(estado)
    assert recargado.consultar("k", "h") == {"a": 1}
    assert recargado.procesados() == 1


def test_log_rutinario_se_anexa(tmp_path):
    estado = tmp_path / "estado.json"
    log_ruta = tmp_path / "data" / "logs" / "escaneo_rutinario.log"
    escaneo = EscaneoIncremental(estado, log_rutinario=log_ruta)
    escaneo.registrar_log_rutinario("prog/123/aprendiz", "PROCESADO", "INCOMPLETO")
    escaneo.registrar_log_rutinario("prog/123/aprendiz", "REUTILIZADO", "sin cambios")
    lineas = log_ruta.read_text(encoding="utf-8").strip().splitlines()
    assert len(lineas) == 2
    assert "PROCESADO" in lineas[0] and "INCOMPLETO" in lineas[0]
    assert "REUTILIZADO" in lineas[1]


def test_estado_inexistente_arranca_vacio(tmp_path):
    escaneo = EscaneoIncremental(tmp_path / "no_existe.json")
    assert escaneo.procesados() == 0
    assert escaneo.consultar("k", "h") is None
