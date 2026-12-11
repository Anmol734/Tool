from intelligence import claude


def test_blank_key_never_calls_anthropic(monkeypatch):
    def post(*args, **kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(claude.requests, "post", post)
    text, err = claude.complete("brief", "  ")
    assert text is None
    assert "ANTHROPIC_API_KEY" in err


def test_error_text_does_not_repeat_the_key(monkeypatch):
    class Response:
        status_code = 400

        def json(self):
            return {"error": {"message": "rejected sk-ant-api03-secretvalue"}}

    monkeypatch.setattr(claude.requests, "post", lambda *args, **kwargs: Response())
    text, err = claude.complete("brief", "sk-ant-api03-secretvalue")
    assert text is None
    assert "sk-ant-api03-secretvalue" not in err
    assert "sk-…" in err


def test_text_blocks_are_the_brief_and_thinking_is_ignored(monkeypatch):
    class Response:
        status_code = 200

        def json(self):
            return {"content": [
                {"type": "thinking", "thinking": "spend might be $9,999"},
                {"type": "text", "text": "California had 8,000 establishments."},
            ]}

    captured = {}

    def post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return Response()

    monkeypatch.setattr(claude.requests, "post", post)
    text, err = claude.complete("brief", "sk-ant-api03-secretvalue", "claude-sonnet-5-5")
    assert err is None
    assert text == "California had 8,000 establishments."
    assert "9,999" not in text
    assert captured["url"].endswith("/v1/messages")
    assert captured["headers"]["x-api-key"] == "sk-ant-api03-secretvalue"
    assert "temperature" not in captured["json"]
    assert captured["json"]["model"] == "claude-sonnet-5-5"
