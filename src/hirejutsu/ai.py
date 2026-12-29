"""Optional AI second opinion on the best matches."""

import hashlib
import json
import logging
import os
import re

import requests

from . import usage
from . import http
from .config import Config
from .errors import ConfigError, HirejutsuError
from .models import Job, Match, Profile
from .store import Store
from .text import clean

log = logging.getLogger(__name__)

AI_DEFAULTS = {
    "enabled": False,
    "provider": "anthropic",
    "model": "",
    "base_url": "",
    "api_key_env": "",
    "candidates": 30,
    "borderline_margin": None,
    "batch_size": 10,
    "weight": 0.5,
    "max_resume_chars": 8000,
    "max_description_chars": 3000,
    "cache_replies": True,
    "timeout": 120,
}

PROVIDERS = {
    "anthropic": {
        "model": "claude-haiku-5-5",
        "base_url": "https://api.anthropic.com",
        "api_key_env": "ANTHROPIC_API_KEY",
    },
    "openai": {
        "model": "gpt-5-mini",
        "base_url": "https://api.openai.com/v1",
        "api_key_env": "OPENAI_API_KEY",
    },
}

# Thinking counts toward this limit, so leave plenty of room for the answer itself.
MAX_TOKENS = 16000
MAX_REPLY_CHARS = 4096
MAX_REASON_CHARS = 240

SYSTEM = (
    "You help a job seeker decide where to apply. You compare their resume with job postings and judge "
    "the fit honestly: skills, experience, seniority, location and must-have requirements."
)

SCORE_REQUEST = """Rate how well each job above fits my resume, from 0 (no fit) to 10 (excellent fit).
Reply with only a JSON array holding one object per job, like this:
[{"id": 12, "score": 7, "reason": "Strong Python and AWS, but asks for Kubernetes"}]
Keep each reason to one short line: what fits and what is missing."""

EXPLAIN_REQUEST = """How well does this job fit my resume? Give a score from 0 to 10, then a few short lines on
what fits, what is missing and whether I should apply. Plain text, no Markdown."""

EMAIL_SYSTEM = "You help a job seeker write short, honest emails to recruiters, in their own voice."

EMAIL_REQUEST = """Below is a short email I want to send to someone at {company} about the job above.
Rewrite it so it fits this job and my resume better. Keep it to 3 to 5 short lines of plain text, friendly
but professional, and keep the link to the job. Leave out the greeting and the sign off, and do not claim
anything my resume does not show.

<email>
{body}
</email>"""


def load_settings(config: Config) -> dict:
    """The ai section, with a blank model, base_url or api_key_env taken from the provider."""
    settings = config.section("ai", AI_DEFAULTS)
    margin = settings["borderline_margin"]
    if margin is not None and (type(margin) not in (int, float) or not 0 <= margin <= 1):
        raise ConfigError("Set ai.borderline_margin to a number from 0 to 1 or leave it blank.")
    for key, value in PROVIDERS.get(settings["provider"], {}).items():
        settings[key] = settings[key] or value
    return settings


def make_client(settings: dict) -> http.Client:
    """A client of its own, since a model can take far longer to answer than a job site."""
    return http.Client(timeout=settings["timeout"])


def ask(system: str, prompt: str, settings: dict, client: http.Client, *,
        store: Store | None = None, task: str = "test") -> str:
    """Send one prompt to the configured provider and return the text of its answer."""
    provider = settings["provider"]
    if provider not in PROVIDERS:
        raise HirejutsuError(f"Unknown ai.provider '{provider}'. Use anthropic or openai.")
    send = _ask_anthropic if provider == "anthropic" else _ask_openai
    meter = usage.Call(store, task, len(system) + len(prompt))
    try:
        answer, reported = send(system, prompt, settings, client)
        if not isinstance(answer, str):
            raise HirejutsuError("The model returned an invalid answer.")
        meter.success(reported)
        return answer
    except requests.RequestException as exc:
        # Provider errors can include the request body or credentials in the URL.
        if isinstance(exc, requests.Timeout):
            reason = "timeout"
        elif isinstance(exc, requests.ConnectionError):
            reason = "no network connection"
        elif exc.response is not None:
            reason = f"HTTP {exc.response.status_code}"
        else:
            reason = "request error"
        raise HirejutsuError(f"AI request failed: {reason}") from None
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise HirejutsuError("The model returned an invalid answer.") from None
    finally:
        meter.record()


