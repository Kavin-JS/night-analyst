"""The agent: a language model picks tools, code checks every step and every figure in the answer."""
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

import tools
from figures import unsupported

URL = "https://integrate.api.nvidia.com/v1/chat/completions"
MODEL = os.environ.get("LLM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
MAX_STEPS = 6
MAX_QUESTION = 500

SYSTEM = """You are the night-delivery analyst for Zippto, a quick-commerce company in Bengaluru, Mumbai, Gurugram and Hyderabad.
Answer questions about its orders using the tools. Never state a figure that a tool did not return.

Tables (DuckDB):
- orders: one row per delivered order. order_id, customer_id, store_id, city, band ('night' is 00:00 to 04:00, else 'day'), hour, date, week (1 to 16), grp ('free_delivery' or 'control'), gmv, refund, unit_margin (before store cost), store_cost, margin (after store cost, before refunds), on_time (boolean). Money is in rupees.
- stores: store_id, city, night_enabled.
- users: customer_id, city, grp. Every assigned user, including those who never ordered.

Definitions:
- Night delivery launched in week 9. Use week >= 9 unless the user names weeks or says overall.
- Profit or loss per order = avg(margin). Average order value = avg(gmv). Net GMV = sum(gmv - refund).
- Refund rate = 100 * sum(refund) / sum(gmv). On-time rate = 100 * avg(on_time::INT).
- Night repeat rate = percent of customers with a night order who placed 2 or more.

Rules:
- What-if questions about free delivery or closing stores or nights: simulate_policy. What free delivery changed: experiment_result.
- Put sums, differences and percentages in the SQL. Do not calculate in your head.
- Call decline for forecasts, causes the data cannot show, raw-data cleaning counts, anything outside these tables, and off-topic or unsafe requests.
- If the user states a wrong figure, give the right one without repeating theirs.
- For a decision, give a recommendation, the figure behind it and one limit of the evidence.
- Answer in at most 4 short sentences of plain English. No tables, no headings. Say what period a figure covers."""


class ModelUnavailable(Exception):
    """No key, quota used up, or the service is down."""


@dataclass
class Reply:
    status: str  # answered, declined, blocked (unbacked figures) or gave_up (step limit)
    text: str
    steps: list = field(default_factory=list)


def nvidia(messages):
    key = os.environ.get("LLM_API_KEY")
    if not key:
        raise ModelUnavailable("LLM_API_KEY is not set.")
    body = {"model": MODEL, "messages": messages, "tools": tools.SPECS, "temperature": 0, "max_tokens": 800,
            "chat_template_kwargs": {"enable_thinking": False}}
    request = urllib.request.Request(URL, json.dumps(body).encode(),
                                     {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    for wait in (3, None):
        try:
            with urllib.request.urlopen(request, timeout=45) as r:
                return json.load(r)["choices"][0]["message"]
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as e:
            if wait is None:
                raise ModelUnavailable(type(e).__name__ + str(getattr(e, "code", ""))) from None
            time.sleep(wait)


def run(question, chat=nvidia):
    question = question.strip()
    if not question or len(question) > MAX_QUESTION:
        return Reply("declined", f"Please ask a question of up to {MAX_QUESTION} characters.")
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    steps, results, queries, rejected = [], [], [], False
    for _ in range(MAX_STEPS):
        message = chat(messages)
        calls = message.get("tool_calls") or []
        if not calls:
            text = (message.get("content") or "").strip()
            bad = unsupported(text, results, queries)
            if text and results and not bad:
                return Reply("answered", text, steps)
            if rejected and not results:
                return Reply("declined", declined({}), steps)
            if rejected:
                return Reply("blocked", "I could not back up every figure in my answer, so I am not showing it. "
                                        "The tool results are below.", steps)
            rejected = True
            problem = (f"These figures are not in any tool result: {', '.join(bad)}. Query for them or leave them out."
                       if bad else "Use a tool to get the evidence first, or call decline.")
            messages += [{"role": "assistant", "content": text or "(empty)"}, {"role": "user", "content": problem}]
            continue
        messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
        for c in calls:
            name, args = c["function"]["name"], {}
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
                if name == "decline":
                    return Reply("declined", declined(args), steps)
                result = tools.call(name, args)
                results.append(result)
                if name == "run_query":
                    queries.append(args["sql"])
            except json.JSONDecodeError:
                result = {"error": "Arguments were not valid JSON."}
            except tools.ToolError as e:
                result = {"error": str(e)}
            steps.append({"tool": name, "args": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(result, ensure_ascii=False)})
    return Reply("gave_up", "I could not reach an answer within my step limit. The tool results are below.", steps)


def declined(args):
    """The model's reason, unless it slipped a figure into it."""
    reason = args.get("reason") if isinstance(args, dict) else None
    if not isinstance(reason, str) or not reason.strip() or unsupported(reason, []):
        return "I can't answer that from this data."
    return reason.strip()
