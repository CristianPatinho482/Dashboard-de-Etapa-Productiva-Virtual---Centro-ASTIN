"""Anonimizador institucional (ANONIMIZADOR_UNIVERSAL_V1).

Aplica la tokenizacion oficial del libro maestro protegido
('BASE DE DATOS ETAPA PRODUCTIVA_cifrado.xlsx') a la salida del pipeline de
auditoria, para que Power BI pueda unir el CSV con la hoja 'Datos_Protegidos'
SIN exponer datos personales reales (politica institucional GOR-POL-006).

Mecanismo (segun la llave 'BASE DE DATOS ETAPA PRODUCTIVA_llave.key'):
- El mapa token <-> valor real de cada columna PII viaja cifrado con Fernet
  dentro del campo 'mapa_cifrado' de la llave.
- Este modulo descifra ese mapa y construye la transformacion valor real -> token.
- Si la llave no esta disponible, el exportador falla cerrado (no emite datos
  personales sin tokenizar) a menos que la configuracion lo permita explicitamente.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

log = logging.getLogger("astin.anonimizador")


def _normalizar_llave(valor) -> Optional[str]:
    """Normaliza un valor de documento para buscarlo en el mapa tokenizado."""
    if valor is None:
        return None
    if isinstance(valor, float):
        if valor != valor:  # NaN
            return None
        if valor.is_integer():
            return str(int(valor))
    texto = str(valor).strip()
    if not texto:
        return None
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return texto


class Anonimizador:
    """Convierte valores reales de columnas PII a sus tokens oficiales."""

    def __init__(self, ruta_llave: str | Path):
        self.ruta_llave = Path(ruta_llave)
        self._mapa_inverso: dict[str, dict[str, str]] = {}  # columna -> {valor_real: token}
        self.disponible = False
        self.modo = ""
        self.columnas_pii: list[str] = []

        if not self.ruta_llave.exists():
            log.warning("Llave de anonimizacion no encontrada: %s", self.ruta_llave)
            return
        try:
            self._cargar()
            self.disponible = True
        except Exception as exc:  # noqa: BLE001 - fallo cerrado controlado
            log.error("No se pudo cargar la llave de anonimizacion (%s). "
                      "El exportador PBI no emitira identificaciones reales.", exc)

    def _cargar(self) -> None:
        from cryptography.fernet import Fernet

        with self.ruta_llave.open("r", encoding="utf-8") as fh:
            llave = json.load(fh)

        self.modo = str(llave.get("modo", ""))
        self.columnas_pii = list(llave.get("columnas_pii", []))

        fernet_key = llave.get("fernet_key")
        mapa_cifrado = llave.get("mapa_cifrado")
        if not fernet_key or not mapa_cifrado:
            raise ValueError("la llave no contiene fernet_key o mapa_cifrado")

        cifrador = Fernet(fernet_key.encode())
        mapa_plano = json.loads(cifrador.decrypt(mapa_cifrado.encode()).decode("utf-8"))
        columnas = mapa_plano.get("columnas", {})

        for columna, mapa_columna in columnas.items():
            inverso: dict[str, str] = {}
            for token, valor_real in (mapa_columna or {}).items():
                clave = _normalizar_llave(valor_real)
                if clave is not None:
                    inverso[clave] = str(token)
            if inverso:
                self._mapa_inverso[columna] = inverso

        log.info("Llave de anonimizacion cargada (%s): %d columnas PII mapeadas.",
                 self.modo, len(self._mapa_inverso))

    def tokenizar(self, columna: str, valor) -> Optional[str]:
        """Devuelve el token oficial de `valor` para `columna`, o None si no esta mapeado."""
        clave = _normalizar_llave(valor)
        if clave is None:
            return None
        return self._mapa_inverso.get(columna, {}).get(clave)

    def tokenizar_documento(self, numero_documento) -> Optional[str]:
        """Tokeniza un NUMERO_DOCUMENTO (clave de union con el libro maestro protegido)."""
        return self.tokenizar("NUMERO_DOCUMENTO", numero_documento)

    def enmascarar_texto(self, texto: str, columna: str) -> str:
        """Tokeniza todos los valores mapeados que aparezcan dentro de un texto.

        Util para enmascarar observaciones que contengan nombres reales.
        """
        resultado = texto
        for valor_real, token in self._mapa_inverso.get(columna, {}).items():
            if valor_real and valor_real in resultado:
                resultado = resultado.replace(valor_real, token)
        return resultado

    def enmascarar_texto_global(self, texto: str) -> str:
        """Enmascara el texto con TODAS las columnas PII mapeadas (nombres, docs...).

        Los valores mas largos se reemplazan primero para evitar colisiones
        parciales entre tokens y valores reales.
        """
        resultado = texto or ""
        parejas: list[tuple[str, str]] = []
        for mapa in self._mapa_inverso.values():
            for valor_real, token in mapa.items():
                if valor_real and len(valor_real) > 1:
                    parejas.append((valor_real, token))
        for valor_real, token in sorted(parejas, key=lambda p: -len(p[0])):
            if valor_real in resultado:
                resultado = resultado.replace(valor_real, token)
        return resultado
