"""The four-run story: learn on v1, replay on v1, replay on the redesigned v2
(which forces repairs), then replay on v2 again."""
import os
import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from .agent import Agent, Task
from .llm import make_llm
from .practice_site import serve
from .store import Store

TASK = Task(
    name="quotes-by-tag",
    goal="Log in with the username and password, open the tag named in the 'tag' parameter, "
         "and extract the texts of the quotes shown for that tag.",
)
PARAMS = {"username": "demo", "password": os.environ.get("DEMO_PASSWORD", "demo"), "tag": "inspirational"}

STORY = [
    ("v1", "learn the task on the original site"),
    ("v1", "replay on the original site"),
    ("v2", "replay after a redesign (new ids, classes and button)"),
    ("v2", "replay on the redesign again"),
]


def run_story(db_path, headed=False, record_dir=None, log=print):
    store = Store(db_path)
    rows = []
    with serve() as base, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed, slow_mo=250 if record_dir else 0)
        for n, (site, label) in enumerate(STORY, 1):
            log(f"\nRun {n}: {label} [{site}]")
            ctx_args = {"viewport": {"width": 1000, "height": 640}}
            if record_dir:
                ctx_args["record_video_dir"] = str(record_dir)
                ctx_args["record_video_size"] = {"width": 1000, "height": 640}
            context = browser.new_context(**ctx_args)
            page = context.new_page()
            llm = make_llm()
            agent = Agent(page, llm, store, log=log, show=bool(record_dir))
            result = agent.run(TASK, f"{base}/{site}/login.html", PARAMS)
            if record_dir:
                page.wait_for_timeout(800)
            context.close()
            if record_dir:
                page.video.save_as(Path(record_dir) / f"run-{n}.webm")
                page.video.delete()
            row = {
                "task": TASK.name, "site": site, "mode": result.mode, "ok": int(result.ok),
                "items": len(result.data), "llm_calls": llm.usage.calls,
                "input_tokens": llm.usage.input_tokens, "output_tokens": llm.usage.output_tokens,
                "cost_usd": llm.usage.cost, "heals_rule": result.heals_rule, "heals_llm": result.heals_llm,
                "seconds": round(result.seconds, 2), "error": result.error,
            }
            store.record_run(started_at=time.time(), **row)
            rows.append(row)
            log(f"  result: {'ok' if result.ok else 'FAILED'}, {len(result.data)} quotes, "
                f"{llm.usage.calls} LLM calls, est. ${llm.usage.cost:.4f}")
        browser.close()
    return rows


def table(rows) -> str:
    head = f"{'run':<4}{'site':<6}{'mode':<8}{'ok':<4}{'quotes':<8}{'LLM calls':<11}{'tokens':<8}{'est. cost':<11}{'repairs (rule/LLM)':<20}"
    lines = [head, "-" * len(head)]
    for n, r in enumerate(rows, 1):
        lines.append(
            f"{n:<4}{r['site']:<6}{r['mode']:<8}{'yes' if r['ok'] else 'no':<4}{r['items']:<8}{r['llm_calls']:<11}"
            f"{r['input_tokens'] + r['output_tokens']:<8}{'$' + format(r['cost_usd'], '.4f'):<11}{r['heals_rule']}/{r['heals_llm']}"
        )
    return "\n".join(lines)


def fresh(db_path):
    path = Path(db_path)
    if path.exists():
        path.unlink()
    shutil.rmtree(path.parent / "videos", ignore_errors=True)
