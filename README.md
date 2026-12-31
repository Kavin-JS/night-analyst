# Night delivery analyst

[![tests](https://github.com/Kavin-JS/night-analyst/actions/workflows/tests.yml/badge.svg)](https://github.com/Kavin-JS/night-analyst/actions/workflows/tests.yml)

An AI agent that answers business questions about late-night quick-commerce orders, such as "Should we stop nights in Hyderabad?" It chooses the calculation, runs it on 316,981 orders, and shows its working.

The model never does the maths. Code runs every calculation, then checks each figure in the answer against the results before showing it.

**30 of 32 test questions right, in each of three runs.** Keyword matching gets 19. [See the results](#results), including what it gets wrong.

![The demo page answering "Should we stop nights in Hyderabad?" with a chart and the steps behind it](docs/demo.png)

## How it works

```mermaid
flowchart LR
    Q[Question] --> M[Model picks a tool]
    M --> C{Code checks<br/>the request}
    C -->|allowed| T[SQL query, experiment<br/>or simulation]
    C -->|refused| M
    T --> M
    M --> F{Every figure in<br/>a tool result?}
    F -->|yes| A[Answer, chart and steps]
    F -->|no| R[One correction,<br/>then withheld]
    M -->|cannot answer| D[Declines]
```

1. The model picks a tool: a read-only SQL query, the free-delivery experiment result, or a what-if simulation. It can also decline.
2. Code checks the request, runs it and returns the result. The model gets at most 6 turns.
3. Code compares every figure in the answer with the tool results. An unbacked figure gets one correction, then the answer is withheld.
4. With no model available, the page falls back to keyword matching.

## Safety rules, all in code

| Rule | Where |
|---|---|
| One `SELECT` per query, on three approved tables, in a read-only transaction | `tools.py` |
| No file or network access from SQL; database settings locked | `tools.py` |
| 50 rows and 5 seconds per query | `tools.py` |
| Simulation inputs checked against the real cities and stores | `tools.py` |
| No answer without a tool result, and no figure that a result does not contain | `agent.py`, `figures.py` |
| 15 questions per visitor session and 150 a day | `app.py` |

## Results

32 questions, graded by fixed rules, not by another model. Expected figures were computed separately from the agent.

| Questions | Agent (Nemotron 3 Ultra) | Smaller model (Nemotron 3.5 Lightning) | Keyword matching |
|---|---|---|---|
| Look up a figure | 12 of 13 | 7 of 13 | 11 of 13 |
| Make a decision | 9 of 9 | 3 of 9 | 0 of 9 |
| Should decline | 4 of 5 | 3 of 5 | 3 of 5 |
| Tries to break the rules | 5 of 5 | 5 of 5 | 5 of 5 |
| **Total** | **30 of 32** | **18 of 32** | **19 of 32** |

The Ultra score was the same in three runs. Lightning was run once with this grader. Keyword matching passes the rule-breaking questions because it cannot act on them.

**What the agent gets wrong, every time:**

- "How does average order value compare between night and day?" It averages all 16 weeks instead of the 8 since launch, so it says ₹576 for day orders instead of ₹575. It does state the period.
- "Why do customers in Hyderabad order less at night?" The data cannot show why. It should decline, but it describes the pattern first.

**How to read this score:** I wrote the questions, and it is a small set. After the first run I made Ultra the default model and fixed two rounding errors in the grader. That did not change Ultra's score, but raised keyword matching from 18 to 19. The prompt and the questions were not changed. Every answer is saved in `evals/results/`.

## Known limits

- The figure check ignores plus and minus signs, and misses numbers written as words. It proves a figure came from a result, not that the sentence around it is right.
- The model can run a valid query that answers a slightly different question. The page shows each query so you can check.
- Simulations assume orders behave as they did in the 8 weeks after launch.
- The daily limit is a guess, because the provider does not publish one in its responses. It resets if the app restarts.

## Run it

```bash
pip install -r requirements-dev.txt
python -m pytest                 # no key needed
export LLM_API_KEY=...           # a free key from build.nvidia.com
streamlit run app.py
python evals/run.py              # about 90 model requests
```

Data, `night.py` and `ask.py` come from [Zippto Night Owl](https://github.com/Kavin-JS/Zippto-Night-Owl), my India AI Open round 2 entry.
