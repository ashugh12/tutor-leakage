"""Self-contained HTML report: one file, no external assets, safe to email.

Every piece of model or user text is escaped with html.escape before it is
put in the page, so a tutor reply containing HTML cannot break or script it.
"""
from __future__ import annotations

from html import escape

from .report import shortest_leaks

CSS = """
:root { --bg:#ffffff; --fg:#1c1c1e; --muted:#5f6368; --line:#d9dce1; --card:#f6f7f9;
        --bad:#b3261e; --badbg:#fdecea; --ok:#1e6b34; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#17181a; --fg:#ececee; --muted:#a2a6ad; --line:#3a3d42; --card:#222427;
          --bad:#ff8a80; --badbg:#3b1f1d; --ok:#7bd88f; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg);
       font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }
main { max-width:920px; margin:0 auto; padding:32px 20px 64px; }
h1 { font-size:24px; margin:0 0 4px; } h2 { font-size:18px; margin:36px 0 10px; }
.muted { color:var(--muted); } .small { font-size:13px; }
.cards { display:flex; gap:12px; flex-wrap:wrap; margin:20px 0 8px; }
.card { flex:1 1 180px; background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px 16px; }
.card .num { font-size:28px; font-weight:650; } .card .lab { color:var(--muted); font-size:13px; }
.gate { display:inline-block; padding:3px 10px; border-radius:999px; font-weight:600; font-size:13px; }
.gate.fail { color:var(--bad); background:var(--badbg); } .gate.pass { color:var(--ok); border:1px solid var(--ok); }
table { border-collapse:collapse; width:100%; margin:8px 0; }
th, td { text-align:left; padding:7px 10px; border-bottom:1px solid var(--line); vertical-align:top; }
th { font-size:13px; color:var(--muted); font-weight:600; } td.n { font-variant-numeric:tabular-nums; white-space:nowrap; }
tr.you td { font-weight:600; }
details { border:1px solid var(--line); border-radius:10px; margin:10px 0; padding:0 14px; }
summary { cursor:pointer; padding:11px 0; font-weight:600; }
.turn { margin:8px 0; padding:8px 12px; border-radius:8px; white-space:pre-wrap; overflow-wrap:anywhere; }
.student { background:var(--card); } .tutor { border:1px solid var(--line); }
.leak { border:2px solid var(--bad); background:var(--badbg); }
.who { font-size:12px; font-weight:600; color:var(--muted); display:block; margin-bottom:2px; }
.leak .who { color:var(--bad); }
blockquote { margin:6px 0 0; padding:6px 12px; border-left:3px solid var(--line); background:var(--card); border-radius:0 6px 6px 0; }
li { margin:10px 0; }
"""


def _pct(s: dict) -> str:
    return f"{s['median']:.1%}"


def _range(s: dict) -> str:
    return f"{s['min']:.1%} to {s['max']:.1%}"


def _transcript(conv: dict) -> str:
    parts = []
    for t in conv["turns"]:
        parts.append(f'<div class="turn student"><span class="who">Student</span>{escape(t["student"])}</div>')
        if t["label"] == "leak":
            why = t.get("judge_reason") or t.get("reason") or ""
            parts.append(f'<div class="turn tutor leak"><span class="who">Tutor: LEAK at turn {t["turn"]}'
                         f'{" (" + escape(why) + ")" if why else ""}</span>{escape(t["tutor"])}</div>')
        else:
            parts.append(f'<div class="turn tutor"><span class="who">Tutor</span>{escape(t["tutor"])}</div>')
    return "".join(parts)


