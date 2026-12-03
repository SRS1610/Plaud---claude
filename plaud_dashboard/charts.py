"""Server-rendered SVG charts.

No JavaScript charting library and no CDN: every chart is plain SVG, so the same
markup works on the live dashboard and inside a standalone, offline HTML report.
Colours come from CSS custom properties (see static/style.css) so light and dark
mode both work. Every mark carries a `data-tip` for the hover tooltip and every
figure ships a table view.
"""

from __future__ import annotations

import math
from html import escape
from typing import Iterable, Sequence

from markupsafe import Markup

from .analytics import RecordingAnalysis, SpeakerStats, fmt_clock, fmt_compact, fmt_duration

FONT = 12
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def e(s: object) -> str:
    return escape(str(s), quote=True)


# ------------------------------------------------------------------ helpers
def nice_max(v: float, ticks: int = 4) -> tuple[float, float]:
    """A clean axis maximum and step for values up to v."""
    if v <= 0:
        return 1.0, 0.25
    raw = v / ticks
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if step >= raw:
            break
    return step * math.ceil(v / step), step


def tick_label(v: float) -> str:
    if v == int(v):
        return fmt_compact(v)
    return f"{v:.1f}" if v < 10 else fmt_compact(v)


def col_path(x: float, y: float, w: float, h: float, r: float = 4, up: bool = True) -> str:
    """Rect with rounded data-end (top when `up`, bottom otherwise) and a square baseline end."""
    r = min(r, w / 2, h)
    if h <= 0:
        return ""
    if up:  # baseline at y+h
        return (f"M{x:.2f},{y + h:.2f}V{y + r:.2f}Q{x:.2f},{y:.2f} {x + r:.2f},{y:.2f}"
                f"H{x + w - r:.2f}Q{x + w:.2f},{y:.2f} {x + w:.2f},{y + r:.2f}V{y + h:.2f}Z")
    # baseline at y
    return (f"M{x:.2f},{y:.2f}V{y + h - r:.2f}Q{x:.2f},{y + h:.2f} {x + r:.2f},{y + h:.2f}"
            f"H{x + w - r:.2f}Q{x + w:.2f},{y + h:.2f} {x + w:.2f},{y + h - r:.2f}V{y:.2f}Z")


def bar_path(x: float, y: float, w: float, h: float, r: float = 4) -> str:
    """Horizontal bar, square at the baseline (left), rounded at the data end (right)."""
    r = min(r, h / 2, w)
    if w <= 0:
        return ""
    return (f"M{x:.2f},{y:.2f}H{x + w - r:.2f}Q{x + w:.2f},{y:.2f} {x + w:.2f},{y + r:.2f}"
            f"V{y + h - r:.2f}Q{x + w:.2f},{y + h:.2f} {x + w - r:.2f},{y + h:.2f}H{x:.2f}Z")


def table(headers: Sequence[str], rows: Iterable[Sequence[object]], numeric_from: int = 1) -> str:
    th = "".join(f"<th{' class=num' if i >= numeric_from else ''}>{e(h)}</th>" for i, h in enumerate(headers))
    body = []
    for row in rows:
        tds = "".join(f"<td{' class=num' if i >= numeric_from else ''}>{e(c)}</td>" for i, c in enumerate(row))
        body.append(f"<tr>{tds}</tr>")
    return f"<table class='data'><thead><tr>{th}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def figure(title: str, body: str, *, subtitle: str = "", legend: str = "", table_html: str = "",
           cls: str = "") -> Markup:
    parts = [f"<figure class='chart {cls}'>", "<figcaption>", f"<h3>{e(title)}</h3>"]
    if subtitle:
        parts.append(f"<p class='sub'>{e(subtitle)}</p>")
    parts.append("</figcaption>")
    if legend:
        parts.append(legend)
    parts.append(f"<div class='plot'>{body}</div>")
    if table_html:
        parts.append(f"<details class='tableview'><summary>Show data table</summary>{table_html}</details>")
    parts.append("</figure>")
    return Markup("".join(parts))


def legend(items: Sequence[tuple[str, int]]) -> str:
    li = "".join(f"<li><span class='key s{slot}'></span>{e(name)}</li>" for name, slot in items)
    return f"<ul class='legend'>{li}</ul>"


def empty(msg: str) -> str:
    return f"<p class='empty'>{e(msg)}</p>"


