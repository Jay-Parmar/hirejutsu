"""Interview practice from the saved role, upcoming rounds and resume fit."""

import re
from dataclasses import dataclass
from datetime import datetime

from .fit import OPTIONAL, Fit, job_skills
from .models import Job


@dataclass
class Session:
    name: str
    starts_at: str
    questions: list[str]

    @property
    def heading(self) -> str:
        if not self.starts_at:
            return self.name
        start = datetime.fromisoformat(self.starts_at)
        return f"{self.name} · {start:%Y-%m-%d %H:%M %z}"


@dataclass
class Practice:
    sessions: list[Session]
    basis: str
    examples: list[tuple[str, str]]
    gaps: list[str]

    @property
    def source(self) -> str:
        return {
            "submitted": "Examples from the confirmed resume.",
            "current": "Examples from the best matching resume. The submitted version is unconfirmed.",
            "fallback": "The submitted resume changed or is missing. Check these examples against your copy.",
            "unavailable": "Resume unavailable. Practice with the job description and verify your examples.",
        }[self.basis]

    def reminders(self) -> list[str]:
        lines = [self.source]
        lines += [f"{skill} · {example}" for skill, example in self.examples]
        if self.gaps:
            lines.append("Check skills missing from this resume, including " + ", ".join(self.gaps) + ".")
        return lines


def prepare(job: Job, rounds: list[dict], fit: Fit | None, basis: str) -> Practice:
    """Prioritize skills the post requires. Keep the interviewer's notes private."""
    examples, missing = [], []
    if fit:
        seen = set()
        for skill, line in fit.shown:
            if line not in seen:
                examples.append((skill, line))
                seen.add(line)
            if len(examples) == 3:
                break
        missing = [skill for skill, part in fit.missing if part != OPTIONAL][:3]
    if examples:
        topic = examples[0][0]
    else:
        topic = next((skill for skill, part in job_skills(job, []) if part != OPTIONAL), "")
    sessions = []
    for item in rounds or [{"round": "Role practice", "starts_at": ""}]:
        prompts = questions(item["round"], job, topic)
        if missing:
            prompts.append(f"What have you tried with {missing[0][:48]}, and what would you still need to learn?")
        sessions.append(Session(item["round"], item["starts_at"], prompts))
    return Practice(sessions, basis, examples, missing)


def scenario(job: Job) -> str:
    text = f"{job.title} {job.description}".casefold()
    if re.search(r"\b(payment|payments|checkout|billing|fintech)\b", text):
        return "A payment request times out. How would you let the caller retry without charging twice?"
    if re.search(r"\b(front[- ]?end|react|accessibility)\b", text):
        return "Search results arrive out of order. How would you keep the page accurate and keyboard accessible?"
    if re.search(r"\b(data engineer|analytics|etl|streaming)\b", text):
        return "An event arrives twice, a day late. How would you preserve accurate daily totals?"
    if re.search(r"\b(machine learning|ml|model inference)\b", text):
        return "A new model scores better offline but misses more cases in production. How would you isolate the cause?"
    return "Walk through a bug you isolated. Which observation ruled out the most likely cause?"


def questions(name: str, job: Job, topic: str) -> list[str]:
    """Pick two prompts for the type of round."""
    name = name.casefold()
    role = " ".join(job.title.split())[:80]
    skill = " ".join(topic.split())[:48] or "the work in this role"
    if re.search(r"\b(systems?[- ]design|architecture|hld|lld)\b", name):
        return [f"Sketch a design for the {role} role. Where might {skill} fit into the data flow?",
                "What fails first at ten times the traffic, and how would you recover?"]
    if re.search(r"\b(coding|code|pairing|pair|dsa|technical|debugging)\b", name):
        return [scenario(job), f"How would you test a change involving {skill}? Include one failure case."]
    if re.search(r"\b(manager|leadership|behaviou?ral|culture|values|panel)\b", name):
        return [f"Which decision would you defend as a {role}? How did you handle disagreement?",
                f"Describe a tradeoff involving {skill}. Who was affected, and what changed after feedback?"]
    if re.search(r"\b(recruiter|screen(?:ing)?|phone|hr|intro)\b", name):
        return [f"Why this {role} role now? Give a one-minute introduction.",
                f"How would you explain the value of {skill} to someone outside the team?"]
    return [f"Which example best shows why you fit the {role} role? What did you personally deliver?",
            f"What alternatives would you weigh before choosing an approach to {skill}?"]
