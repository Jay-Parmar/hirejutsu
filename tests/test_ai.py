import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
import requests
import yaml
from fakes import CLAUDE_URL, FakeClient, claude_reply, claude_scorer

from hirejutsu import ai, usage
from hirejutsu.config import Config, template
from hirejutsu.errors import ConfigError, HirejutsuError
from hirejutsu.models import Job, Match, Profile
from hirejutsu.store import Store

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
NOW = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)
PROFILE = Profile(text="Python developer with five years of Django")


class HeaderClient(FakeClient):
    """FakeClient that also remembers the headers of the last request."""

    def post_json(self, url, payload, headers=None):
        self.headers = headers
        return super().post_json(url, payload, headers)


@pytest.fixture(autouse=True)
def api_keys(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def settings(**values):
    return ai.load_settings(Config({"ai": values}, Path(".")))


def saved_matches(store, *scores):
    """One saved job per heuristic score, returned as matches."""
    jobs = [Job("demo", str(n), f"Engineer {n}", f"Company {n}", f"https://x/{n}", description="D" * 50)
            for n in range(len(scores))]
    store.upsert_jobs(jobs, NOW)
    return [Match(job, score, ["Skills: python"]) for job, score in zip(store.find_jobs(), scores)]


def test_settings_default_to_anthropic_and_off():
    defaults = settings()
    assert defaults["enabled"] is False
    assert defaults["borderline_margin"] is None
    assert (defaults["provider"], defaults["model"], defaults["base_url"], defaults["api_key_env"]) == (
        "anthropic", "claude-haiku-5-5", "https://api.anthropic.com", "ANTHROPIC_API_KEY",
    )


@pytest.mark.parametrize("margin", [-0.01, 1.01, True, False, "0.1", float("nan"), float("inf")])
def test_invalid_borderline_margin(margin):
    with pytest.raises(ConfigError, match="ai.borderline_margin"):
        settings(borderline_margin=margin)


def test_settings_fill_in_openai_defaults():
    openai = settings(provider="openai")
    assert (openai["model"], openai["base_url"], openai["api_key_env"]) == (
        "gpt-5-mini", "https://api.openai.com/v1", "OPENAI_API_KEY",
    )


def test_settings_keep_values_from_the_config():
    ollama = settings(provider="openai", base_url="http://localhost:11434/v1", model="llama3.1", candidates=12)
    assert (ollama["base_url"], ollama["model"], ollama["candidates"]) == ("http://localhost:11434/v1", "llama3.1", 12)


def test_starter_config_has_the_ai_section_off():
    section = yaml.safe_load(template())["ai"]
    assert section == {key: ai.AI_DEFAULTS[key] for key in section}
    assert section["enabled"] is False


def test_ai_client_uses_the_ai_timeout():
    assert ai.make_client(settings(timeout=300)).timeout == 300


def test_ask_anthropic_sends_a_messages_request():
    client = HeaderClient({CLAUDE_URL: claude_reply("Hello")})
    assert ai.ask("Be brief.", "Hi", settings(), client) == "Hello"
    assert client.calls[0][3] == {
        "model": "claude-haiku-5-5",
        "max_tokens": 16000,
        "system": "Be brief.",
        "messages": [{"role": "user", "content": "Hi"}],
    }
    assert client.headers == {"x-api-key": "sk-ant-test", "anthropic-version": "2023-06-01"}


def test_ask_anthropic_skips_thinking_blocks():
    reply = {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "OK"}], "stop_reason": "end_turn"}
    assert ai.ask("s", "p", settings(), FakeClient({CLAUDE_URL: reply})) == "OK"


def test_ask_anthropic_needs_a_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(HirejutsuError, match="ANTHROPIC_API_KEY"):
        ai.ask("s", "p", settings(), FakeClient())


def test_ask_anthropic_reports_a_refusal():
    client = FakeClient({CLAUDE_URL: {"content": [], "stop_reason": "refusal"}})
    with pytest.raises(HirejutsuError, match="declined"):
        ai.ask("s", "p", settings(), client)


