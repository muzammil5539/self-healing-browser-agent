# self-healing-browser-agent

A small browser agent, written in Python with Playwright, that:

1. **learns a task once** with an LLM choosing each step,
2. **replays it with no LLM calls**, from a saved list of stable selectors,
3. **repairs itself when the website changes**, first with free attribute matching and only then with one focused LLM call,
4. **remembers the repair**, so the next run is free again,
5. **logs LLM calls, tokens and estimated cost for every run**, so the difference between learning, replaying and repairing is visible.

(Results and a recording are added below once CI has run.)