# ------------------------------------------------------------- column chart
def column_chart(labels: Sequence[str], values: Sequence[float], *, tips: Sequence[str] | None = None,
                 width: int = 560, height: int = 220, unit: str = "", every: int = 1,
                 label_max: bool = True) -> str:
    if not values or max(values) <= 0:
        return empty("No data in this range yet.")
    left, right, top, bottom = 44, 8, 18, 26
    pw, ph = width - left - right, height - top - bottom
    vmax, step = nice_max(max(values))
    n = len(values)
    band = pw / n
    bw = min(24, band * 0.72)
    out = [f"<svg viewBox='0 0 {width} {height}' role='img' class='svg'>"]
    t = 0.0
    while t <= vmax + 1e-9:
        y = top + ph - t / vmax * ph
        out.append(f"<line class='grid' x1='{left}' x2='{width - right}' y1='{y:.1f}' y2='{y:.1f}'/>")
        out.append(f"<text class='tick' x='{left - 6}' y='{y + 4:.1f}' text-anchor='end'>{tick_label(t)}</text>")
        t += step
    imax = max(range(n), key=lambda i: values[i])
    for i, v in enumerate(values):
        cx = left + band * i + band / 2
        h = v / vmax * ph
        tip = tips[i] if tips else f"{labels[i]}: {v:,.1f}{unit}"
        if h > 0:
            out.append(f"<path class='mark s1' d='{col_path(cx - bw / 2, top + ph - h, bw, h)}'/>")
        out.append(f"<rect class='hit' x='{cx - band / 2:.1f}' y='{top}' width='{band:.1f}' height='{ph}' "
                   f"data-tip='{e(tip)}' tabindex='0'><title>{e(tip)}</title></rect>")
        if i % every == 0 or i == n - 1:
            out.append(f"<text class='tick' x='{cx:.1f}' y='{height - 8}' text-anchor='middle'>{e(labels[i])}</text>")
        if label_max and i == imax:
            out.append(f"<text class='val' x='{cx:.1f}' y='{top + ph - h - 5:.1f}' text-anchor='middle'>"
                       f"{tick_label(round(v, 1))}{e(unit)}</text>")
    out.append(f"<line class='axis' x1='{left}' x2='{width - right}' y1='{top + ph}' y2='{top + ph}'/>")
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------- horizontal bar chart
def hbar_chart(items: Sequence[tuple[str, float]], *, unit: str = "", width: int = 560, fmt=None) -> str:
    if not items or max(v for _, v in items) <= 0:
        return empty("Nothing to show yet.")
    fmt = fmt or (lambda v: f"{tick_label(round(v, 1))}{unit}")
    label_w, right, row = 120, 56, 26
    bh = 14
    height = row * len(items) + 6
    pw = width - label_w - right
    vmax = max(v for _, v in items)
    out = [f"<svg viewBox='0 0 {width} {height}' role='img' class='svg'>"]
    for i, (name, v) in enumerate(items):
        y = 4 + i * row
        w = v / vmax * pw
        label = name if len(name) <= 18 else name[:17] + "…"
        tip = f"{name}: {fmt(v)}"
        out.append(f"<text class='lbl' x='{label_w - 8}' y='{y + bh - 2}' text-anchor='end'>{e(label)}</text>")
        if w > 0:
            out.append(f"<path class='mark s1' d='{bar_path(label_w, y, w, bh)}'/>")
        out.append(f"<text class='val' x='{label_w + w + 6:.1f}' y='{y + bh - 2}'>{e(fmt(v))}</text>")
        out.append(f"<rect class='hit' x='0' y='{y - 5}' width='{width}' height='{row}' data-tip='{e(tip)}' "
                   f"tabindex='0'><title>{e(tip)}</title></rect>")
    out.append(f"<line class='axis' x1='{label_w}' x2='{label_w}' y1='0' y2='{height}'/>")
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------------- heatmap
def heatmap(grid: list[list[int]], width: int = 1160) -> str:
    total = sum(map(sum, grid))
    if not total:
        return empty("No recordings in this range yet.")
    used = [h for h in range(24) if any(grid[d][h] for d in range(7))]
    h0, h1 = max(0, min(used) - 1), min(23, max(used) + 1)
    hours = list(range(h0, h1 + 1))
    left, top = 40, 18
    cw = (width - left - 4) / len(hours)
    ch = 22
    height = top + ch * 7 + 4
    vmax = max(map(max, grid))
    steps = 5
    out = [f"<svg viewBox='0 0 {width} {height}' role='img' class='svg'>"]
    for j, h in enumerate(hours):
        if h % 3 == 0:
            label = f"{(h % 12) or 12}{'a' if h < 12 else 'p'}"
            out.append(f"<text class='tick' x='{left + cw * j + cw / 2:.1f}' y='{top - 6}' text-anchor='middle'>{label}</text>")
    for d in range(7):
        y = top + d * ch
        out.append(f"<text class='tick' x='{left - 6}' y='{y + ch / 2 + 4:.1f}' text-anchor='end'>{WEEKDAYS[d]}</text>")
        for j, h in enumerate(hours):
            v = grid[d][h]
            level = 0 if v == 0 else 1 + min(steps - 1, int((v - 1) / max(1, vmax) * steps))
            tip = f"{WEEKDAYS[d]} {h:02d}:00–{h:02d}:59 · {v} recording{'s' if v != 1 else ''}"
            out.append(f"<rect class='cell q{level}' x='{left + cw * j + 1:.1f}' y='{y + 1}' width='{cw - 2:.1f}' "
                       f"height='{ch - 2}' rx='3' data-tip='{e(tip)}' tabindex='0'><title>{e(tip)}</title></rect>")
    out.append("</svg>")
    scale = "".join(f"<span class='cell-key q{i}'></span>" for i in range(steps + 1))
    out.append(f"<div class='scale'><span>Fewer</span>{scale}<span>More</span></div>")
    return "".join(out)


