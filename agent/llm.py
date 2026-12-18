"""LLM access with token and cost accounting.

Two backends share one interface:
  * MockLLM   - offline and free. A small rule-based stand-in that reads the
                same structured page snapshot. It counts the tokens of the
                exact prompt a real model would get, so the cost numbers in
                the demo show what a real run would cost.
  * OpenAICompatLLM - any OpenAI-compatible chat API (OpenAI, OpenRouter,
                Groq, or a local Ollama server). Chosen with LLM_PROVIDER=openai.
"""
import json
import os
import re
import urllib.request
from dataclasses import dataclass

from .snapshot import describe


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    price_in: float = 3.0    # USD per 1M input tokens (estimate, set LLM_PRICE_IN)
    price_out: float = 15.0  # USD per 1M output tokens (estimate, set LLM_PRICE_OUT)

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def cost(self) -> float:
        return (self.input_tokens * self.price_in + self.output_tokens * self.price_out) / 1_000_000


def decide_prompt(goal, params, url, elements, history) -> str:
    done = "\n".join(f"{n}. {h['intent']}" for n, h in enumerate(history, 1)) or "(none yet)"
    els = "\n".join(f"[{el['i']}] {describe(el)}" for el in elements)
    return f"""You control a web browser to finish a task.
Task: {goal}
Parameters you may use as placeholders in "value": {", ".join("{" + k + "}" for k in params)}
Never write a parameter's real value; always write the placeholder.
Steps done so far:
{done}
Current page: {url}
Elements on the page:
{els}
Reply with one JSON object and nothing else:
{{"action": "fill" | "click" | "extract" | "done", "index": <element number>, "value": "<text or placeholder, for fill>", "intent": "<short description of the step, like: Fill the username field>"}}
Use "extract" on a list element once the page shows the data the task asks for. That ends the task."""


def locate_prompt(intent, old, elements) -> str:
    els = "\n".join(f"[{el['i']}] {describe(el)}" for el in elements)
    return f"""A saved browser step no longer matches the page, because the page changed.
Find the element that does the same job now.
Step: {intent}
The element when the step was learned: {describe(old)}
Elements on the page now:
{els}
Reply with one JSON object and nothing else: {{"index": <element number>}}, or {{"index": null}} if nothing fits."""


def parse_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError(f"LLM reply had no JSON: {text[:200]!r}")
    return json.loads(match.group(0))


def count_tokens(text: str) -> int:
    return max(1, len(text) // 4)  # rough rule of thumb: ~4 characters per token


class LLM:
    def __init__(self):
        self.usage = Usage(
            price_in=float(os.environ.get("LLM_PRICE_IN", 3.0)),
            price_out=float(os.environ.get("LLM_PRICE_OUT", 15.0)),
        )

    def decide(self, goal, params, url, elements, history) -> dict:
        prompt = decide_prompt(goal, params, url, elements, history)
        ctx = {"params": params, "elements": elements, "history": history}
        return parse_json(self._ask("decide", prompt, ctx))

    def locate(self, intent, old, elements) -> int | None:
        prompt = locate_prompt(intent, old, elements)
        ctx = {"intent": intent, "old": old, "elements": elements}
        return parse_json(self._ask("locate", prompt, ctx)).get("index")

    def _ask(self, kind, prompt, ctx) -> str:
        raise NotImplementedError


class MockLLM(LLM):
    """Deterministic stand-in so the demo runs offline with no API key."""

    name = "mock"
    SYNONYMS = {"login": ["login", "log in", "sign in", "signin"], "logout": ["logout", "log out", "sign out"]}
    FILLER = {"click", "the", "a", "an", "button", "field", "fill", "link", "open", "extract", "list", "of", "items", "like"}

    def _ask(self, kind, prompt, ctx) -> str:
        reply = json.dumps(self._decide(**ctx) if kind == "decide" else {"index": self._locate(**ctx)})
        self.usage.calls += 1
        self.usage.input_tokens += count_tokens(prompt)
        self.usage.output_tokens += count_tokens(reply)
        return reply

    def _decide(self, params, elements, history):
        fields = [e for e in elements if e["kind"] == "element" and e.get("field")]
        # 1. Fill an empty field whose name/label/placeholder/type names a parameter.
        for el in fields:
            if el["filled"]:
                continue
            words = " ".join(el.get(k, "") for k in ("name", "id", "placeholder", "label", "type")).lower()
            for key in params:
                if key.lower() in words:
                    return {"action": "fill", "index": el["i"], "value": "{" + key + "}", "intent": f"Fill the {key} field"}
        # 2. Fields are filled: press the submit button.
        if any(e["filled"] for e in fields):
            for el in elements:
                if el["kind"] == "element" and el.get("type") == "submit":
                    label = el.get("value") or el.get("text") or "submit"
                    return {"action": "click", "index": el["i"], "intent": f"Click the {label} button"}
        # 3. Open a link whose text is one of the parameter values.
        clicked = {h.get("target_text", "").lower() for h in history if h["action"] == "click"}
        values = {str(v).lower() for v in params.values()}
        for el in elements:
            text = el.get("text", "").lower()
            if el["kind"] == "element" and el["tag"] == "a" and text in values and text not in clicked:
                return {"action": "click", "index": el["i"], "intent": f"Open the '{el['text']}' link"}
        # 4. Extract the biggest repeated list on the page.
        lists = sorted((e for e in elements if e["kind"] == "list"), key=lambda e: -e["count"])
        if lists and history:
            el = lists[0]
            return {"action": "extract", "index": el["i"], "intent": f"Extract the list of items like '{el['text'][:40]}'"}
        return {"action": "done", "intent": "Nothing left to do"}

    def _locate(self, intent, old, elements):
        words = [w for w in re.findall(r"[a-z]+", intent.lower()) if w not in self.FILLER]
        terms = set(words)
        for w in words:
            terms.update(self.SYNONYMS.get(w, []))
        best, best_score = None, 0
        for el in elements:
            if el["kind"] != old.get("kind"):
                continue
            hay = " ".join(str(el.get(k, "")) for k in ("text", "value", "aria", "placeholder", "name", "label")).lower()
            score = sum(1 for t in terms if t in hay)
            if score > best_score:
                best, best_score = el["i"], score
        return best


class OpenAICompatLLM(LLM):
    """Any OpenAI-compatible /chat/completions endpoint."""

    name = "openai"

    def __init__(self, base_url=None, api_key=None, model=None):
        super().__init__()
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "")
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")

    def _ask(self, kind, prompt, ctx) -> str:
        body = json.dumps({
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "user", "content": prompt}],
        }).encode()
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
        usage = data.get("usage") or {}
        self.usage.calls += 1
        self.usage.input_tokens += usage.get("prompt_tokens", count_tokens(prompt))
        text = data["choices"][0]["message"]["content"]
        self.usage.output_tokens += usage.get("completion_tokens", count_tokens(text))
        return text


def make_llm() -> LLM:
    provider = os.environ.get("LLM_PROVIDER", "mock").lower()
    if provider == "mock":
        return MockLLM()
    if provider in ("openai", "openai-compatible", "ollama"):
        return OpenAICompatLLM()
    raise ValueError(f"Unknown LLM_PROVIDER {provider!r}; use 'mock' or 'openai'")