def _ask_anthropic(system: str, prompt: str, settings: dict, client: http.Client) -> tuple[str, dict]:
    key = os.environ.get(settings["api_key_env"])
    if not key:
        raise HirejutsuError(f"Set the {settings['api_key_env']} environment variable to your Anthropic API key.")
    reply = client.post_json(
        f"{settings['base_url'].rstrip('/')}/v1/messages",
        {
            "model": settings["model"],
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        },
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    if reply.get("stop_reason") == "refusal":
        raise HirejutsuError("The model declined to answer.")
    # Thinking blocks can come first; the answer is in the text blocks.
    text = "".join(block["text"] for block in reply["content"] if block["type"] == "text")
    return text, reply.get("usage", {})


def _ask_openai(system: str, prompt: str, settings: dict, client: http.Client) -> tuple[str, dict]:
    key = os.environ.get(settings["api_key_env"])
    reply = client.post_json(
        f"{settings['base_url'].rstrip('/')}/chat/completions",
        {
            "model": settings["model"],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        },
        # Local servers such as Ollama need no key.
        headers={"Authorization": f"Bearer {key}"} if key else None,
    )
    return reply["choices"][0]["message"]["content"] or "", reply.get("usage", {})


def rerank(matches: list[Match], profile: Profile, settings: dict, store: Store, client: http.Client) -> list[Match]:
    """Blend AI fit scores into the matches, reusing cached ones, and return them best first."""
    resume = profile.text[: settings["max_resume_chars"]]
    model = settings["model"]
    scores = {}
    todo = []
    keys = {}
    for match in matches:
        job = match.job
        key = _score_key(job, resume, settings)
        cached = store.ai_score(job.id, model, key)
        if cached is None:
            keys[job.id] = key
            todo.append(job)
        else:
            scores[job.id] = _safe_score(cached, resume, settings)
    size = max(1, settings["batch_size"])
    if scores:
        usage.reuse(store, "score", len(scores))
    for start in range(0, len(todo), size):
        found = _score_batch(todo[start:start + size], resume, settings, client, store)
        for job_id, score in found.items():
            store.save_ai_scores(model, keys[job_id], {job_id: score})
            scores[job_id] = score
    rescored = [_blend(match, scores.get(match.job.id), settings["weight"]) for match in matches]
    return sorted(rescored, key=lambda match: match.score, reverse=True)


def _score_key(job: Job, resume: str, settings: dict) -> str:
    """Hash each job's scoring prompt independently of its batch."""
    prompt = _build_prompt(resume, [job], SCORE_REQUEST, settings["max_description_chars"])
    endpoint = requests.utils.urldefragauth(settings["base_url"]).rstrip("/")
    inputs = [settings["provider"], endpoint, SYSTEM, prompt]
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()


def _score_batch(jobs: list[Job], resume: str, settings: dict, client: http.Client,
                 store: Store) -> dict[int, tuple[float, str]]:
    prompt = _build_prompt(resume, jobs, SCORE_REQUEST, settings["max_description_chars"])
    try:
        reply = ask(SYSTEM, prompt, settings, client, store=store, task="score")
    except Exception as exc:  # The daily run must never fail because of the AI.
        reason = str(exc) if isinstance(exc, HirejutsuError) else "unexpected response"
        log.warning("AI scoring failed for a batch of %d, keeping their usual scores: %s", len(jobs), reason)
        return {}
    scores = parse_scores(reply, {job.id for job in jobs})
    if len(scores) < len(jobs):
        log.warning("AI scored only %d of %d jobs, the rest keep their usual scores", len(scores), len(jobs))
    return {job_id: _safe_score(score, resume, settings) for job_id, score in scores.items()}


def _safe_score(score: tuple[float, str], resume: str, settings: dict) -> tuple[float, str]:
    value, reason = score
    if len(reason) > MAX_REASON_CHARS or _private_reply(reason, resume, settings):
        return value, ""
    return score


def _blend(match: Match, scored: tuple[float, str] | None, weight: float) -> Match:
    if scored is None:
        return match
    ai_score, reason = scored
    score = (1 - weight) * match.score + weight * ai_score / 10
    reasons = [f"AI: {reason}", *match.reasons] if reason else match.reasons
    return Match(match.job, round(score, 3), reasons)


def _compact(text: str) -> str:
    """Keep line order and remove spacing left by PDF and HTML extraction."""
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def _build_prompt(resume: str, jobs: list[Job], request: str, max_description_chars: int) -> str:
    parts = [f"<resume>\n{_compact(resume)}\n</resume>"]
    for job in jobs:
        lines = [f'<job id="{job.id}">', f"Title: {job.title}", f"Company: {job.company}"]
        if job.location:
            lines.append(f"Location: {job.location}")
        if job.remote:
            lines.append("Remote: yes")
        lines += ["", _compact(job.description[:max_description_chars]), "</job>"]
        parts.append("\n".join(lines))
    parts.append(request)
    return "\n\n".join(parts)


def _question(job: Job, profile: Profile, settings: dict, body: str | None) -> tuple[str, str, str]:
    """The system message, rendered prompt and cache key for a single job."""
    resume = profile.text[: settings["max_resume_chars"]]
    system, request = SYSTEM, EXPLAIN_REQUEST
    if body is not None:
        system, request = EMAIL_SYSTEM, EMAIL_REQUEST.format(company=job.company, body=body)
    prompt = _build_prompt(resume, [job], request, settings["max_description_chars"])
    endpoint = requests.utils.urldefragauth(settings["base_url"]).rstrip("/")
    inputs = [settings["provider"], settings["model"], endpoint, system, prompt]
    return system, prompt, hashlib.sha256(json.dumps(inputs).encode()).hexdigest()


def email_key(job: Job, profile: Profile, body: str, settings: dict) -> str:
    return _question(job, profile, settings, body)[2]


def _answer(job: Job, profile: Profile, settings: dict, client: http.Client,
            store: Store | None, refresh: bool, body: str | None = None) -> str:
    task = "explain" if body is None else "email"
    system, prompt, key = _question(job, profile, settings, body)
    cache = store is not None and job.id is not None and settings["cache_replies"]
    if cache and not refresh:
        saved = store.ai_reply(job.id, task, key)
        if saved is not None:
            usage.reuse(store, task)
            return saved
    reply = ask(system, prompt, settings, client, store=store, task=task).strip()
    # Keep prompt echoes out of both the reply cache and the recruiter reports.
    resume = profile.text[: settings["max_resume_chars"]].strip()
    if _private_reply(reply, resume, settings):
        raise HirejutsuError("The model repeated private input. Discarded its answer.")
    if body is not None and len(reply) > MAX_REPLY_CHARS:
        raise HirejutsuError("The generated email is too long. Keeping the original draft.")
    if cache and reply and len(reply) <= MAX_REPLY_CHARS:
        store.save_ai_reply(job.id, task, key, reply)
    return reply


def _private_reply(reply: str, resume: str, settings: dict) -> bool:
    secret = os.environ.get(settings["api_key_env"])
    if "<resume>" in reply.lower() or (secret and secret in reply):
        return True
    original = " ".join(resume.casefold().split())
    answer = " ".join(reply.casefold().split())
    # A profile can be as short as a single skill.
    block = len(original) >= 32 or "@" in resume or "\n" in resume
    return bool(original) and (original == answer or (block and original in answer))


def explain(job: Job, profile: Profile, settings: dict, client: http.Client, *,
            store: Store | None = None, refresh: bool = False) -> str:
    """The AI's plain text verdict on how well one job fits the resume."""
    return _answer(job, profile, settings, client, store, refresh)


def rewrite_email(job: Job, profile: Profile, body: str, settings: dict, client: http.Client, *,
                  store: Store | None = None, refresh: bool = False) -> str:
    """An empty answer keeps the original draft."""
    return _answer(job, profile, settings, client, store, refresh, body) or body


def parse_scores(reply: str, job_ids: set[int]) -> dict[int, tuple[float, str]]:
    """Score and reason by job id from the model's JSON answer. Malformed entries are skipped."""
    scores = {}
    for item in _json_list(reply):
        try:
            job_id, score = int(item["id"]), float(item["score"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if job_id in job_ids and 0 <= score <= 10:
            scores[job_id] = (score, clean(str(item.get("reason") or "")))
    return scores


def _json_list(reply: str) -> list:
    """The first JSON list of objects in the reply. Models like to wrap it in code fences or prose."""
    decoder = json.JSONDecoder()
    for found in re.finditer(r"\[", reply):
        try:
            value, _ = decoder.raw_decode(reply, found.start())
        except ValueError:
            continue
        if any(isinstance(item, dict) for item in value):
            return value
    return []
