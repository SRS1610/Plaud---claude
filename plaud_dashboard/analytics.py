"""Turn transcripts into numbers: talk time, pace, tone, keywords, questions, action items."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .models import OutlineItem, Recording, RecordingDetail, Segment

MAX_SPEAKER_SLOTS = 7  # slots 1-7 for speakers; everyone past that folds into "Other"

STOPWORDS = set("""
a about above after again against all also am an and any are aren't as at be because been before being below
between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each
few for from further get got had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers
herself him himself his how how's i i'd i'll i'm i've if in into is isn't it it's its itself just let's like
me more most mustn't my myself no nor not now of off on once only or other ought our ours ourselves out over own
really right same say said she she'd she'll she's should shouldn't so some such than that that's the their
theirs them themselves then there there's these they they'd they'll they're they've thing things think this
those through to too under until up us very was wasn't we we'd we'll we're we've were weren't what what's when
when's where where's which while who who's whom why why's will with won't would wouldn't yeah yes you you'd
you'll you're you've your yours yourself yourselves okay ok um uh oh well going know mean actually maybe
one two get go gonna want kind sort lot bit much many way still back even also week today let can could
just thank thanks good great sure need look see make made take come anyone everyone something anything
""".split())

POSITIVE = set("""
good great excellent amazing love loved happy glad appreciate appreciated helpful useful progress success
successful win wins improve improved improving better best awesome fantastic nice clear aligned agree agreed
excited exciting perfect solid strong easy smooth well positive opportunity confident on-track track resolved
""".split())
NEGATIVE = set("""
bad problem problems issue issues worried worry concern concerns concerned risk risks blocker blockers blocked
slip slips delay delayed painful frustrating frustration difficult hard stress stressful stressed slow fail
failed failure broken bug bugs crash crashes complaint complaints mistake wrong unclear confused negative
lack missing behind late conflict
""".split())

ACTION_PATTERNS = re.compile(
    r"\b(i will|i'll|we will|we'll|we need to|i need to|you need to|let's|follow up|follow-up|action item|"
    r"to-do|todo|by (monday|tuesday|wednesday|thursday|friday|tomorrow|next week|end of)|can you|could you|"
    r"owns?|assign(ed)?|deadline)\b",
    re.I,
)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
WORD = re.compile(r"[a-zA-Z][a-zA-Z'\-]+")
GENERIC_SPEAKER = re.compile(r"^(speaker|spk|unknown)\s*\d*$", re.I)


@dataclass
class SpeakerStats:
    name: str
    slot: int  # categorical colour slot, 1-8 (8 = "Other")
    talk_ms: int = 0
    words: int = 0
    turns: int = 0
    longest_turn_ms: int = 0
    questions: int = 0
    share: float = 0.0

    @property
    def wpm(self) -> float:
        return self.words / (self.talk_ms / 60_000) if self.talk_ms else 0.0

    @property
    def avg_turn_ms(self) -> float:
        return self.talk_ms / self.turns if self.turns else 0.0


@dataclass
class Turn:
    speaker: str
    start_ms: int
    end_ms: int
    text: str


@dataclass
class Bin:
    start_ms: int
    end_ms: int
    value: float
    words: int = 0


@dataclass
class Moment:
    ms: int
    speaker: str
    text: str


@dataclass
class RecordingAnalysis:
    recording: Recording
    has_transcript: bool
    duration_ms: int
    speech_ms: int
    word_count: int
    speakers: list[SpeakerStats]
    turns: list[Turn]
    pace: list[Bin]
    tone: list[Bin]
    keywords: list[tuple[str, int]]
    questions: list[Moment]
    action_items: list[str]
    action_source: str  # "summary" | "transcript" | ""
    decisions: list[str]
    outline: list[OutlineItem]
    overlaps: int
    bin_ms: int

    @property
    def silence_pct(self) -> float:
        return max(0.0, 1 - self.speech_ms / self.duration_ms) if self.duration_ms else 0.0

    @property
    def wpm(self) -> float:
        return self.word_count / (self.speech_ms / 60_000) if self.speech_ms else 0.0

    @property
    def speaker_slots(self) -> dict[str, int]:
        return {s.name: s.slot for s in self.speakers}

    @property
    def dominant_speaker(self) -> SpeakerStats | None:
        return max(self.speakers, key=lambda s: s.talk_ms) if self.speakers else None

    @property
    def balance(self) -> float:
        """Conversation balance, 0 (one person talks) to 1 (perfectly even). Normalised entropy."""
        shares = [s.share for s in self.speakers if s.share > 0]
        if len(shares) < 2:
            return 0.0
        h = -sum(p * math.log(p) for p in shares)
        return h / math.log(len(shares))


def words_of(text: str) -> list[str]:
    return [w.lower().strip("'-") for w in WORD.findall(text)]


def keywords(texts: list[str], n: int = 12) -> list[tuple[str, int]]:
    c: Counter[str] = Counter()
    for t in texts:
        c.update(w for w in words_of(t) if len(w) > 2 and w not in STOPWORDS)
    return c.most_common(n)


def tone_score(text: str) -> float:
    ws = words_of(text)
    pos = sum(w in POSITIVE for w in ws)
    neg = sum(w in NEGATIVE for w in ws)
    return (pos - neg) / (pos + neg) if pos + neg else 0.0


def _bin_size(duration_ms: int) -> int:
    """About 20-30 bins, in whole minutes (30s for very short recordings)."""
    if duration_ms <= 10 * 60_000:
        return 30_000
    minutes = max(1, math.ceil(duration_ms / 60_000 / 24))
    return minutes * 60_000


def _turns(segments: list[Segment]) -> list[Turn]:
    turns: list[Turn] = []
    for s in segments:
        if turns and turns[-1].speaker == s.speaker and s.start_ms - turns[-1].end_ms < 2000:
            t = turns[-1]
            t.end_ms = max(t.end_ms, s.end_ms)
            t.text = f"{t.text} {s.text}"
        else:
            turns.append(Turn(s.speaker, s.start_ms, s.end_ms, s.text))
    return turns


def _summary_section(md: str, *heads: str) -> list[str]:
    """Bullet lines under a heading whose text contains any of `heads`."""
    out: list[str] = []
    active = False
    for line in md.splitlines():
        stripped = line.strip()
        if re.match(r"^#{1,6}\s", stripped) or re.match(r"^\*\*[^*]+\*\*:?$", stripped):
            title = stripped.lstrip("#").strip(" *:").lower()
            active = any(h in title for h in heads)
            continue
        if active and re.match(r"^([-*+]|\d+[.)])\s+", stripped):
            item = re.sub(r"^([-*+]|\d+[.)])\s+(\[[ xX]\]\s*)?", "", stripped)
            if item:
                out.append(item)
    return out


def analyze_recording(detail: RecordingDetail) -> RecordingAnalysis:
    rec = detail.recording
    segs = detail.segments
    duration = rec.duration_ms or (max((s.end_ms for s in segs), default=0))
    duration = max(duration, max((s.end_ms for s in segs), default=0))

    # Speakers in order of first appearance → stable colour slots.
    order: list[str] = []
    for s in segs:
        if s.speaker not in order:
            order.append(s.speaker)
    talk = Counter()
    for s in segs:
        talk[s.speaker] += s.duration_ms
    keep = order if len(order) <= MAX_SPEAKER_SLOTS + 1 else [
        sp for sp in order if sp in {n for n, _ in talk.most_common(MAX_SPEAKER_SLOTS)}
    ]
    stats: dict[str, SpeakerStats] = {sp: SpeakerStats(sp, i + 1) for i, sp in enumerate(keep)}

    def bucket(sp: str) -> SpeakerStats:
        if sp in stats:
            return stats[sp]
        return stats.setdefault("Other", SpeakerStats("Other", 8))

    turns = _turns(segs)
    for t in turns:
        st = bucket(t.speaker)
        st.turns += 1
        st.longest_turn_ms = max(st.longest_turn_ms, t.end_ms - t.start_ms)

    questions: list[Moment] = []
    transcript_actions: list[str] = []
    for s in segs:
        st = bucket(s.speaker)
        st.talk_ms += s.duration_ms
        st.words += len(s.text.split())
        for sent in SENT_SPLIT.split(s.text):
            sent = sent.strip()
            if sent.endswith("?") and len(sent.split()) >= 3:
                st.questions += 1
                questions.append(Moment(s.start_ms, s.speaker, sent))
            elif ACTION_PATTERNS.search(sent) and len(sent.split()) >= 4:
                transcript_actions.append(f"{s.speaker}: {sent}")

    speech_ms = _union_ms(segs)
    total_talk = sum(st.talk_ms for st in stats.values()) or 1
    for st in stats.values():
        st.share = st.talk_ms / total_talk
    speakers = sorted(stats.values(), key=lambda s: s.slot)

    # Pace and tone over time.
    bin_ms = _bin_size(duration)
    n_bins = max(1, math.ceil(duration / bin_ms)) if duration else 0
    words_in = [0] * n_bins
    speech_in = [0] * n_bins
    text_in: list[list[str]] = [[] for _ in range(n_bins)]
    for s in segs:
        i = min(n_bins - 1, s.start_ms // bin_ms)
        words_in[i] += len(s.text.split())
        speech_in[i] += s.duration_ms
        text_in[i].append(s.text)
    pace, tone = [], []
    for i in range(n_bins):
        a, b = i * bin_ms, min(duration, (i + 1) * bin_ms)
        span_min = max(1e-9, (b - a) / 60_000)
        pace.append(Bin(a, b, words_in[i] / span_min, words_in[i]))
        tone.append(Bin(a, b, tone_score(" ".join(text_in[i])), words_in[i]))

    overlaps = sum(
        1 for prev, cur in zip(segs, segs[1:]) if cur.speaker != prev.speaker and cur.start_ms < prev.end_ms - 300
    )

    actions = _summary_section(detail.summary_markdown, "action", "next step", "to-do", "todo", "follow")
    source = "summary" if actions else ""
    if not actions and transcript_actions:
        actions, source = _dedupe(transcript_actions)[:12], "transcript"
    decisions = _summary_section(detail.summary_markdown, "decision", "agreed", "conclusion")

    return RecordingAnalysis(
        recording=rec,
        has_transcript=bool(segs),
        duration_ms=duration,
        speech_ms=speech_ms,
        word_count=sum(s.words for s in speakers),
        speakers=speakers,
        turns=turns,
        pace=pace,
        tone=tone,
        keywords=keywords([s.text for s in segs]),
        questions=questions,
        action_items=actions,
        action_source=source,
        decisions=decisions,
        outline=detail.outline,
        overlaps=overlaps,
        bin_ms=bin_ms,
    )


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for it in items:
        k = it.lower()
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out


def _union_ms(segs: list[Segment]) -> int:
    total, cur_s, cur_e = 0, None, None
    for s in sorted(segs, key=lambda x: x.start_ms):
        if cur_e is None or s.start_ms > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s.start_ms, s.end_ms
        else:
            cur_e = max(cur_e, s.end_ms)
    if cur_e is not None:
        total += cur_e - cur_s
    return total


# --------------------------------------------------------------------- library
@dataclass
class LibraryAnalysis:
    count: int
    total_ms: int
    transcribed: int
    summarized: int
    total_words: int
    weekly: list[tuple[datetime, float, int]]  # (week start, hours, recordings)
    heatmap: list[list[int]]  # [weekday][hour] recording counts
    length_buckets: list[tuple[str, int]]
    top_keywords: list[tuple[str, int]]
    people: list[tuple[str, float]]  # named speakers, hours of talk
    action_count: int
    question_count: int
    longest: Recording | None
    by_id: dict[str, RecordingAnalysis] = field(default_factory=dict)

    @property
    def avg_ms(self) -> float:
        return self.total_ms / self.count if self.count else 0.0


LENGTH_BUCKETS = [(0, 10, "< 10 min"), (10, 20, "10–20"), (20, 30, "20–30"), (30, 45, "30–45"),
                  (45, 60, "45–60"), (60, 10**9, "60+ min")]


def filter_range(recs: list[Recording], days: int | None, now: datetime | None = None) -> list[Recording]:
    if not days:
        return recs
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    return [r for r in recs if r.start_time >= cutoff]


def analyze_library(details: list[RecordingDetail], weeks: int = 12, now: datetime | None = None) -> LibraryAnalysis:
    now = now or datetime.now(timezone.utc)
    analyses = {d.recording.id: analyze_recording(d) for d in details}
    recs = [d.recording for d in details]

    this_monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    week_starts = [this_monday - timedelta(weeks=i) for i in range(weeks - 1, -1, -1)]
    hours = defaultdict(float)
    counts = defaultdict(int)
    for a in analyses.values():
        st = a.recording.start_time
        ws = (st - timedelta(days=st.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        hours[ws] += a.duration_ms / 3_600_000
        counts[ws] += 1
    weekly = [(w, hours.get(w, 0.0), counts.get(w, 0)) for w in week_starts]

    heat = [[0] * 24 for _ in range(7)]
    for r in recs:
        heat[r.start_time.weekday()][r.start_time.hour] += 1

    lb = []
    for lo, hi, label in LENGTH_BUCKETS:
        lb.append((label, sum(1 for a in analyses.values() if lo <= a.duration_ms / 60_000 < hi)))

    people: Counter[str] = Counter()
    for a in analyses.values():
        for s in a.speakers:
            if s.name != "Other" and not GENERIC_SPEAKER.match(s.name):
                people[s.name] += s.talk_ms / 3_600_000

    all_text = [s.text for d in details for s in d.segments]
    return LibraryAnalysis(
        count=len(recs),
        total_ms=sum(a.duration_ms for a in analyses.values()),
        transcribed=sum(1 for a in analyses.values() if a.has_transcript),
        summarized=sum(1 for d in details if d.summary_markdown or d.recording.has_summary),
        total_words=sum(a.word_count for a in analyses.values()),
        weekly=weekly,
        heatmap=heat,
        length_buckets=lb,
        top_keywords=keywords(all_text, 15),
        people=people.most_common(8),
        action_count=sum(len(a.action_items) for a in analyses.values()),
        question_count=sum(len(a.questions) for a in analyses.values()),
        longest=max(recs, key=lambda r: r.duration_ms) if recs else None,
        by_id=analyses,
    )


# ------------------------------------------------------------------- formatting
def fmt_duration(ms: float) -> str:
    s = int(round(ms / 1000))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {sec:02d}s"
    return f"{sec}s"


def fmt_clock(ms: float) -> str:
    s = int(ms // 1000)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def fmt_compact(n: float) -> str:
    if abs(n) >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if abs(n) >= 10_000:
        return f"{n / 1000:.1f}K".replace(".0K", "K")
    return f"{n:,.0f}"
