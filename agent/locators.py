"""Stable selectors, and matching an old element to the new page without an LLM."""
import re

# Ids like "ember123" or "a9f3c2e1" change between builds, so we don't trust them.
GENERATED_ID = re.compile(r"\d{3,}|^[a-f0-9]{8,}$|^:r")


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def candidates(el: dict) -> list[str]:
    """Selectors for an element, most stable first."""
    tag = el["tag"]
    if el["kind"] == "list":
        return [tag + "".join(f".{c}" for c in el["classes"])]
    out = []
    if el.get("testid"):
        out.append(f'[data-testid="{_q(el["testid"])}"]')
    if el.get("id") and not GENERATED_ID.search(el["id"]):
        out.append(f'{tag}[id="{_q(el["id"])}"]')
    for attr, key in (("name", "name"), ("aria-label", "aria"), ("placeholder", "placeholder"), ("value", "value")):
        if el.get(key):
            out.append(f'{tag}[{attr}="{_q(el[key])}"]')
    if el.get("text") and not el.get("field"):
        out.append(f'{tag}:text-is("{_q(el["text"])}")')
    if el.get("href"):
        out.append(f'{tag}[href="{_q(el["href"])}"]')
    return out


def pick(page, el: dict) -> str:
    """First candidate that finds exactly this element on the live page."""
    want = el["count"] if el["kind"] == "list" else 1
    for sel in candidates(el):
        if page.locator(sel).count() == want:
            return sel
    # Last resort: position among elements with the same tag (brittle, but honest).
    return f'{el["tag"]} >> nth={el.get("nth", 0)}'


# How much each matching attribute counts when re-finding an element.
WEIGHTS = {"testid": 4, "id": 3, "name": 3, "aria": 3, "placeholder": 3, "label": 2,
           "value": 2, "text": 3, "href": 2, "type": 1, "tag": 1}
MIN_SCORE = 3


def similarity(old: dict, new: dict) -> int:
    if old.get("kind") != new.get("kind"):
        return 0
    if old["kind"] == "list":
        score = 4 if old.get("text") == new.get("text") else 0
        return score + (1 if old.get("count") == new.get("count") else 0)
    return sum(w for k, w in WEIGHTS.items() if old.get(k) and old.get(k) == new.get(k))


def match_fingerprint(old: dict, elements: list[dict]) -> dict | None:
    """Free repair: find the element that still shares enough attributes with
    the old one. Returns None on no clear winner, so the caller can ask the LLM."""
    scored = sorted(((similarity(old, el), el) for el in elements), key=lambda x: -x[0])
    if not scored or scored[0][0] < MIN_SCORE:
        return None
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None  # a tie means we're guessing
    return scored[0][1]