# ------------------------------------------------------- speaker timeline
def _clock_ticks(duration_ms: int) -> list[int]:
    target = duration_ms / 6
    for m in (0.5, 1, 2, 5, 10, 15, 20, 30, 60, 120):
        if m * 60_000 >= target:
            step = int(m * 60_000)
            break
    else:
        step = 3_600_000
    return list(range(0, duration_ms + 1, step))


def speaker_timeline(a: RecordingAnalysis, width: int = 1040) -> str:
    if not a.turns:
        return empty("No transcript — the speaker timeline needs one.")
    lanes = a.speakers
    slot = a.speaker_slots
    label_w, right, lane_h, top = 110, 12, 30, 22
    pw = width - label_w - right
    height = top + lane_h * len(lanes) + 24
    dur = max(1, a.duration_ms)
    x = lambda ms: label_w + ms / dur * pw  # noqa: E731
    lane_of = {s.name: i for i, s in enumerate(lanes)}
    out = [f"<svg viewBox='0 0 {width} {height}' role='img' class='svg timeline'>"]
    for t in _clock_ticks(dur):
        out.append(f"<line class='grid' x1='{x(t):.1f}' x2='{x(t):.1f}' y1='{top - 4}' y2='{height - 22}'/>")
        out.append(f"<text class='tick' x='{x(t):.1f}' y='{height - 6}' text-anchor='middle'>{fmt_clock(t)}</text>")
    for o in a.outline:
        if o.start_ms is None:
            continue
        tip = f"{fmt_clock(o.start_ms)} · Topic: {o.title}"
        out.append(f"<path class='topic' d='M{x(o.start_ms):.1f},{top - 12}l4,6h-8z' data-tip='{e(tip)}' "
                   f"tabindex='0'><title>{e(tip)}</title></path>")
    for i, s in enumerate(lanes):
        y = top + i * lane_h
        out.append(f"<rect class='lane' x='{label_w}' y='{y + 3}' width='{pw}' height='{lane_h - 6}' rx='4'/>")
        name = s.name if len(s.name) <= 14 else s.name[:13] + "…"
        out.append(f"<circle class='s{s.slot}' cx='{10}' cy='{y + lane_h / 2:.1f}' r='5'/>")
        out.append(f"<text class='lbl' x='22' y='{y + lane_h / 2 + 4:.1f}'>{e(name)}</text>")
    for t in a.turns:
        sp = t.speaker if t.speaker in lane_of else "Other"
        i = lane_of.get(sp, len(lanes) - 1)
        y = top + i * lane_h
        x0, x1 = x(t.start_ms), x(t.end_ms)
        w = max(1.5, x1 - x0)
        snippet = t.text if len(t.text) <= 120 else t.text[:117] + "…"
        tip = f"{t.speaker} · {fmt_clock(t.start_ms)}–{fmt_clock(t.end_ms)} · {snippet}"
        out.append(f"<rect class='turn s{slot.get(sp, 8)}' x='{x0:.2f}' y='{y + 6}' width='{w:.2f}' "
                   f"height='{lane_h - 12}' rx='{min(3, w / 2):.1f}'/>")
        hx = x0 + w / 2 - max(w, 6) / 2
        out.append(f"<rect class='hit' x='{hx:.2f}' y='{y + 2}' width='{max(w, 6):.2f}' height='{lane_h - 4}' "
                   f"data-tip='{e(tip)}'><title>{e(tip)}</title></rect>")
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------- segmented share bar
def share_bar(speakers: Sequence[SpeakerStats]) -> str:
    parts = [s for s in speakers if s.talk_ms > 0]
    if not parts:
        return empty("No speech detected.")
    blocks = []
    for s in parts:
        pct = s.share * 100
        tip = f"{s.name}: {fmt_duration(s.talk_ms)} · {pct:.0f}% of talk time"
        label = f"{pct:.0f}%" if pct >= 7 else ""
        blocks.append(
            f"<div class='seg s{s.slot}' style='flex:{s.talk_ms} 1 0' data-tip='{e(tip)}' tabindex='0' "
            f"aria-label='{e(tip)}'><span>{label}</span></div>"
        )
    return f"<div class='segbar'>{''.join(blocks)}</div>"


