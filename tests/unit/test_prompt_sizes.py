"""
tests/unit/test_prompt_sizes.py
===============================
Topes de tamaño de los prompts y de los esquemas de tools que ve el LLM
(evolutivo B16-reducir-tokens). Cada tope es el tamaño tras B16 más un
~10 % de margen: si un cambio lo supera, el test avisa de que estamos
volviendo a gastar tokens. Subir un tope es válido, pero a propósito.
"""

from __future__ import annotations

import json

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from sgida.prompts.analytical_prompt import ANALYTICAL_REACT_SYSTEM_PROMPT
from sgida.prompts.communication_prompt import COMMUNICATION_SYSTEM_PROMPT
from sgida.prompts.disruption_prompt import DISRUPTION_STRUCTURED_SYSTEM_PROMPT
from sgida.prompts.intent_prompt import INTENT_SYSTEM_PROMPT
from sgida.tools.analytical_tools import ANALYTICAL_TOOLS, EXPLORATORY_TOOLS


def _schema_chars(tools) -> int:
    return len(json.dumps([convert_to_openai_tool(t) for t in tools], ensure_ascii=False))


@pytest.mark.parametrize("name,text,limit", [
    ("intención", INTENT_SYSTEM_PROMPT, 1900),
    ("analítico", ANALYTICAL_REACT_SYSTEM_PROMPT, 3100),  # B23: +filtros
    ("disrupción", DISRUPTION_STRUCTURED_SYSTEM_PROMPT, 2250),
    ("comunicación", COMMUNICATION_SYSTEM_PROMPT, 2050),
])
def test_prompt_no_crece(name, text, limit):
    assert len(text) <= limit, f"prompt de {name}: {len(text)} caracteres (tope {limit})"


@pytest.mark.parametrize("name,tools,limit", [
    ("todas", ANALYTICAL_TOOLS, 3650),  # B23: filtros opcionales
    ("exploratorias", EXPLORATORY_TOOLS, 2850),  # B23
])
def test_esquemas_de_tools_no_crecen(name, tools, limit):
    size = _schema_chars(tools)
    assert size <= limit, f"tools {name}: {size} caracteres (tope {limit})"
