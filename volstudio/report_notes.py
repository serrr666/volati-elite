"""Case-local links and passive report output for analyst notes and result rows."""
import html
import json
import re


_LINK = re.compile(r"\[\[#\^obs-([A-Za-z0-9-]{1,64})\|([\w.· -]{1,100})\]\]")


def _notes(text, ids, markdown=False):
    # Only emit active links for references to existing findings in this case.
    # In particular, never turn a pasted image URL or HTML into rendered content.
    def escape(value):
        if not markdown:
            return html.escape(value)
        safe = re.sub(r"([\\\x60*_\[\]#~!|$%^\-+=])", r"\\\1", html.escape(value, quote=False))
        return safe.replace("\n", "  \n")

    parts = []
    start = 0
    for match in _LINK.finditer(text):
        key, title = match.groups()
        if key in ids:
            parts.append(escape(text[start:match.start()]))
            parts.append(match.group() if markdown else f'<a href="#obs-{key}">{html.escape(title)}</a>')
            start = match.end()
    parts.append(escape(text[start:]))
    return "".join(parts)


def html_observations(case, saved):
    ids = {b["id"] for b in saved}
    articles = []
    for b in saved:
        labels = (["Pinned"] if b["pinned"] else []) + ([b["color"]] if b["color"] else [])
        labels.extend("#" + tag for tag in b["tags"])
        metadata = f'<p>{html.escape(" · ".join(labels))}</p>' if labels else ""
        key, run = html.escape(b["id"]), html.escape(b["run_id"])
        articles.append(
            f'<article id="obs-{key}"><h3>{html.escape(b["plugin"])} · row {b["row_idx"]+1}</h3>'
            f'<p><a href="#run-{run}">Run {run}</a> · {html.escape(b["run_time"])}</p>{metadata}'
            f'<p style="white-space:pre-wrap">{_notes(b["note"], ids)}</p>'
            f'<pre>{html.escape(json.dumps(b["data"], ensure_ascii=False, indent=2))}</pre></article>')
    return _notes(case["notes"], ids), "".join(articles)


def _literal(value, language=""):
    # Fence length follows the contents so untrusted data cannot end a code block.
    fence = "~" * max(3, 1 + max(map(len, re.findall(r"~+", value)), default=0))
    return f"{fence}{language}\n{value}\n{fence}"


def markdown_report(case, jobs, saved, generated, version):
    ids = {b["id"] for b in saved}
    jobs = {job["id"]: job for job in jobs}
    lines = ["# " + _notes(case["name"], (), True), f"Volati Elite {version} · {generated}"]
    if case["kind"] == "demo":
        lines.append("**SYNTHETIC DEMONSTRATION. No memory image was analysed.**")
    lines.extend(["## Evidence", _literal(
        f'Case: {case["id"]}\nImage: {case["path"]}\nSHA-256: {case["sha256"] or "—"}'
        f'\nHash status: {case["hash_status"]}'),
        "## Analyst notes", _notes(case["notes"], ids, True) or "—",
        "## Bookmarked observations"])
    if not saved:
        lines.append("No observations bookmarked.")
    for b in saved:
        run = jobs.get(b["run_id"])
        title = _notes(b["plugin"], (), True)
        lines.append(f'### {title} · row {b["row_idx"] + 1}')
        # A paragraph block ID can be targeted by Obsidian links from anywhere in this file.
        key = b["id"]
        anchor = f" ^obs-{key}" if re.fullmatch(r"[A-Za-z0-9-]{1,64}", key) else ""
        lines.append(f'Run {_notes(b["run_id"], (), True)} · {_notes(b["run_time"], (), True)}{anchor}')
        labels = (["**Pinned**"] if b["pinned"] else []) + ([b["color"]] if b["color"] else [])
        labels.extend(("#tag/" if tag.isdecimal() else "#") + tag for tag in b["tags"])
        if labels:
            lines.append(" · ".join(labels))
        if b["note"]:
            lines.append(_notes(b["note"], ids, True))
        if run and run.get("pipeline_summary", {}).get("limit_reached"):
            lines.append("**PARTIAL (row limit)**")
        lines.append(_literal(json.dumps(b["data"], ensure_ascii=False, indent=2), "json"))
        if run:
            lines.append(_literal(f'Command: {run["command"]}\nParameters: '
                                  + json.dumps(run["params"], ensure_ascii=False)))
    return "\n\n".join(lines) + "\n"