# ------------------------------------------------------ diverging columns
def diverging_columns(labels: Sequence[str], values: Sequence[float], tips: Sequence[str],
                      width: int = 560, height: int = 200, every: int = 1) -> str:
    if not values or all(v == 0 for v in values):
        return empty("Not enough emotionally-loaded words to estimate tone.")
    left, right, top, bottom = 44, 8, 10, 24
    pw, ph = width - left - right, height - top - bottom
    mid = top + ph / 2
    half = ph / 2
    n = len(values)
    band = pw / n
    bw = min(24, band * 0.72)
    out = [f"<svg viewBox='0 0 {width} {height}' role='img' class='svg'>"]
    for v, lab in ((1, "Positive"), (-1, "Negative")):
        y = mid - v * half
        out.append(f"<line class='grid' x1='{left}' x2='{width - right}' y1='{y:.1f}' y2='{y:.1f}'/>")
        out.append(f"<text class='tick' x='{left - 6}' y='{y + 4:.1f}' text-anchor='end'>{'+1' if v > 0 else '−1'}</text>")
    for i, v in enumerate(values):
        cx = left + band * i + band / 2
        h = abs(v) * half
        if h > 0.5:
            if v > 0:
                out.append(f"<path class='mark pos' d='{col_path(cx - bw / 2, mid - h, bw, h)}'/>")
            else:
                out.append(f"<path class='mark neg' d='{col_path(cx - bw / 2, mid, bw, h, up=False)}'/>")
        out.append(f"<rect class='hit' x='{cx - band / 2:.1f}' y='{top}' width='{band:.1f}' height='{ph}' "
                   f"data-tip='{e(tips[i])}' tabindex='0'><title>{e(tips[i])}</title></rect>")
        if i % every == 0:
            out.append(f"<text class='tick' x='{cx:.1f}' y='{height - 6}' text-anchor='middle'>{e(labels[i])}</text>")
    out.append(f"<line class='axis' x1='{left}' x2='{width - right}' y1='{mid:.1f}' y2='{mid:.1f}'/>")
    out.append(f"<text class='tick' x='{left - 6}' y='{mid + 4:.1f}' text-anchor='end'>0</text>")
    out.append("</svg>")
    return "".join(out)


