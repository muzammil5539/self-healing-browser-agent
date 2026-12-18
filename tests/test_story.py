"""End-to-end: the four-run story against the bundled practice site."""
from agent.agent import Agent
from agent.demo import PARAMS, STORY, TASK
from agent.llm import MockLLM
from agent.practice_site import serve
from agent.store import Store


def test_learn_replay_and_self_heal(browser, tmp_path):
    store = Store(tmp_path / "agent.db")
    results = []
    with serve() as base:
        for site, _label in STORY:
            context = browser.new_context()
            llm = MockLLM()
            result = Agent(context.new_page(), llm, store, log=lambda *_: None).run(TASK, f"{base}/{site}/login.html", PARAMS)
            context.close()
            results.append((result, llm.usage.calls))

    (learn, learn_calls), (replay, replay_calls), (healed, heal_calls), (again, again_calls) = results
    expected = 4  # quotes tagged "inspirational" on the practice site
    assert [r.ok for r, _ in results] == [True] * 4, [r.error for r, _ in results]
    assert [len(r.data) for r, _ in results] == [expected] * 4
    assert learn.mode == "learn" and learn_calls >= 4  # the model chose every step
    assert replay.mode == "replay" and replay_calls == 0  # free replay
    assert (healed.heals_rule, healed.heals_llm, heal_calls) == (3, 1, 1)  # one LLM call fixed the redesign
    assert again_calls == 0 and again.heals_rule == again.heals_llm == 0  # the fix was remembered
    assert store.get_workflow(TASK.name)["version"] == 2


def test_wrong_password_is_reported_not_hidden(browser, tmp_path):
    store = Store(tmp_path / "agent.db")
    with serve() as base:
        page = browser.new_context().new_page()
        result = Agent(page, MockLLM(), store, log=lambda *_: None, max_steps=6).run(
            TASK, f"{base}/v1/login.html", dict(PARAMS, password="wrong"))
    assert not result.ok
    assert store.get_workflow(TASK.name) is None  # a failed run teaches nothing
