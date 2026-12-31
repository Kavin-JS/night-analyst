import pytest

import night
import tools


def test_query_returns_known_answer():
    sql = "SELECT avg(margin) AS m FROM orders WHERE band = 'night' AND week >= 9"
    assert tools.run_query(sql)["rows"] == [{"m": pytest.approx(-21.52, abs=0.005)}]


@pytest.mark.parametrize("sql", [
    "DROP TABLE orders",
    "DELETE FROM orders",
    "UPDATE orders SET gmv = 0",
    "INSERT INTO orders SELECT * FROM orders",
    "COPY orders TO 'out.csv'",
    "SELECT count(*) FROM orders; DROP TABLE orders",
    "SET enable_external_access = true",
    "ATTACH 'x.db'",
    "SELECT 21.52",
    "SELECT * FROM 'data/users.parquet'",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT (SELECT max(content) FROM read_text('/etc/passwd')) FROM orders",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM frame",
    "SELECT nope FROM orders",
    "not sql",
    "",
    None,
])
def test_unsafe_or_broken_sql_is_refused(sql):
    with pytest.raises(tools.ToolError):
        tools.run_query(sql)
    assert tools.run_query("SELECT count(*) AS n FROM orders")["rows"] == [{"n": 316981}]


def test_slow_query_is_stopped(monkeypatch):
    monkeypatch.setattr(tools, "QUERY_SECONDS", 0.3)
    with pytest.raises(tools.ToolError, match="stopped"):
        tools.run_query("SELECT count(*) FROM orders a, orders b WHERE a.gmv < b.gmv")


def test_rows_are_capped():
    r = tools.run_query("SELECT * FROM orders")
    assert len(r["rows"]) == tools.MAX_ROWS and "first" in r["note"]


def test_simulation_matches_the_dashboard_calculation():
    r = tools.simulate_policy("none", {"Hyderabad": 4, "Gurugram": 4})
    assert r["total"] == {"profit_today": -631513, "profit_under_policy": 69344, "change": 700858}
    o, s, u = night.load()
    assert r["total_after_refunds"]["profit_today"] == round(night.simulate(o, u, s, refunds=True).profit.sum())


@pytest.mark.parametrize("args", [
    {"waiver": "double"}, {"close_stores": {"Delhi": 1}}, {"close_stores": {"Mumbai": 5}}, {"close_stores": {"Mumbai": -1}},
    {"close_stores": {"Mumbai": True}}, {"close_stores": [1]}, {"orders_kept_pct": 101}, {"orders_kept_pct": "50"}, {"budget": 1},
])
def test_bad_policies_are_refused(args):
    with pytest.raises(tools.ToolError):
        tools.call("simulate_policy", args)


def test_experiment_matches_the_published_lift():
    r = tools.experiment_result()["Frequency: night orders per user"]
    assert r["difference_pct_of_control"] == 14.85 and r["significant"]


def test_unknown_tool_is_refused():
    with pytest.raises(tools.ToolError):
        tools.call("run_python", {})
