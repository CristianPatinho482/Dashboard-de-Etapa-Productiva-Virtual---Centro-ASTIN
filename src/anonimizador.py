"""Módulo de anonimizador institucional ANONIMIZADOR_UNIVERSAL_V1.

Este módulo ha sido REMOVIDO del código fuente.
Antes de esta cambio, aplicaba tokenización oficial para Power BI (GOR-POL-006).
Ahora los datos PII se muestran sin tokenizar en dashboards y reportes.

Para compatibilidad hacia abajo, la clase Anonimizador existe pero es
una envoltura nula que siempre devuelve valores reales.

Ejemplo:
    from src.anonimizador import Anonimizador
    a = Anonimizador("cualquier_llave")
    a.disponible  # False
    a.tokenizar_documento("123")  # "123" (devuelve el original)
"""

from __future__ import annotations

import logging

log = logging.getLogger("astin.anonimizador")

# La clase Anonimizador se mantiene para importaciones que aún existan,
# pero su comportamiento es nulo.
class Anonimizador:
    """Clase nula: no realiza tokenización ni enmascaramiento."""
    
    def __init__(self, ruta_llave: str | Path = None):
        self.ruta_llave = Path(ruta_llave) if ruta_llave else Path()
        self.disponible = False
        self.modo = "REMOVIDO"
        self.columnas_pii: list[str] = []
        log.warning("Clase Anonimizador solicitada pero módulo removido.")

    def tokenizar(self, columna: str, valor) -> str | None:
        """Devuelve el valor original sin tokenizar."""
        return str(valor) if valor is not None else None

    def tokenizar_documento(self, numero_documento) -> str | None:
        """Devuelve el número de documento original."""
        return str(numero_documento) if numero_documento is not None else None

    def enmascarar_texto(self, texto: str, columna: str) -> str:
        """Devuelve el texto sin modificar."""
        return texto or ""

    def enmascarar_texto_global(self, texto: str) -> str:
        """Devuelve el texto sin modificar."""
        return texto or ""
