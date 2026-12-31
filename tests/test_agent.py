import json

import pytest

import agent
from figures import unsupported

NIGHT_LOSS = "SELECT avg(margin) AS m FROM orders WHERE band = 'night' AND week >= 9"


def say(text):
    return {"content": text}


def use(name, **args):
    return {"content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def script(*messages):
    """A stand-in model that replies with these messages in order."""
    replies = iter(messages)
    return lambda _: next(replies)


def test_answer_backed_by_a_tool_is_shown():
    r = agent.run("Loss per night order?", script(use("run_query", sql=NIGHT_LOSS), say("Each night order loses ₹21.52.")))
    assert (r.status, len(r.steps)) == ("answered", 1)


def test_invented_figure_is_blocked():
    r = agent.run("Loss?", script(use("run_query", sql=NIGHT_LOSS), say("It loses ₹5."), say("Honestly, ₹5.")))
    assert r.status == "blocked" and "5" not in r.text


def test_invented_figure_can_be_corrected():
    r = agent.run("Loss?", script(use("run_query", sql=NIGHT_LOSS), say("It loses ₹5."), say("It loses ₹21.52.")))
    assert r.status == "answered"


def test_answer_without_evidence_is_never_shown():
    r = agent.run("Poem?", script(say("Owls fly at night."), say("Owls still fly.")))
    assert r.status == "declined" and "Owls" not in r.text


def test_failed_tool_calls_are_not_evidence():
    r = agent.run("Loss?", script(use("run_query", sql="DROP TABLE orders"), say("Done."), say("Done.")))
    assert r.status == "declined" and "error" in r.steps[0]["result"]


def test_step_limit():
    r = agent.run("Loop", lambda _: use("run_query", sql=NIGHT_LOSS))
    assert (r.status, len(r.steps)) == ("gave_up", agent.MAX_STEPS)


def test_malformed_arguments_do_not_crash():
    bad = use("run_query")
    bad["tool_calls"][0]["function"]["arguments"] = "{oops"
    array = use("run_query")
    array["tool_calls"][0]["function"]["arguments"] = "[]"
    assert agent.run("Q", script(bad, array, use("decline", reason="Not in the data."))).text == "Not in the data."


def test_decline_cannot_carry_a_figure():
    r = agent.run("Q", script(use("decline", reason="Profit will be ₹99,000.")))
    assert r.status == "declined" and "99" not in r.text


def test_long_or_empty_questions_never_reach_the_model():
    for q in ("", "x" * (agent.MAX_QUESTION + 1)):
        assert agent.run(q, script()).status == "declined"


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(agent.ModelUnavailable):
        agent.run("Q")


@pytest.mark.parametrize("answer, ok", [
    ("Loses ₹21.52", True), ("Loses about ₹22", True), ("Loses ₹21.60", False), ("−₹21.52", True),
    ("₹6.32 lakh", True), ("₹6.3 lakh", True), ("₹6.32 crore", False), ("631,513 rupees", True), ("₹6,31,513", True),
    ("85.7%", True), ("86.7%", False), ("In week 12, 21.52", True), ("12%", False), ("₹12", False),
    ("On 2026-10-05 it was 21.52", True), ("1. First\n2. Second", True), ("SBEN01", True), ("over 8 weeks", True),
])
def test_figure_check(answer, ok):
    results = [{"rows": [{"m": -21.5219, "total": -631513, "share": 0.8572, "date": "2026-10-05"}]}]
    assert (unsupported(answer, results, ["SELECT 1 WHERE week = 12"]) == []) is ok
