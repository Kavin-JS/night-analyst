import pathlib

from streamlit.testing.v1 import AppTest

import agent
import tools


def page():
    return AppTest.from_file(str(pathlib.Path(__file__).parent.parent / "app.py"), default_timeout=60).run()


def test_page_falls_back_to_keywords_without_a_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    at = page()
    at.text_input[0].set_value("margin per night order")
    at.button[0].click().run()
    assert not at.exception and "keyword matching" in at.info[0].value and len(at.dataframe) == 1


def test_page_shows_the_agent_answer(monkeypatch):
    monkeypatch.setattr(agent, "run", lambda q: agent.Reply("answered", "Backed answer", [{"tool": "experiment_result", "args": {}, "result": {}}]))
    at = page()
    at.text_input[0].set_value("anything")
    at.button[0].click().run()
    assert not at.exception and at.success[0].value == "Backed answer" and len(at.expander) == 1


def test_page_charts_a_simulation_and_tables_a_query(monkeypatch):
    steps = [{"tool": "run_query", "args": {"sql": "SELECT 1 AS n FROM stores LIMIT 1"}, "result": {"rows": [{"n": 1}]}},
             {"tool": "simulate_policy", "args": {"waiver": "none"}, "result": tools.simulate_policy("none")},
             {"tool": "simulate_policy", "args": {"waiver": "bad"}, "result": {"error": "waiver must be current, none or all."}}]
    monkeypatch.setattr(agent, "run", lambda q: agent.Reply("answered", "Backed answer", steps))
    at = page()
    at.text_input[0].set_value("anything")
    at.button[0].click().run()
    assert not at.exception and len(at.dataframe) == 2 and len(at.get("arrow_vega_lite_chart") or at.get("vega_lite_chart")) == 1
