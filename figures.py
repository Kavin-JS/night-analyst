"""Check that every figure in an answer came from a tool."""
import re
import unicodedata

SCALE = {"lakh": 1e5, "lakhs": 1e5, "crore": 1e7, "crores": 1e7, "k": 1e3, "thousand": 1e3, "million": 1e6}
NUMBER = re.compile(r"(?<![A-Za-z\d.])(₹\s*)?[-+]?\s*(₹\s*)?(\d[\d,]*(?:\.\d+)?)\s*(%|percent\b|(?:lakhs?|crores?|thousand|million|k)\b)?", re.I)
# Fixed facts of the dataset that may be stated plainly: hours 00:00 to 04:00, launch in week 9,
# 8 weeks since launch, 16 weeks in all, 95% intervals
CONTEXT = {0, 4, 8, 9, 16}


def figures(text):
    """Yield (as written, value, half of the last digit shown, is money or percent)."""
    text = unicodedata.normalize("NFKC", text).replace("−", "-")
    text = re.sub(r"(?m)^\s*\d+[.)]\s", "", text)  # list numbering
    for m in NUMBER.finditer(text):
        digits, unit = m[3].rstrip(",").replace(",", ""), (m[4] or "").lower()
        scale = SCALE.get(unit, 1)
        decimals = len(digits.partition(".")[2])
        yield m[0].strip(), float(digits) * scale, 0.5 * 10 ** -decimals * scale, bool(m[1] or m[2] or unit)


def matches(value, half, known):
    """True if value is known rounded to the digits shown. Signs are ignored: "a loss of 21.52" is -21.52."""
    return any(abs(value - abs(k)) <= half * 1.001 for k in known)


def numbers_in(result):
    """Every number in a tool result, with fractions also as percentages."""
    if isinstance(result, bool) or result is None:
        return []
    if isinstance(result, (int, float)):
        return [result, result * 100] if 0 < abs(result) < 1 else [result]
    if isinstance(result, dict):
        result = result.values()
    elif not isinstance(result, list):
        return []
    return [n for v in result for n in numbers_in(v)]


def dates_in(result):
    return set(re.findall(r"\d{4}-\d\d-\d\d", str(result)))


def unsupported(answer, results, queries=()):
    """Figures in the answer that no tool result backs."""
    for d in dates_in(results):
        answer = answer.replace(d, "")
    known = [n for r in results for n in numbers_in(r)]
    # Week and hour numbers the query filtered on may be repeated, but not as money or a percentage
    filters = CONTEXT | {int(n) for q in queries for n in re.findall(r"\b\d{1,2}\b", q) if int(n) <= 24}
    return [shown for shown, value, half, unit in figures(answer)
            if not matches(value, half, known) and not (value in filters and not unit) and shown != "95%"]
