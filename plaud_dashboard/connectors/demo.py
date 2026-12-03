"""Sample data so the dashboard and reports work before you connect an account.

Everything is generated deterministically from a fixed seed: the same
recordings, transcripts and summaries appear on every run.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from ..models import OutlineItem, Recording, RecordingDetail, Segment
from .base import ConnectorError, PlaudConnector

SCENARIOS = [
    {
        "kind": "Weekly product sync",
        "speakers": ["Maya", "Jordan", "Priya", "Sam"],
        "topics": ["release timeline", "onboarding funnel", "mobile crash rate", "pricing page test"],
        "lines": [
            "Let's start with the {t}, where are we on that?",
            "The {t} is mostly on track, but we found two blockers yesterday.",
            "I think we need to move the {t} review to Thursday.",
            "Numbers on the {t} look really good this week, up about twelve percent.",
            "I'm worried the {t} slips if design doesn't land the new screens.",
            "Can we get a quick update from engineering on the {t}?",
            "I will send the updated plan for the {t} by Friday.",
            "Honestly the feedback on the {t} has been great so far.",
            "We need to follow up with support about the {t} complaints.",
            "Does anyone have concerns about the {t} before we commit?",
            "Let's agree that Jordan owns the {t} going forward.",
            "The problem with the {t} is that we don't have clean data yet.",
        ],
    },
    {
        "kind": "Customer discovery call",
        "speakers": ["Alex", "Customer"],
        "topics": ["reporting workflow", "data export", "team permissions", "invoice process"],
        "lines": [
            "How does your team handle the {t} today?",
            "Right now the {t} is pretty manual and frankly a bit painful.",
            "We spend maybe four hours a week on the {t}.",
            "What would an ideal {t} look like for you?",
            "If the {t} just worked automatically that would be amazing.",
            "We tried another tool for the {t} but it was too slow.",
            "That's helpful, I will share a short demo of the {t} next week.",
            "Who else on your side is involved in the {t}?",
            "The biggest frustration with the {t} is the lack of visibility.",
            "I love that idea, it would save us a lot of time.",
        ],
    },
    {
        "kind": "1:1 with manager",
        "speakers": ["Robin", "Dana"],
        "topics": ["career goals", "project workload", "promotion criteria", "team hiring"],
        "lines": [
            "How are you feeling about the {t} lately?",
            "Honestly the {t} has been a bit stressful this month.",
            "I appreciate you raising the {t}, that's really useful.",
            "Let's set a clear goal for the {t} this quarter.",
            "I need to write down my thoughts on the {t} before our next chat.",
            "What support would help most with the {t}?",
            "I think the {t} is going well overall, I'm happy with the progress.",
            "Can you follow up with HR about the {t}?",
            "We should revisit the {t} in two weeks.",
        ],
    },
    {
        "kind": "Lecture notes",
        "speakers": ["Lecturer", "Student"],
        "topics": ["neural networks", "gradient descent", "overfitting", "evaluation metrics"],
        "lines": [
            "Today we're going to look closely at {t}.",
            "The key intuition behind {t} is surprisingly simple.",
            "Remember that {t} shows up on the final exam.",
            "A common mistake with {t} is ignoring the baseline.",
            "Could you explain {t} one more time with an example?",
            "Great question, let's walk through {t} step by step.",
            "For homework, read chapter four on {t}.",
            "This is the most important slide about {t} today.",
        ],
    },
    {
        "kind": "Interview — senior engineer",
        "speakers": ["Interviewer", "Candidate"],
        "topics": ["system design", "past projects", "team conflict", "testing strategy"],
        "lines": [
            "Tell me about your experience with {t}.",
            "In my last role, {t} was a big part of my job.",
            "What was the hardest problem you faced around {t}?",
            "We had a difficult situation with {t} but we resolved it well.",
            "How would you approach {t} on a brand new team?",
            "I'd start by understanding the constraints around {t}.",
            "That's a great answer, thank you.",
            "Do you have any questions for me about {t}?",
        ],
    },
]

SUMMARY_TEMPLATE = """## Overview
{kind} covering {topic_list}. {n_speakers} participants; the discussion ran about {minutes} minutes.

## Key points
{points}

## Decisions
- Agreed to prioritise the {t0} over the {t1} this cycle.
- {owner} owns next steps on the {t2}.

