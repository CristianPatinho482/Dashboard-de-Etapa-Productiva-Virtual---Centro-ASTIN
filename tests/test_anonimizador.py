"""Pruebas del anonimizador institucional (ANONIMIZADOR_UNIVERSAL_V1)."""

from __future__ import annotations

import json

import pytest

from src.anonimizador import Anonimizador, _normalizar_llave


def _crear_llave_prueba(ruta, mapa_columnas: dict) -> None:
    from cryptography.fernet import Fernet

    fernet_key = Fernet.generate_key().decode()
    mapa = {"columnas": mapa_columnas}
    mapa_cifrado = Fernet(fernet_key.encode()).encrypt(json.dumps(mapa).encode()).decode()
    llave = {
        "formato": "ANONIMIZADOR_UNIVERSAL_V1",
        "modo": "HMAC_DETERMINISTA_SHA256",
        "columnas_pii": ["NUMERO_DOCUMENTO", "NOMBRE"],
        "fernet_key": fernet_key,
        "mapa_cifrado": mapa_cifrado,
    }
    ruta.write_text(json.dumps(llave), encoding="utf-8")


def test_tokeniza_documento_mapeado(tmp_path):
    llave = tmp_path / "llave.key"
    _crear_llave_prueba(llave, {"NUMERO_DOCUMENTO": {"620167517815": "1012916660"}})
    anon = Anonimizador(llave)
    assert anon.disponible is True
    assert anon.tokenizar_documento("1012916660") == "620167517815"


def test_tokeniza_documento_normalizado_float(tmp_path):
    llave = tmp_path / "llave.key"
    _crear_llave_prueba(llave, {"NUMERO_DOCUMENTO": {"620167517815": "1012916660"}})
    anon = Anonimizador(llave)
    assert anon.tokenizar_documento(1012916660.0) == "620167517815"


def test_documento_no_mapeado_devuelve_none(tmp_path):
    llave = tmp_path / "llave.key"
    _crear_llave_prueba(llave, {"NUMERO_DOCUMENTO": {"620167517815": "1012916660"}})
    anon = Anonimizador(llave)
    assert anon.tokenizar_documento("999999999") is None


def test_llave_inexistente_falla_cerrado(tmp_path):
    anon = Anonimizador(tmp_path / "no_existe.key")
    assert anon.disponible is False
    assert anon.tokenizar_documento("1012916660") is None


def test_llave_corrupta_no_rompe(tmp_path):
    llave = tmp_path / "llave.key"
    llave.write_text('{"formato": "x", "sin_clave": true}', encoding="utf-8")
    anon = Anonimizador(llave)
    assert anon.disponible is False


def test_normalizar_llave():
    assert _normalizar_llave("1012916660") == "1012916660"
    assert _normalizar_llave(1012916660.0) == "1012916660"
    assert _normalizar_llave("1012916660.0") == "1012916660"
    assert _normalizar_llave(None) is None
    assert _normalizar_llave("  ") is None
    assert _normalizar_llave(float("nan")) is None


def test_enmascara_texto_con_nombres(tmp_path):
    llave = tmp_path / "llave.key"
    _crear_llave_prueba(llave, {"NOMBRE": {"TKN_abc": "Vanesa Galindo"}})
    anon = Anonimizador(llave)
    texto = "Revisar expediente de Vanesa Galindo Gonzalez"
    assert anon.enmascarar_texto(texto, "NOMBRE") == "Revisar expediente de TKN_abc Gonzalez"