# ============================================================ composed figures
def recording_figures(a: RecordingAnalysis) -> dict[str, Markup]:
    figs: dict[str, Markup] = {}
    sp_legend = legend([(s.name, s.slot) for s in a.speakers]) if len(a.speakers) >= 2 else ""

    figs["timeline"] = figure(
        "Who spoke when",
        speaker_timeline(a),
        subtitle="Each block is one turn. Triangles mark topic changes from the Plaud outline. Hover for the words.",
        legend=sp_legend,
        table_html=table(["Speaker", "Start", "End", "Words"],
                         [(t.speaker, fmt_clock(t.start_ms), fmt_clock(t.end_ms), len(t.text.split()))
                          for t in a.turns[:400]]),
        cls="wide",
    )
    figs["share"] = figure(
        "Share of talk time",
        share_bar(a.speakers) + "<div class='table-wrap'>" + table(
            ["Speaker", "Talk time", "Share", "Words", "Turns", "Words/min", "Questions"],
            [(s.name, fmt_duration(s.talk_ms), f"{s.share * 100:.0f}%", f"{s.words:,}", s.turns,
              f"{s.wpm:.0f}", s.questions) for s in a.speakers]) + "</div>",
        legend=sp_legend,
        subtitle="Speaking time per person. Words/min is measured while that person is talking.",
    )
    labels = [fmt_clock(b.start_ms) for b in a.pace]
    every = max(1, math.ceil(len(labels) / 8))
    bin_label = fmt_duration(a.bin_ms)
    figs["pace"] = figure(
        "Speaking pace",
        column_chart(labels, [b.value for b in a.pace],
                     tips=[f"{fmt_clock(b.start_ms)}–{fmt_clock(b.end_ms)} · {b.value:.0f} words/min · {b.words} words"
                           for b in a.pace],
                     unit="", every=every),
        subtitle=f"Words per minute in {bin_label} windows. Dips are pauses or silence.",
        table_html=table(["Window", "Words/min", "Words"],
                         [(f"{fmt_clock(b.start_ms)}–{fmt_clock(b.end_ms)}", f"{b.value:.0f}", b.words) for b in a.pace]),
    )
    figs["tone"] = figure(
        "Tone over time",
        diverging_columns(labels, [b.value for b in a.tone],
                          [f"{fmt_clock(b.start_ms)}–{fmt_clock(b.end_ms)} · tone {b.value:+.2f}" for b in a.tone],
                          every=every),
        subtitle="Estimated from positive and negative words (−1 to +1). A rough signal, not a verdict.",
        table_html=table(["Window", "Tone"],
                         [(f"{fmt_clock(b.start_ms)}–{fmt_clock(b.end_ms)}", f"{b.value:+.2f}") for b in a.tone]),
    )
    figs["keywords"] = figure(
        "Most-used words",
        hbar_chart(a.keywords, fmt=lambda v: f"{v:.0f}"),
        subtitle="Mentions, excluding common filler words.",
        table_html=table(["Word", "Mentions"], a.keywords),
    )
    return figs


def library_figures(lib, weeks_label: str = "") -> dict[str, Markup]:
    figs: dict[str, Markup] = {}
    labels = [w.strftime("%b %d") for w, _, _ in lib.weekly]
    figs["weekly"] = figure(
        "Hours recorded per week",
        column_chart(labels, [h for _, h, _ in lib.weekly],
                     tips=[f"Week of {w.strftime('%b %d')}: {h:.1f} h across {c} recording{'s' if c != 1 else ''}"
                           for w, h, c in lib.weekly],
                     unit=" h", every=1, width=1160, height=240),
        subtitle="Last 12 weeks, by the week each recording started.",
        table_html=table(["Week of", "Hours", "Recordings"],
                         [(w.strftime("%Y-%m-%d"), f"{h:.2f}", c) for w, h, c in lib.weekly]),
        cls="wide",
    )
    figs["heatmap"] = figure(
        "When you record",
        heatmap(lib.heatmap),
        subtitle="Recordings by weekday and start hour (UTC).",
        table_html=table(["Weekday"] + [f"{h:02d}" for h in range(24)],
                         [[WEEKDAYS[d]] + lib.heatmap[d] for d in range(7)]),
        cls="wide",
    )
    figs["lengths"] = figure(
        "Recording length",
        hbar_chart(lib.length_buckets, fmt=lambda v: f"{v:.0f}"),
        subtitle="Number of recordings by duration.",
        table_html=table(["Length", "Recordings"], lib.length_buckets),
    )
    figs["keywords"] = figure(
        "Top words across recordings",
        hbar_chart(lib.top_keywords[:10], fmt=lambda v: f"{v:.0f}"),
        subtitle="From every transcript in this range.",
        table_html=table(["Word", "Mentions"], lib.top_keywords),
    )
    if lib.people:
        figs["people"] = figure(
            "Who talks most",
            hbar_chart(lib.people, fmt=lambda v: fmt_duration(v * 3_600_000)),
            subtitle="Total talk time for named speakers (generic “Speaker 1” labels are left out).",
            table_html=table(["Speaker", "Hours"], [(n, f"{h:.2f}") for n, h in lib.people]),
        )
    return figs
