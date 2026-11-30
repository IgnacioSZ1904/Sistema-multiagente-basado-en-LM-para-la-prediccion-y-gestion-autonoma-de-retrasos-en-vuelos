"""Corte del bucle ReAct cuando el LLM repite tools (evolutivo B14-qwen-local-cpu)."""

from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

from sgida.agents import analytical_agent as module


def _ai(calls: list[tuple[str, dict]]) -> AIMessage:
    msg = AIMessage(content="")
    msg.tool_calls = [{"name": n, "args": a, "id": f"call_{i}"} for i, (n, a) in enumerate(calls)]
    return msg


def _run(responses: list[AIMessage]):
    react_llm = MagicMock()
    react_llm.invoke.side_effect = responses
    base_llm = MagicMock()
    base_llm.bind_tools.return_value = react_llm
    tool = MagicMock()
    tool.invoke.return_value = '{"ok": true}'
    tools = {"tool_a": tool, "tool_b": tool}
    with patch.object(module, "get_tool_llm", return_value=base_llm), \
            patch.object(module, "_TOOLS_BY_NAME", tools):
        results = module._run_react_loop("consulta", None)
    return results, react_llm, tool


def test_stops_when_llm_only_repeats_executed_tools():
    results, react_llm, tool = _run([
        _ai([("tool_a", {"limit": 10})]),
        _ai([("tool_a", {"limit": 10})]),
        _ai([("tool_b", {})]),  # no debe llegar a pedirse
    ])
    assert react_llm.invoke.call_count == 2
    assert tool.invoke.call_count == 1
    assert [r[0] for r in results] == ["tool_a"]


def test_argument_order_does_not_matter():
    results, react_llm, _ = _run([
        _ai([("tool_a", {"x": 1, "y": 2})]),
        _ai([("tool_a", {"y": 2, "x": 1})]),
    ])
    assert react_llm.invoke.call_count == 2
    assert len(results) == 1


def test_different_arguments_are_executed():
    results, react_llm, tool = _run([
        _ai([("tool_a", {"hour": 20})]),
        _ai([("tool_a", {"hour": 21})]),
        _ai([]),
    ])
    assert react_llm.invoke.call_count == 3
    assert tool.invoke.call_count == 2
    assert len(results) == 2


def test_repeated_call_in_mixed_turn_reuses_result_and_continues():
    results, react_llm, tool = _run([
        _ai([("tool_a", {})]),
        _ai([("tool_a", {}), ("tool_b", {})]),
        _ai([]),
    ])
    assert react_llm.invoke.call_count == 3
    assert tool.invoke.call_count == 2  # tool_a no se re-ejecuta
    assert [r[0] for r in results] == ["tool_a", "tool_b"]
    # El LLM recibió un ToolMessage por cada tool_call del turno mixto.
    sent = react_llm.invoke.call_args_list[2].args[0]
    assert sum(1 for m in sent if m.type == "tool") == 3
