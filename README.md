# self-healing-browser-agent

A small browser agent in Python and Playwright. It **learns a task once** with an LLM, **replays it with no LLM calls**, **repairs itself when the website changes**, and **remembers the repair** so the next run is free again. Every run logs its LLM calls, tokens and estimated cost.

![Learning on the original site, then repairing itself on the redesigned site](docs/demo.gif)

## Quick start (Linux)

```bash
pip install -r requirements.txt && python -m playwright install --with-deps chromium
python -m agent demo --fresh          # add --headed to watch the browser
```

No API key is needed: by default a free offline stand-in plays the LLM's part (see "The LLM" below).

## What the demo shows

The repo ships a tiny practice site in two versions. `site/v1` is the original. `site/v2` is a redesign of the same site: new ids, new classes, a `<button>Sign in</button>` where `<input value="Login">` used to be, and quotes moved from `span.text` into `p.quote-body`. The task is: log in, open the "inspirational" tag, extract the quotes.

The demo runs the same task four times:

```
run site  mode    ok  quotes  LLM calls  tokens  est. cost  repairs (rule/LLM)
-------------------------------------------------------------------------------
1   v1    learn   yes 4       5          1443    $0.0056    0/0
2   v1    replay  yes 4       0          0       $0.0000    0/0
3   v2    replay  yes 4       1          159     $0.0005    3/1
4   v2    replay  yes 4       0          0       $0.0000    0/0
```

1. **Learn:** the LLM picks each of the 5 steps. The agent turns each chosen element into a stable selector and saves the path.
2. **Replay:** the saved path runs with zero LLM calls.
3. **Site changed:** 4 of the 5 saved selectors break. Three are repaired for free by attribute matching (the username field still has `name="username"`, the quotes still have the same text). The login button changed tag, text and id, so the agent makes **one** small LLM call for that step alone. The repaired path is saved as version 2.
4. **Replay again:** back to zero LLM calls on the new design.

Full step-by-step output: [docs/demo-output.txt](docs/demo-output.txt).

## How it works

**Snapshot** (`agent/snapshot.py`). Instead of sending raw HTML to a model, the agent reads the page into a short numbered list: inputs, buttons and links with the attributes selectors can be built from, plus "lists", meaning groups of repeated text blocks that share a tag and classes. This keeps prompts small (a few hundred tokens) and gives the model indexes to point at instead of selectors to invent.

**Stable selectors** (`agent/locators.py`). For the element the model picked, the agent tries candidates from most to least stable (`data-testid`, a non-generated `id`, `name`, `aria-label`, `placeholder`, exact text, `href`) and keeps the first one that matches exactly that element on the live page. Each saved step also keeps a fingerprint of the element: its tag, type, name, label, text and so on.

**Replay and repair** (`agent/agent.py`). On replay, each step first checks that its selector still finds the element. If not, repair goes cheapest first: score every element on the new page against the saved fingerprint, and accept a clear winner. Only when there is no clear winner (or a tie, which would be a guess) does the agent ask the LLM, with a narrow prompt: "this step used to do X on this element, which element does it now?" The repaired selector and fingerprint replace the old ones, so the fix is learned.

**Storage** (`agent/store.py`). SQLite holds versioned workflows and a `runs` table (mode, success, items, LLM calls, tokens, cost, repairs by rule and by LLM, time). It is plain SQL, so moving to Postgres means changing the connection. `python -m agent report` prints recent runs.

**Secrets stay out of the path.** The model writes `{password}` as the value, never the password itself, and the agent fills in parameters at run time. A failed run (wrong password, no data) saves nothing.

## The LLM

`LLM_PROVIDER` picks the backend:

| Value | What it does |
|---|---|
| `mock` (default) | Offline and free. A small rule-based stand-in reads the same snapshot and answers in the same JSON format. It counts the tokens of the exact prompt a real model would get, so the cost column is a fair estimate. |
| `openai` | Any OpenAI-compatible chat API: OpenAI, OpenRouter, Groq, or a local Ollama server. Set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`. |

Costs are estimates at `LLM_PRICE_IN` / `LLM_PRICE_OUT` USD per million tokens (defaults 3 and 15). With a real provider, token counts come from the API's own usage numbers.

Example with a local model, no key or cost:

```bash
LLM_PROVIDER=openai LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=qwen2.5:7b python -m agent demo --fresh
```

## Tests

```bash
python -m pytest -q
```

Unit tests (selectors, fingerprint repair, mock LLM, cost maths, storage, and the OpenAI-compatible client against a local fake server) need no browser. Two end-to-end tests run the whole four-run story and a wrong-password run in headless Chromium, and are skipped where no browser is installed. CI runs all of them, then records the demo GIF.

## Limits and next steps

- The learned path is tied to the values it was learned with: replaying for a different tag would need the link step to be templated from the parameter.
- Repair handles changed selectors on the same flow. A changed flow (a new step, a pop-up) would need the agent to fall back to learning mode from the failing step.
- The `openai` backend is tested against a local fake server in CI, not yet against a live model.
- Next: track per-step success rates so selectors that keep breaking get replaced before they fail, and run repaired paths in a "shadow" check before trusting them.
