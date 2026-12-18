"""Fast tests that need no browser."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from agent.llm import MockLLM, OpenAICompatLLM, Usage, parse_json
from agent.locators import candidates, match_fingerprint
from agent.store import Store

USERNAME_V1 = {"kind": "element", "tag": "input", "type": "text", "id": "username", "name": "username",
               "placeholder": "Username", "label": "Username", "field": True, "filled": False, "i": 0}
USERNAME_V2 = {"kind": "element", "tag": "input", "type": "text", "id": "user-field", "name": "username",
               "placeholder": "Username", "label": "Your username", "field": True, "filled": False, "i": 0}
PASSWORD_V2 = {"kind": "element", "tag": "input", "type": "password", "id": "pass-field", "name": "password",
               "placeholder": "Password", "label": "Password", "field": True, "filled": False, "i": 1}
LOGIN_V1 = {"kind": "element", "tag": "input", "type": "submit", "id": "login-btn", "value": "Login", "i": 2}
SIGNIN_V2 = {"kind": "element", "tag": "button", "type": "submit", "text": "Sign in", "i": 2}


def test_candidates_prefer_stable_attributes():
    assert candidates(USERNAME_V1)[0] == 'input[id="username"]'
    assert 'input[name="username"]' in candidates(USERNAME_V1)
    generated = dict(USERNAME_V1, id="field-83921")
    assert not any("83921" in c for c in candidates(generated))


def test_rule_repair_finds_renamed_field():
    assert match_fingerprint(USERNAME_V1, [USERNAME_V2, PASSWORD_V2, SIGNIN_V2]) is USERNAME_V2


def test_rule_repair_gives_up_on_redesigned_button():
    # Different tag, text and id: no safe guess, so the LLM gets asked.
    assert match_fingerprint(LOGIN_V1, [USERNAME_V2, PASSWORD_V2, SIGNIN_V2]) is None


def test_mock_llm_locates_button_by_meaning_and_counts_tokens():
    llm = MockLLM()
    index = llm.locate("Click the Login button", LOGIN_V1, [USERNAME_V2, PASSWORD_V2, SIGNIN_V2])
    assert index == 2
    assert llm.usage.calls == 1 and llm.usage.input_tokens > 50


def test_mock_llm_fills_with_placeholders_not_secrets():
    llm = MockLLM()
    choice = llm.decide("log in", {"username": "demo", "password": "s3cret"}, "http://x", [USERNAME_V2, PASSWORD_V2, SIGNIN_V2], [])
    assert choice == {"action": "fill", "index": 0, "value": "{username}", "intent": "Fill the username field"}


def test_cost_estimate():
    assert Usage(input_tokens=1_000_000, output_tokens=0, price_in=3, price_out=15).cost == 3.0


def test_parse_json_ignores_chatter():
    assert parse_json('Sure! {"index": 4} hope that helps') == {"index": 4}


def test_store_versions_workflows(tmp_path):
    store = Store(tmp_path / "a.db")
    assert store.get_workflow("t") is None
    assert store.save_workflow("t", [{"a": 1}]) == 1
    assert store.save_workflow("t", [{"a": 2}]) == 2
    assert store.get_workflow("t") == {"version": 2, "steps": [{"a": 2}]}


def test_openai_compatible_client_against_fake_server():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["auth"] = self.headers["Authorization"]
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            out = json.dumps({"choices": [{"message": {"content": '{"index": 2}'}}],
                              "usage": {"prompt_tokens": 120, "completion_tokens": 6}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        llm = OpenAICompatLLM(base_url=f"http://127.0.0.1:{server.server_address[1]}/v1", api_key="k", model="m")
        llm_index = llm.locate("Click the Login button", LOGIN_V1, [USERNAME_V2, PASSWORD_V2, SIGNIN_V2])
    finally:
        server.shutdown()
    assert llm_index == 2
    assert seen["path"] == "/v1/chat/completions" and seen["auth"] == "Bearer k"
    assert seen["body"]["model"] == "m" and "Click the Login button" in seen["body"]["messages"][0]["content"]
    assert (llm.usage.calls, llm.usage.input_tokens, llm.usage.output_tokens) == (1, 120, 6)
