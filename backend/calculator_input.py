"""Calculator input and result checks.

Calculator has no text field. Digits and operators are the labelled buttons.
A calculation is successful only when the display matches the requested result.
"""

import re

_OPS = {
    "plus": "+",
    "add": "+",
    "added": "+",
    "minus": "-",
    "subtract": "-",
    "times": "*",
    "multiplied": "*",
    "multiplied by": "*",
    "multiply": "*",
    "x": "*",
    "divided": "/",
    "divided by": "/",
    "divide": "/",
    "over": "/",
}
_BUTTONS = {
    "0": "0",
    "1": "1",
    "2": "2",
    "3": "3",
    "4": "4",
    "5": "5",
    "6": "6",
    "7": "7",
    "8": "8",
    "9": "9",
    ".": "Point",
    "+": "Add",
    "-": "Subtract",
    "*": "Multiply",
    "x": "Multiply",
    "×": "Multiply",
    "/": "Divide",
    "÷": "Divide",
    "=": "Equals",
}


def _plain(text: str) -> str:
    return " ".join(str(text or "").lower().replace(",", " ").split())


def calculator_keys(text: str) -> list:
    """Map typed Calculator input onto button titles. Unknown characters are refused."""
    keys = []
    for char in str(text or "").replace(" ", ""):
        title = _BUTTONS.get(char) or _BUTTONS.get(char.lower())
        if not title:
            return []
        keys.append(title)
    return keys


def display_number(text: str):
    cleaned = (
        str(text or "")
        .replace("\u200e", "")
        .replace("\u200f", "")
        .replace(",", "")
        .replace(" ", "")
    )
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    value = match.group(0)
    return float(value) if "." in value else int(value)


def calculator_display(observations) -> str:
    """The current Calculator value is the lowest numeric line in the display."""
    rows = []
    for item in observations or []:
        if not isinstance(item, dict):
            continue
        number = display_number(item.get("text"))
        if number is None:
            continue
        try:
            top = int(item.get("y") or 0)
        except (TypeError, ValueError):
            top = 0
        rows.append((top, str(number)))
    if not rows:
        return ""
    rows.sort()
    return rows[-1][1]


def expected_result(text: str):
    cleaned = _plain(text).replace("×", "*").replace("÷", "/")
    match = re.search(
        r"(-?\d+(?:\.\d+)?)\s*(multiplied by|times|plus|minus|divided by|[*x/+-])\s*(-?\d+(?:\.\d+)?)",
        cleaned,
    )
    if not match:
        typed = re.search(r"(-?\d+(?:\.\d+)?)([*x/+-])(-?\d+(?:\.\d+)?)", cleaned.replace(" ", ""))
        if not typed:
            return None
        left, op, right = typed.group(1), typed.group(2), typed.group(3)
    else:
        left, op, right = match.group(1), match.group(2), match.group(3)
    op = _OPS.get(op, op)
    if op == "x":
        op = "*"
    first = float(left)
    second = float(right)
    if op == "+":
        value = first + second
    elif op == "-":
        value = first - second
    elif op == "*":
        value = first * second
    elif op == "/":
        if second == 0:
            return None
        value = first / second
    else:
        return None
    if value == int(value):
        return int(value)
    return value


def display_matches(display: str, expected) -> bool:
    if expected is None:
        return False
    shown = display_number(display)
    if shown is None:
        return False
    return abs(float(shown) - float(expected)) < 1e-9


def pointer_result(plan, data, owner: str = "") -> str:
    from input_control import input_result

    plan = plan or {}
    data = data or {}
    code = data.get("code") or "failed"
    detail = str(data.get("detail") or "")[:240]
    name = str(plan.get("name") or plan.get("subject") or "")
    if name.lower() == "calculator" and code in {"clicked", "entered"}:
        return calculator_result(detail, owner, plan.get("text") or "")
    return input_result(code, plan.get("subject", ""), data.get("elements"), detail)


def calculator_result(display: str, request: str = "", acted: str = "") -> str:
    shown = display_number(display)
    expected = expected_result(request) or expected_result(acted)
    if shown is None:
        return (
            "The Calculator display could not be read. "
            "Do not claim the calculation succeeded."
        )
    if expected is None:
        return f"The Calculator display shows {shown}. Say only that value."
    if display_matches(str(shown), expected):
        return (
            f"The Calculator display shows {shown}. "
            f"That matches the requested result {expected}."
        )
    return (
        f"The Calculator display shows {shown}. "
        f"The requested result was {expected}. "
        "Do not claim the calculation succeeded."
    )