def test_ask_openai_sends_a_chat_completion(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test")
    client = HeaderClient({OPENAI_URL: {"choices": [{"message": {"content": "Hello"}}]}})
    assert ai.ask("Be brief.", "Hi", settings(provider="openai"), client) == "Hello"
    assert client.calls[0][3] == {
        "model": "gpt-5-mini",
        "messages": [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hi"}],
    }
    assert client.headers == {"Authorization": "Bearer sk-openai-test"}


def test_ask_local_server_without_a_key():
    url = "http://localhost:11434/v1/chat/completions"
    client = HeaderClient({url: {"choices": [{"message": {"content": "Hi"}}]}})
    ai.ask("s", "p", settings(provider="openai", base_url="http://localhost:11434/v1/", model="llama3.1"), client)
    assert client.calls[0][1] == url
    assert client.headers is None


def test_ask_unknown_provider():
    with pytest.raises(HirejutsuError, match="provider"):
        ai.ask("s", "p", settings(provider="gemini"), FakeClient())


def test_ask_turns_request_errors_into_user_errors():
    with pytest.raises(HirejutsuError, match="no network"):
        ai.ask("s", "p", settings(), FakeClient({CLAUDE_URL: requests.ConnectionError("no network")}))


def test_ask_error_keeps_only_the_status():
    response = requests.Response()
    response.status_code = 404
    response._content = b'{"error": {"message": "model: claude-nope not found"}}'
    client = FakeClient({CLAUDE_URL: requests.HTTPError("404 Client Error", response=response)})
    with pytest.raises(HirejutsuError, match="HTTP 404$") as failed:
        ai.ask("s", "p", settings(model="claude-nope"), client)
    assert "claude-nope" not in str(failed.value)


@pytest.mark.parametrize("reason", [PROFILE.text, "prefix sk-ant-test", "<resume>text", "x" * 241])
def test_private_reasons_never_reach_the_cache_or_reports(reason, store):
    matches = saved_matches(store, 0.5)
    reply = json.dumps([{"id": matches[0].job.id, "score": 9, "reason": reason}])
    client = FakeClient({CLAUDE_URL: claude_reply(reply)})
    for _ in range(2):
        match = ai.rerank(matches, PROFILE, settings(), store, client)[0]
        assert match.reasons == ["Skills: python"]
        assert match.score == 0.7
    assert store.conn.execute("SELECT reason FROM ai_scores").fetchone()[0] == ""
    assert len(client.calls) == 1


def test_provider_error_is_private_in_batch_logs(store, caplog):
    response = requests.Response()
    response.status_code = 400
    response._content = b"private body"
    client = FakeClient({CLAUDE_URL: requests.HTTPError("private url", response=response)})
    matches = saved_matches(store, 0.4)
    assert ai.rerank(matches, PROFILE, settings(), store, client) == matches
    assert "HTTP 400" in caplog.text
    assert "private" not in caplog.text


def test_explain_asks_about_one_job_and_returns_the_answer():
    job = Job("demo", "1", "Data Engineer", "Acme", "https://x/1", location="Pune", remote=True, description="Spark", id=7)
    client = FakeClient({CLAUDE_URL: claude_reply("  7/10. Spark fits, Airflow is missing.  ")})
    assert ai.explain(job, PROFILE, settings(), client) == "7/10. Spark fits, Airflow is missing."
    prompt = client.calls[0][3]["messages"][0]["content"]
    assert PROFILE.text in prompt
    assert '<job id="7">' in prompt and "Location: Pune" in prompt and "Remote: yes" in prompt


def test_parse_scores_reads_a_json_list():
    reply = '[{"id": 1, "score": 8, "reason": "Python fits"}, {"id": 2, "score": 3.5, "reason": "Needs Go"}]'
    assert ai.parse_scores(reply, {1, 2}) == {1: (8.0, "Python fits"), 2: (3.5, "Needs Go")}


def test_parse_scores_ignores_code_fences_and_chatter():
    reply = 'Scores for jobs [1]:\n```json\n[{"id": 1, "score": 7, "reason": "Good"}]\n```\nHope this helps!'
    assert ai.parse_scores(reply, {1}) == {1: (7.0, "Good")}


def test_parse_scores_accepts_a_wrapped_list_and_strings():
    reply = '{"jobs": [{"id": "1", "score": "6", "reason": "Fine"}]}'
    assert ai.parse_scores(reply, {1}) == {1: (6.0, "Fine")}


def test_parse_scores_skips_bad_entries():
    reply = json.dumps([
        {"id": 1, "score": 11},
        {"id": 2},
        {"id": 99, "score": 5},
        {"id": "x", "score": 5},
        "junk",
        {"id": 3, "score": 4, "reason": "Two\nlines"},
        {"id": 4, "score": 0},
    ])
    assert ai.parse_scores(reply, {1, 2, 3, 4}) == {3: (4.0, "Two lines"), 4: (0.0, "")}


def test_parse_scores_without_usable_json():
    assert ai.parse_scores("Sorry, I can't help with that.", {1}) == {}
    assert ai.parse_scores('[{"id": 1, "score": 5', {1}) == {}


def test_rerank_blends_ai_scores_and_reorders(store):
    first, second = saved_matches(store, 0.8, 0.4)
    client = FakeClient({CLAUDE_URL: claude_scorer({first.job.id: 2, second.job.id: 10})})
    assert ai.rerank([first, second], PROFILE, settings(), store, client) == [
        Match(second.job, 0.7, ["AI: Fit 10", "Skills: python"]),
        Match(first.job, 0.5, ["AI: Fit 2", "Skills: python"]),
    ]


def test_rerank_sends_the_resume_and_jobs_in_batches(store):
    matches = saved_matches(store, 0.9, 0.8, 0.7)
    client = FakeClient({CLAUDE_URL: claude_scorer({match.job.id: 5 for match in matches})})
    limits = settings(batch_size=2, max_resume_chars=10, max_description_chars=20)
    ai.rerank(matches, Profile(text="R" * 50), limits, store, client)
    prompts = [payload["messages"][0]["content"] for *_, payload in client.calls]
    assert len(prompts) == 2
    assert "Engineer 0" in prompts[0] and "Engineer 1" in prompts[0] and "Engineer 2" in prompts[1]
    assert "R" * 10 in prompts[0] and "R" * 11 not in prompts[0]
    assert "D" * 20 in prompts[0] and "D" * 21 not in prompts[0]


def test_rerank_reuses_cached_scores(store):
    matches = saved_matches(store, 0.5)
    ai.rerank(matches, PROFILE, settings(), store, FakeClient({CLAUDE_URL: claude_scorer({matches[0].job.id: 8})}))
    offline = FakeClient()
    assert ai.rerank(matches, PROFILE, settings(), store, offline)[0].reasons[0] == "AI: Fit 8"
    assert offline.calls == []


def test_model_usage_distinguishes_batches_from_reused_jobs(store):
    matches = saved_matches(store, 0.8, 0.7)
    client = FakeClient({CLAUDE_URL: claude_scorer({match.job.id: 8 for match in matches})})
    for _ in range(2):
        ai.rerank(matches, PROFILE, settings(), store, client)
    [row] = usage.summary(store)["tasks"]
    assert row["task"] == "score"
    assert (row["calls"], row["reused"], row["metered"]) == (1, 2, 0)
    assert row["input_chars"] > 0


def test_model_usage_tracks_only_reported_tokens(store):
    reply = {"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 24, "completion_tokens": 1}}
    config = settings(provider="openai")
    ai.ask("s", "p", config, FakeClient({OPENAI_URL: reply}), store=store)
    with pytest.raises(HirejutsuError):
        ai.ask("s", "p", config, FakeClient({OPENAI_URL: requests.Timeout()}), store=store)
    assert usage.summary(store)["tasks"] == [
        {"task": "test", "calls": 2, "failed": 1, "reused": 0, "input_chars": 4, "metered": 1,
         "input_tokens": 24, "output_tokens": 1}
    ]


def test_rerank_asks_again_for_a_new_resume_or_model(store):
    matches = saved_matches(store, 0.5)
    client = FakeClient({CLAUDE_URL: claude_scorer({matches[0].job.id: 8})})
    ai.rerank(matches, PROFILE, settings(), store, client)
    ai.rerank(matches, Profile(text="Go developer"), settings(), store, client)
    ai.rerank(matches, PROFILE, settings(model="claude-sonnet-5-5"), store, client)
    assert len(client.calls) == 3


@pytest.mark.parametrize("field, value", [
    ("title", "Team Lead"), ("company", "Acme"), ("location", "Pune"), ("remote", True), ("description", "Go"),
])
def test_rerank_only_rescores_the_changed_job(store, field, value):
    first, second = saved_matches(store, 0.8, 0.5)
    scores = {first.job.id: 7, second.job.id: 4}
    client = FakeClient({CLAUDE_URL: claude_scorer(scores)})
    ai.rerank([first, second], PROFILE, settings(), store, client)
    setattr(first.job, field, value)
    scores[first.job.id] = 9
    ranked = ai.rerank([first, second], PROFILE, settings(), store, client)
    assert [match.reasons[0] for match in ranked] == ["AI: Fit 9", "AI: Fit 4"]
    prompt = client.calls[1][3]["messages"][0]["content"]
    assert f'<job id="{first.job.id}">' in prompt and f'<job id="{second.job.id}">' not in prompt


@pytest.mark.parametrize("part", ["SYSTEM", "SCORE_REQUEST"])
def test_rerank_asks_again_when_the_prompt_changes(store, monkeypatch, part):
    matches = saved_matches(store, 0.5)
    client = FakeClient({CLAUDE_URL: claude_scorer({matches[0].job.id: 8})})
    ai.rerank(matches, PROFILE, settings(), store, client)
    monkeypatch.setattr(ai, part, "New instructions")
    ai.rerank(matches, PROFILE, settings(), store, client)
    assert len(client.calls) == 2


def test_rerank_separates_providers_and_endpoints_with_the_same_model(store):
    matches = saved_matches(store, 0.5)
    job_id = matches[0].job.id
    base = "https://example.test"
    reply = json.dumps([{"id": job_id, "score": 4}])
    client = FakeClient({
        CLAUDE_URL: claude_scorer({job_id: 8}),
        f"{base}/v1/messages": claude_scorer({job_id: 6}),
        f"{base}/chat/completions": {"choices": [{"message": {"content": reply}}]},
    })
    config = settings(model="shared", weight=1)
    assert ai.rerank(matches, PROFILE, config, store, client)[0].score == 0.8
    config["base_url"] = base
    assert ai.rerank(matches, PROFILE, config, store, client)[0].score == 0.6
    config["provider"] = "openai"
    assert ai.rerank(matches, PROFILE, config, store, client)[0].score == 0.4


def test_rerank_ignores_credentials_and_text_past_the_limits(store, monkeypatch):
    matches = saved_matches(store, 0.5)
    client = FakeClient({CLAUDE_URL: claude_scorer({matches[0].job.id: 8})})
    config = settings(max_resume_chars=10, max_description_chars=10)
    ai.rerank(matches, PROFILE, config, store, client)
    monkeypatch.setenv("OTHER_KEY", "rotated-test-key")
    config["api_key_env"] = "OTHER_KEY"
    config["base_url"] = "https://user:pass@api.anthropic.com/"
    matches[0].job.description += "Extra text"
    ranked = ai.rerank(matches, Profile(text=PROFILE.text + " extra"), config, store, client)
    assert ranked[0].reasons[0] == "AI: Fit 8"
    assert len(client.calls) == 1


def test_rerank_keeps_usual_scores_when_requests_fail(store, caplog):
    matches = saved_matches(store, 0.9, 0.5)
    client = FakeClient({CLAUDE_URL: requests.ConnectionError("no network")})
    assert ai.rerank(matches, PROFILE, settings(batch_size=1), store, client) == matches
    assert len(client.calls) == 2
    assert "no network" in caplog.text


def test_rerank_survives_an_unexpected_answer(store, caplog):
    matches = saved_matches(store, 0.9)
    client = FakeClient({CLAUDE_URL: {"surprise": True}})
    assert ai.rerank(matches, PROFILE, settings(), store, client) == matches
    assert "AI scoring failed" in caplog.text


def test_rerank_keeps_usual_scores_for_jobs_the_ai_skipped(store, caplog):
    first, second = saved_matches(store, 0.9, 0.5)
    client = FakeClient({CLAUDE_URL: claude_scorer({second.job.id: 10})})
    assert ai.rerank([first, second], PROFILE, settings(), store, client) == [
        first,
        Match(second.job, 0.75, ["AI: Fit 10", "Skills: python"]),
    ]
    assert "1 of 2" in caplog.text


def test_rewrite_email_sends_the_resume_the_job_and_the_draft():
    client = FakeClient({CLAUDE_URL: claude_reply("  I saw your Backend Engineer role.\nIt fits my Django work.  ")})
    job = Job("demo", "1", "Backend Engineer", "Acme", "https://x/1", description="Python and Django", id=1)
    body = ai.rewrite_email(job, PROFILE, "I saw the Backend Engineer role at Acme.", settings(), client)
    assert body == "I saw your Backend Engineer role.\nIt fits my Django work."
    prompt = client.calls[0][3]["messages"][0]["content"]
    assert "<resume>\nPython developer with five years of Django\n</resume>" in prompt
    assert "Company: Acme" in prompt and "Python and Django" in prompt
    assert "<email>\nI saw the Backend Engineer role at Acme.\n</email>" in prompt
    assert client.calls[0][3]["system"] == ai.EMAIL_SYSTEM


def test_an_empty_rewrite_keeps_the_draft():
    client = FakeClient({CLAUDE_URL: claude_reply(" ")})
    job = Job("demo", "1", "Backend Engineer", "Acme", "https://x/1", id=1)
    assert ai.rewrite_email(job, PROFILE, "The draft.", settings(), client) == "The draft."


def test_ai_replies_distinguish_tasks_and_effective_prompts(store, monkeypatch):
    job = saved_matches(store, 0.8)[0].job
    config = settings(max_description_chars=3)
    client = FakeClient({CLAUDE_URL: claude_reply("Verdict")})
    assert ai.explain(job, PROFILE, config, client, store=store) == "Verdict"
    client.routes[CLAUDE_URL] = claude_reply("Draft")
    assert ai.rewrite_email(job, PROFILE, "Hello", config, client, store=store) == "Draft"
    job.description = "DDD beyond the limit"
    assert ai.explain(job, PROFILE, config, client, store=store) == "Verdict"
    assert ai.rewrite_email(job, PROFILE, "Hello", config, client, store=store) == "Draft"
    assert len(client.calls) == 2
    ai.rewrite_email(job, PROFILE, "Different draft", config, client, store=store)
    job.description = "A new role"
    ai.explain(job, PROFILE, config, client, store=store)
    monkeypatch.setattr(ai, "SYSTEM", "Another system message")
    ai.explain(job, PROFILE, config, client, store=store)
    ai.explain(job, PROFILE, settings(model="different", max_description_chars=3), client, store=store)
    assert len(client.calls) == 6


def test_replies_use_provider_and_endpoint_without_storing_credentials_or_prompts(store):
    job = saved_matches(store, 0.8)[0].job
    client = FakeClient({CLAUDE_URL: claude_reply("First")})
    endpoint = "https://user:examplepass@example.org"
    client.routes[endpoint + "/v1/messages"] = claude_reply("Second")
    client.routes[endpoint + "/chat/completions"] = {"choices": [{"message": {"content": "Third"}}]}
    assert ai.explain(job, PROFILE, settings(model="demo"), client, store=store) == "First"
    config = settings(model="demo", base_url=endpoint)
    assert ai.explain(job, PROFILE, config, client, store=store) == "Second"
    config.update(provider="openai")
    assert ai.explain(job, PROFILE, config, client, store=store) == "Third"
    config.update(base_url=endpoint + "/")
    assert ai.explain(job, PROFILE, config, client, store=store) == "Third"
    assert len(client.calls) == 3
    row, = store.conn.execute("SELECT * FROM ai_replies").fetchall()
    for text in ["examplepass", PROFILE.text, "sk-ant-test", "<resume>", ai.EXPLAIN_REQUEST]:
        assert text not in str(dict(row))


def test_failed_empty_and_echoed_replies_are_not_cached(store):
    job = saved_matches(store, 0.8)[0].job
    client = FakeClient()
    with pytest.raises(HirejutsuError):
        ai.explain(job, PROFILE, settings(), client, store=store)
    for reply in (PROFILE.text, "<resume>Echo</resume>", "My key is sk-ant-test"):
        client.routes[CLAUDE_URL] = claude_reply(reply)
        with pytest.raises(HirejutsuError, match="repeated private input"):
            ai.explain(job, PROFILE, settings(), client, store=store)
    client.routes[CLAUDE_URL] = claude_reply("  ")
    assert ai.explain(job, PROFILE, settings(), client, store=store) == ""
    assert ai.rewrite_email(job, PROFILE, "Original", settings(), client, store=store) == "Original"
    assert store.conn.execute("SELECT COUNT(*) FROM ai_replies").fetchone()[0] == 0


def test_disabled_reply_cache_skips_both_reading_and_writing(store):
    job = saved_matches(store, 0.8)[0].job
    client = FakeClient({CLAUDE_URL: claude_reply("Earlier")})
    assert ai.explain(job, PROFILE, settings(), client, store=store) == "Earlier"
    client.routes[CLAUDE_URL] = claude_reply("Later")
    for _ in range(2):
        assert ai.explain(job, PROFILE, settings(cache_replies=False), client, store=store) == "Later"
    assert ai.explain(job, PROFILE, settings(), client, store=store) == "Earlier"
    assert len(client.calls) == 3


def test_reformatted_resume_and_oversized_email_do_not_reach_the_cache(store):
    job = saved_matches(store, 0.8)[0].job
    profile = Profile(text="Asha Rao\nasha@example.org")
    client = FakeClient({CLAUDE_URL: claude_reply("Earlier: ASHA RAO  asha@example.org")})
    with pytest.raises(HirejutsuError, match="repeated private input"):
        ai.explain(job, profile, settings(), client, store=store)
    client.routes[CLAUDE_URL] = claude_reply("x" * 4097)
    with pytest.raises(HirejutsuError, match="too long"):
        ai.rewrite_email(job, profile, "Hello", settings(), client, store=store)
    assert store.conn.execute("SELECT COUNT(*) FROM ai_replies").fetchone()[0] == 0


def test_extraction_spacing_neither_costs_a_new_call_nor_extends_the_input_limit(store):
    job = saved_matches(store, 0.8)[0].job
    job.description = "Python    SQL\n\nAzure" + " private"
    profile = Profile(text="  Build    APIs\n\n- Django  ")
    client = FakeClient({CLAUDE_URL: claude_reply("Strong fit.")})
    config = settings(max_description_chars=len("Python    SQL\n\nAzure"))
    ai.explain(job, profile, config, client, store=store)
    prompt = client.calls[0][3]["messages"][0]["content"]
    assert "Build APIs\n- Django" in prompt and "Python SQL\nAzure" in prompt
    assert "private" not in prompt
    job.description = "Python SQL\nAzure"
    profile.text = "Build APIs\n- Django"
    assert ai.explain(job, profile, config, client, store=store) == "Strong fit."
    assert len(client.calls) == 1