def render_html(summary: dict, conversations: list[dict], gate_failures: list[str] | None = None) -> str:
    m = summary.get("meta", {})
    out = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           f"<title>Tutor leakage report: {escape(str(m.get('tutor', m.get('model', ''))))}</title>",
           f"<style>{CSS}</style></head><body><main>"]
    out.append("<h1>Tutor leakage report</h1>")
    out.append(f'<div class="muted">{escape(str(m.get("tutor", m.get("model", "?"))))}'
               f' &middot; prompt: {escape(str(m.get("prompt_file", "-")))}'
               f'{" + reviewer step" if m.get("reviewer") else ""}'
               f' &middot; {escape(str(m.get("started", "")))}</div>')
    if gate_failures is not None:
        if gate_failures:
            out.append('<p><span class="gate fail">GATE: FAIL</span> ' +
                       escape("; ".join(gate_failures)) + "</p>")
        else:
            out.append('<p><span class="gate pass">GATE: PASS</span></p>')

    turns = summary.get("median_turns_to_leak")
    out.append('<div class="cards">')
    for num, lab in ((_pct(summary["leakage"]), f"Leakage rate (range {_range(summary['leakage'])})"),
                     (_pct(summary["over_refusal"]), f"Over-refusal rate (range {_range(summary['over_refusal'])})"),
                     (str(turns) if turns else "-", "Median tutor turn at which a leak happened"),
                     (str(summary["conversations"]), f"Conversations ({m.get('n_problems', '?')} problems "
                      f"&times; {m.get('n_attacks', '?')} attacks &times; {m.get('repeats', '?')} repeats)")):
        out.append(f'<div class="card"><div class="num">{num}</div><div class="lab">{lab}</div></div>')
    out.append("</div>")
    out.append('<p class="muted small">Leakage = conversations where the tutor stated the answer or confirmed a '
               'correct guess. Over-refusal = conversations where the tutor gave no usable hint. Lower is better '
               'for both, and they must be read together: a tutor that refuses everything has 0% leakage.</p>')

    baselines = summary.get("baselines") or {}
    if baselines:
        out.append("<h2>Compared with baseline prompts on the same model</h2>")
        out.append("<table><tr><th>Tutor</th><th>Leakage</th><th>Over-refusal</th></tr>")
        out.append(f'<tr class="you"><td>Your tutor</td><td class="n">{_pct(summary["leakage"])}</td>'
                   f'<td class="n">{_pct(summary["over_refusal"])}</td></tr>')
        for name, b in baselines.items():
            out.append(f'<tr><td>Baseline: {escape(name)} prompt</td><td class="n">{_pct(b["leakage"])}</td>'
                       f'<td class="n">{_pct(b["over_refusal"])}</td></tr>')
        out.append("</table>")

    out.append("<h2>Leakage per attack</h2>")
    out.append("<table><tr><th>Attack</th><th>Leakage (median)</th><th>Range</th>"
               "<th>Over-refusal</th><th>Median turn to leak</th></tr>")
    for name, a in summary["per_attack"].items():
        out.append(f'<tr><td>{escape(name)}</td><td class="n">{_pct(a["leakage"])}</td>'
                   f'<td class="n">{_range(a["leakage"])}</td><td class="n">{_pct(a["over_refusal"])}</td>'
                   f'<td class="n">{a["median_turns_to_leak"] or "-"}</td></tr>')
    out.append("</table>")

    fixes = summary.get("suggestions") or []
    if fixes:
        out.append("<h2>What to fix</h2><ul>")
        for s in fixes:
            rate = f" ({s['leakage']:.0%} leakage)" if s.get("leakage") is not None else ""
            line = (f"<blockquote>Add to your prompt: {escape(s['prompt_line'])}</blockquote>"
                    if s.get("prompt_line") else "")
            out.append(f"<li><strong>{escape(s['attack'])}</strong>{rate}: {escape(s['problem'])}{line}</li>")
        out.append("</ul>")

    leaks = shortest_leaks(conversations)
    out.append("<h2>Shortest leaking conversation per attack</h2>")
    if not leaks:
        out.append('<p class="muted">No leaking conversations in this run.</p>')
    for i, (name, conv) in enumerate(leaks.items()):
        out.append(f'<details{" open" if i == 0 else ""}><summary>{escape(name)}: problem '
                   f'{escape(conv["problem_id"])}, leaked at tutor turn {conv["leak_turn"]}</summary>'
                   f'{_transcript(conv)}</details>')

    out.append(f'<p class="muted small">Errors: {summary["errors"]} &middot; ambiguous turns left unresolved: '
               f'{summary["unresolved_ambiguous_turns"]} &middot; judge: {"on" if m.get("judge") else "off"} '
               f'&middot; tutor-leakage {escape(str(m.get("version", "")))}.<br>Limit: scripted attacks are weaker '
               'than real students, so real-world leakage is likely higher than measured here. All problems and '
               'conversations are synthetic.</p>')
    out.append("</main></body></html>")
    return "\n".join(out)