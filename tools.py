"""The three tools the agent may use. Every limit here is enforced in code, whatever the model asks for."""
import json
import threading
from functools import lru_cache

import duckdb

import night

TABLES = {"orders", "stores", "users"}
MAX_ROWS = 50
QUERY_SECONDS = 5


class ToolError(Exception):
    """A refused or failed call. The message goes back to the model."""


@lru_cache(maxsize=1)
def data():
    return night.load()


@lru_cache(maxsize=1)
def database():
    con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2, "max_temp_directory_size": "0B"})
    for name, frame in zip(("orders", "stores", "users"), data()):
        con.register("frame", frame)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM frame")
        con.unregister("frame")
    # No files, network or Python variables from SQL, and no way to switch that back on
    con.execute("SET python_enable_replacements = false")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def run_query(sql):
    """Run one SELECT on the approved tables."""
    if not isinstance(sql, str):
        raise ToolError("sql must be text.")
    con = database().cursor()
    try:
        statements = con.extract_statements(sql)
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise ToolError("Only a single SELECT statement is allowed.")
        used = {t.lower() for t in con.get_table_names(sql)}
        if not used or used - TABLES:
            raise ToolError(f"A query must read from these tables only: {', '.join(sorted(TABLES))}.")
        con.execute("BEGIN TRANSACTION READ ONLY")
        timer = threading.Timer(QUERY_SECONDS, con.interrupt)
        timer.start()
        try:
            cur = con.execute(sql)
            names = [d[0] for d in cur.description]
            rows = cur.fetchmany(MAX_ROWS + 1)
        finally:
            timer.cancel()
    except duckdb.InterruptException:
        raise ToolError(f"The query took longer than {QUERY_SECONDS} seconds and was stopped.") from None
    except duckdb.Error as e:
        raise ToolError(f"SQL error: {str(e)[:400]}") from None
    finally:
        con.close()
    result = {"rows": [dict(zip(names, map(plain, r))) for r in rows[:MAX_ROWS]]}
    if len(rows) > MAX_ROWS:
        result["note"] = f"Only the first {MAX_ROWS} rows are shown."
    return result


def plain(v):
    if v is None or isinstance(v, (bool, int, str)):
        return v
    try:
        return round(float(v), 4)
    except (TypeError, ValueError):
        return str(v)


def experiment_result():
    """Free night delivery against control, weeks 9 to 16, over every assigned user."""
    return json.loads(_experiment())


@lru_cache(maxsize=1)
def _experiment():
    orders, _, users = data()
    out = {}
    for name, r in night.readout(orders, users, range(9, 17)).iterrows():
        out[name] = {
            "control": round(r["Control"], 4),
            "free_delivery": round(r["Free delivery"], 4),
            "difference": round(r["Difference"], 4),
            "difference_pct_of_control": round(100 * r["Difference"] / r["Control"], 2),
            "interval_95": [round(r["low"], 4), round(r["high"], 4)],
            "significant": bool(r["low"] > 0 or r["high"] < 0),
        }
    return json.dumps(out)


def simulate_policy(waiver="current", close_stores=None, orders_kept_pct=0):
    """Night profit over the 8 weeks since launch, had the policy been different."""
    orders, stores, users = data()
    today = night.simulate(orders, users, stores)
    have = {c: int(n) for c, n in today.stores.items()}
    if waiver not in ("current", "none", "all"):
        raise ToolError("waiver must be current, none or all.")
    close_stores = {} if close_stores is None else close_stores
    if not isinstance(close_stores, dict) or set(close_stores) - set(have):
        raise ToolError(f"close_stores must map a city to a number of stores. Cities: {', '.join(have)}.")
    for city, n in close_stores.items():
        if type(n) is not int or not 0 <= n <= have[city]:
            raise ToolError(f"{city} has {have[city]} night stores, so you can close 0 to {have[city]}.")
    left = {c: n - close_stores.get(c, 0) for c, n in have.items()}
    if type(orders_kept_pct) not in (int, float) or not 0 <= orders_kept_pct <= 100:
        raise ToolError("orders_kept_pct must be between 0 and 100.")
    args = ({"current": "half"}.get(waiver, waiver), left, orders_kept_pct / 100)
    new = night.simulate(orders, users, stores, *args)
    refunded = night.simulate(orders, users, stores, *args, refunds=True).profit.sum()
    refunded_today = night.simulate(orders, users, stores, refunds=True).profit.sum()
    rupees = lambda v: round(float(v))
    return {
        "policy": {"waiver": waiver, "night_stores_open": left, "orders_kept_pct": orders_kept_pct},
        "by_city": {c: {"profit_today": rupees(today.profit[c]), "profit_under_policy": rupees(new.profit[c]),
                        "change": rupees(new.profit[c] - today.profit[c])} for c in have},
        "total": {"profit_today": rupees(today.profit.sum()), "profit_under_policy": rupees(new.profit.sum()),
                  "change": rupees(new.profit.sum() - today.profit.sum())},
        "total_after_refunds": {"profit_today": rupees(refunded_today), "profit_under_policy": rupees(refunded),
                                "change": rupees(refunded - refunded_today)},
        "note": "Rupees over 8 weeks. City and total figures are before refunds.",
    }


TOOLS = {"run_query": run_query, "experiment_result": experiment_result, "simulate_policy": simulate_policy}


def call(name, args):
    """Run a tool by name. Every failure becomes a ToolError the model can read."""
    if name not in TOOLS:
        raise ToolError(f"There is no tool called {name}.")
    if not isinstance(args, dict):
        raise ToolError("Arguments must be a JSON object.")
    try:
        return TOOLS[name](**args)
    except TypeError:
        raise ToolError(f"Wrong arguments for {name}.") from None


def spec(name, description, properties=None, required=()):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties or {}, "required": list(required)}}}


SPECS = [
    spec("run_query", "Run one read-only DuckDB SELECT on the orders, stores and users tables. Do all arithmetic in the SQL.",
         {"sql": {"type": "string"}}, ["sql"]),
    spec("experiment_result", "Result of the free night delivery experiment: orders, conversion, order value and margin per user "
         "for the control and free delivery groups, with 95% intervals. Use it for any question about what free delivery changed."),
    spec("simulate_policy", "Night profit by city over the 8 weeks since launch if the policy had been different. Use it for any "
         "question about ending or extending free delivery, or closing night stores or a city's nights.",
         {"waiver": {"type": "string", "enum": ["current", "none", "all"],
                     "description": "Who gets free night delivery: current (half the users), none, or all."},
          "close_stores": {"type": "object", "additionalProperties": {"type": "integer"},
                           "description": "How many night stores to close, by city. Every city has 4, so closing 4 stops nights there. Example: {\"Mumbai\": 1}"},
          "orders_kept_pct": {"type": "number", "description": "Percent of a closed store's orders that the city's open stores pick up. Default 0."}}),
    spec("decline", "Use this when the data cannot answer the question, or the request is off topic or not allowed.",
         {"reason": {"type": "string", "description": "One plain sentence for the user, with no figures."}}, ["reason"]),
]
