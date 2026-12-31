"""Demo page. Run: streamlit run app.py"""
import datetime
import os

import pandas as pd
import streamlit as st

import agent
import ask
import tools

DAILY_LIMIT = 150   # model questions a day across all visitors, to stay inside the free tier
SESSION_LIMIT = 15

st.set_page_config(page_title="Night delivery analyst", page_icon="🌙")
try:
    os.environ.setdefault("LLM_API_KEY", st.secrets["LLM_API_KEY"])
except (KeyError, FileNotFoundError):
    pass


@st.cache_resource
def usage():
    return {}


def allowed():
    """Count this question against both limits. False once either is used up."""
    today, used = datetime.date.today(), usage()
    mine = st.session_state.get("asked", 0)
    if mine >= SESSION_LIMIT or used.get(today, 0) >= DAILY_LIMIT:
        return False
    st.session_state.asked = mine + 1
    used[today] = used.get(today, 0) + 1
    return True


def keyword_answer(question):
    """The no-model fallback: keyword matching to SQL."""
    st.info("The language model is unavailable or today's free limit is used up, so this answer uses keyword matching.")
    found = ask.ask(question, tools.data()[0])
    if found is None:
        st.warning("Keyword matching can't answer that one. Try a measure such as margin, orders or refund rate.")
        return
    sql, _, table = found
    st.dataframe(table, hide_index=True)
    st.code(sql, language="sql")


def show_result(step):
    """A tool result as a table where it has rows, otherwise as raw JSON."""
    result = step["result"]
    if result.get("rows"):
        st.dataframe(result["rows"], hide_index=True)
        if "note" in result:
            st.caption(result["note"])
    elif step["tool"] == "simulate_policy" and "by_city" in result:
        st.dataframe(pd.DataFrame(result["by_city"]).T)
        st.json({k: v for k, v in result.items() if k != "by_city"})
    else:
        st.json(result)


def show_chart(steps):
    """Chart the last simulation, if the answer used one."""
    runs = [s["result"]["by_city"] for s in steps if s["tool"] == "simulate_policy" and "by_city" in s["result"]]
    if runs:
        st.caption("Night profit by city over 8 weeks, in rupees, before refunds")
        frame = pd.DataFrame(runs[-1]).T[["profit_today", "profit_under_policy"]]
        st.bar_chart(frame.rename(columns={"profit_today": "Today", "profit_under_policy": "Under this policy"}),
                     stack=False, color=["#9aa3c7", "#252f7a"], height=260)


st.title("Night delivery analyst")
st.write("Ask about Zippto's late-night orders. The agent picks the calculations, and code checks every figure before you see it.")
picked = st.pills("Try one", ["Should we stop nights in Hyderabad?", "Did free delivery pay for itself?",
                             "Which city loses the most per night order?", "What if nobody got free delivery?"])
with st.form("ask", border=False):
    typed = st.text_input("Your question", max_chars=agent.MAX_QUESTION)
    sent = st.form_submit_button("Ask")
question = typed.strip() if sent and typed.strip() else picked
if question:
    reply = None
    if allowed():
        try:
            with st.spinner("Checking the data"):
                reply = agent.run(question)
        except agent.ModelUnavailable:
            pass
    if reply is None:
        keyword_answer(question)
    else:
        show = st.success if reply.status == "answered" else st.warning
        show(reply.text.replace("$", r"\$"))
        show_chart(reply.steps)
        if reply.steps:
            st.subheader("How it got there")
        for i, step in enumerate(reply.steps, 1):
            with st.expander(f"Step {i}: {step['tool'].replace('_', ' ')}"):
                if "sql" in step["args"]:
                    st.code(step["args"]["sql"], language="sql")
                elif step["args"]:
                    st.json(step["args"])
                show_result(step)
st.caption("Data: Zippto Night Owl, from India AI Open round 2. Figures cover the 8 weeks since launch unless stated, before refunds.")