## Action items
- [ ] {owner}: send an updated plan for the {t0} by Friday
- [ ] {other}: follow up on open questions about the {t1}
- [ ] Team: review the {t2} at the next session
"""


class DemoConnector(PlaudConnector):
    name = "demo"

    def __init__(self, count: int = 28, seed: int = 7, now: datetime | None = None):
        self._details: dict[str, RecordingDetail] = {}
        rng = random.Random(seed)
        now = (now or datetime.now(timezone.utc)).replace(minute=0, second=0, microsecond=0)
        for i in range(count):
            sc = SCENARIOS[i % len(SCENARIOS)]
            days_ago = rng.uniform(0, 84)
            hour = rng.choice([8, 9, 9, 10, 10, 11, 13, 14, 14, 15, 16, 17, 19])
            start = (now - timedelta(days=days_ago)).replace(hour=hour, minute=rng.choice([0, 15, 30, 45]), second=0, microsecond=0)
            # Skip weekends for work-ish meetings.
            while sc["kind"] != "Lecture notes" and start.weekday() >= 5:
                start -= timedelta(days=1)
            minutes = rng.choice([6, 9, 14, 18, 23, 28, 32, 41, 47, 55])
            detail = _make_detail(f"demo-{i + 1:03d}", sc, start, minutes, rng)
            if i % 9 == 4:  # a few recordings without summary yet
                detail.summary_markdown = ""
                detail.recording.has_summary = False
            if i % 13 == 6:  # and one that was never transcribed
                detail.segments = []
                detail.outline = []
                detail.recording.has_transcript = False
                detail.recording.has_summary = False
                detail.summary_markdown = ""
            self._details[detail.recording.id] = detail

    def list_recordings(self) -> list[Recording]:
        recs = [d.recording for d in self._details.values()]
        return sorted(recs, key=lambda r: r.start_time, reverse=True)

    def get_recording(self, recording_id: str) -> RecordingDetail:
        try:
            return self._details[recording_id]
        except KeyError as exc:
            raise ConnectorError(f"Recording {recording_id} was not found.") from exc

    def check(self) -> str:
        return f"Demo mode — {len(self._details)} sample recordings."


def _make_detail(rid: str, sc: dict, start: datetime, minutes: int, rng: random.Random) -> RecordingDetail:
    speakers = sc["speakers"]
    topics = rng.sample(sc["topics"], k=len(sc["topics"]))
    weights = [rng.uniform(0.5, 2.5) for _ in speakers]
    weights[0] *= 1.6  # the host talks more
    total_ms = minutes * 60_000
    t = rng.randint(1500, 6000)
    segments: list[Segment] = []
    outline: list[OutlineItem] = []
    prev = None
    while t < total_ms - 4000:
        topic_idx = min(len(topics) - 1, int(t / total_ms * len(topics)))
        topic = topics[topic_idx]
        if not outline or outline[-1].title != topic.capitalize():
            outline.append(OutlineItem(title=topic.capitalize(), start_ms=t))
        speaker = rng.choices(speakers, weights=weights)[0]
        if speaker == prev and rng.random() < 0.6:
            speaker = rng.choice(speakers)
        prev = speaker
        n_sent = rng.choice([1, 1, 2, 2, 3, 4]) if speaker == speakers[0] else rng.choice([1, 1, 2, 3])
        text = " ".join(rng.choice(sc["lines"]).format(t=topic) for _ in range(n_sent))
        words = len(text.split())
        wpm = rng.uniform(125, 175)
        dur = int(words / wpm * 60_000)
        segments.append(Segment(speaker=speaker, text=text, start_ms=t, end_ms=min(total_ms, t + dur)))
        t += dur + int(rng.expovariate(1 / 900))
        if rng.random() < 0.04:
            t += rng.randint(5000, 20000)  # an occasional longer pause
    title = f"{sc['kind']}: {topics[0]}"
    owner, other = speakers[0], speakers[1]
    summary = SUMMARY_TEMPLATE.format(
        kind=sc["kind"],
        topic_list=", ".join(topics[:-1]) + f" and {topics[-1]}",
        n_speakers=len(speakers),
        minutes=minutes,
        points="\n".join(f"- The {tp} was discussed in depth; {rng.choice(['progress is good', 'risks remain', 'more data is needed', 'the team is aligned'])}." for tp in topics),
        t0=topics[0], t1=topics[1], t2=topics[2 % len(topics)],
        owner=owner, other=other,
    )
    rec = Recording(
        id=rid,
        title=title,
        start_time=start,
        duration_ms=total_ms,
        has_transcript=True,
        has_summary=True,
        filesize=int(total_ms / 1000 * 4000),
        tags=[sc["kind"].split(" ")[0].lower()],
        version="1",
    )
    return RecordingDetail(recording=rec, segments=segments, summary_markdown=summary, outline=outline, language="en")
