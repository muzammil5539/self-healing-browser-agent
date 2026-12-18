"""The agent: learn a browser task once, replay it for free, heal it when the page changes."""
import time
from dataclasses import dataclass, field

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from . import locators, snapshot

OVERLAY_JS = """(msg) => {
  let d = document.getElementById("agent-overlay");
  if (!d) {
    d = document.createElement("div");
    d.id = "agent-overlay";
    d.style.cssText = "position:fixed;left:0;right:0;bottom:0;padding:10px 14px;z-index:99999;" +
      "background:rgba(17,24,39,.92);color:#fff;font:15px/1.4 ui-monospace,monospace";
    document.body.appendChild(d);
  }
  d.textContent = msg;
}"""


@dataclass
class Task:
    name: str
    goal: str


@dataclass
class RunResult:
    mode: str  # "learn" or "replay"
    ok: bool = False
    data: list = field(default_factory=list)
    heals_rule: int = 0
    heals_llm: int = 0
    seconds: float = 0.0
    error: str = ""


def fill_params(value: str, params: dict) -> str:
    for key, val in params.items():
        value = value.replace("{" + key + "}", str(val))
    return value


class Agent:
    def __init__(self, page, llm, store, log=print, show=False, step_timeout_ms=2000, max_steps=12):
        self.page = page
        self.llm = llm
        self.store = store
        self.log = log
        self.show = show  # draw a caption bar and outlines, for recordings
        self.step_timeout_ms = step_timeout_ms
        self.max_steps = max_steps

    # ---- public -------------------------------------------------------
    def run(self, task: Task, start_url: str, params: dict, title: str = "") -> RunResult:
        start = time.time()
        workflow = self.store.get_workflow(task.name)
        result = RunResult(mode="replay" if workflow else "learn")
        self.page.goto(start_url)
        if title:
            self._caption(title, pause_ms=1200)
        try:
            if workflow:
                self._replay(task, workflow, params, result)
            else:
                self._learn(task, params, result)
            result.ok = len(result.data) > 0
            if not result.ok and not result.error:
                result.error = "no data extracted"
        except Exception as exc:  # keep the run record even when it fails
            result.error = f"{type(exc).__name__}: {exc}"
            self.log(f"  x {result.error}")
        result.seconds = time.time() - start
        self._caption(
            f"{'Done' if result.ok else 'Failed'}: {len(result.data)} quotes, {self.llm.usage.calls} LLM calls, "
            f"{result.heals_rule} repaired by rule, {result.heals_llm} by LLM", pause_ms=1500)
        return result

    # ---- learning: the LLM picks each step --------------------------------
    def _learn(self, task, params, result):
        steps, history = [], []
        for _ in range(self.max_steps):
            elements = snapshot.take(self.page)
            self._caption("Learning: asking the model for the next step...")
            choice = self.llm.decide(task.goal, params, self.page.url, elements, history)
            if choice.get("action") == "done":
                break
            el = elements[int(choice["index"])]
            step = {
                "action": choice["action"],
                "intent": choice.get("intent", choice["action"]),
                "value": choice.get("value", ""),
                "selector": locators.pick(self.page, el),
                "fingerprint": snapshot.fingerprint(el),
            }
            self.log(f"  + learned: {step['intent']}  [{step['selector']}]")
            data = self._perform(step, params, f"Learning: {step['intent']}")
            steps.append(step)
            history.append({"action": step["action"], "intent": step["intent"], "target_text": el.get("text", "")})
            if step["action"] == "extract":
                result.data = data
                break
        if result.data:
            version = self.store.save_workflow(task.name, steps)
            self.log(f"  saved workflow '{task.name}' v{version} ({len(steps)} steps)")

    # ---- replay: no LLM unless a step breaks --------------------------------
    def _replay(self, task, workflow, params, result):
        steps = workflow["steps"]
        for step in steps:
            caption = f"Replay: {step['intent']}"
            if not self._still_matches(step):
                how = self._heal(step, result)
                caption = f"Replay (repaired by {how}): {step['intent']}"
            else:
                self.log(f"  > replay: {step['intent']}  [{step['selector']}]")
            data = self._perform(step, params, caption)
            if step["action"] == "extract":
                result.data = data
        if result.heals_rule or result.heals_llm:
            version = self.store.save_workflow(task.name, steps)
            self.log(f"  saved repaired workflow '{task.name}' v{version}")

    def _still_matches(self, step) -> bool:
        loc = self.page.locator(step["selector"])
        try:
            loc.first.wait_for(state="attached", timeout=self.step_timeout_ms)
        except PlaywrightTimeout:
            return False
        n = loc.count()
        return n == 1 if step["fingerprint"]["kind"] == "element" else n >= 1

    def _heal(self, step, result):
        """Cheapest fix first: attribute matching (free), then one LLM call."""
        old_selector = step["selector"]
        self._caption(f"Page changed: saved selector {old_selector} is gone. Repairing...", pause_ms=1000)
        elements = snapshot.take(self.page)
        el = locators.match_fingerprint(step["fingerprint"], elements)
        how = "rule"
        if el is None:
            how = "LLM"
            index = self.llm.locate(step["intent"], step["fingerprint"], elements)
            if index is None or not 0 <= int(index) < len(elements):
                raise RuntimeError(f"could not repair step '{step['intent']}'")
            el = elements[int(index)]
        step["selector"] = locators.pick(self.page, el)
        step["fingerprint"] = snapshot.fingerprint(el)
        if how == "rule":
            result.heals_rule += 1
        else:
            result.heals_llm += 1
        self.log(f"  ~ healed by {how}: {step['intent']}  [{old_selector}] -> [{step['selector']}]")
        self._caption(f"Repaired by {how}: {step['intent']} -> {step['selector']}", pause_ms=1200)
        return how

    # ---- doing things ---------------------------------------------------
    def _perform(self, step, params, caption):
        loc = self.page.locator(step["selector"])
        self._caption(caption)
        if self.show:
            loc.evaluate_all("els => els.forEach(e => e.style.outline = '3px solid #f59e0b')")
            self.page.wait_for_timeout(500)
        if step["action"] == "fill":
            loc.fill(fill_params(step["value"], params))
        elif step["action"] == "click":
            before = self.page.url
            loc.click()
            try:  # most clicks here navigate; give the new page a moment to load
                self.page.wait_for_url(lambda url: url != before, timeout=1500)
            except PlaywrightTimeout:
                pass
            self.page.wait_for_load_state("load")
        elif step["action"] == "extract":
            return [t.strip() for t in loc.all_inner_texts()]
        else:
            raise ValueError(f"unknown action {step['action']!r}")
        return []

    def _caption(self, msg, pause_ms=0):
        if self.show:
            self.page.evaluate(OVERLAY_JS, msg)
            if pause_ms:
                self.page.wait_for_timeout(pause_ms)
