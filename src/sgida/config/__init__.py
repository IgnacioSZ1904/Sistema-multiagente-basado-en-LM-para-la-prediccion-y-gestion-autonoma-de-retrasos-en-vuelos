"""Paquete de configuración de SGIDA."""

from sgida.config.llm import get_llm
from sgida.config.settings import Settings

__all__ = ["Settings", "get_llm"]