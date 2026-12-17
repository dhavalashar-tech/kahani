"""Turns a BrandReport into a shareable page (HTML, one self-contained file) or Markdown."""

from __future__ import annotations

from html import escape

from .report import BrandReport, Quote, ReactionStats, SponsoredPost, SponsoredReaction, Theme

PLATFORM_NAMES = {"youtube": "YouTube", "x": "X", "twitter": "X", "review": "Reviews", "news": "News", "reddit": "Reddit", "instagram": "Instagram",
                  "facebook": "Facebook", "amazon": "Amazon", "flipkart": "Flipkart", "google_maps": "Google Maps"}


def _pname(p: str | None) -> str:
    return PLATFORM_NAMES.get(p or "", (p or "other").title())


def _pct(n: int, d: int) -> str:
    return f"{round(100 * n / d)}%" if d else "0%"


# ---------------- HTML ----------------

CSS = """
.kr{--ink:#1d1b26;--muted:#6b6878;--line:#e7e4ee;--card:#faf9fc;--pos:#1f7a4d;--neg:#b3261e;--warn:#9a5b00;--accent:#5b3cc4;
font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans",sans-serif;color:var(--ink);line-height:1.5;
max-width:960px;margin:0 auto;padding:8px 4px 32px}
.kr *{box-sizing:border-box}
.kr .eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);font-weight:600}
.kr h1{font-size:34px;line-height:1.15;margin:4px 0 6px}
.kr .meta{color:var(--muted);font-size:13px}
.kr .headline{font-size:22px;line-height:1.35;font-weight:600;margin:22px 0 8px}
.kr .summary{font-size:16px;margin:0 0 20px;max-width:760px}
.kr .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:0 0 28px}
.kr .kpi{border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:#fff}
.kr .kpi b{display:block;font-size:24px;line-height:1.2}
.kr .kpi span{font-size:12px;color:var(--muted)}
.kr h2{font-size:20px;margin:30px 0 4px;padding-top:14px;border-top:1px solid var(--line)}
.kr .sub{color:var(--muted);font-size:13px;margin:0 0 12px}
.kr .theme{border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:8px;padding:12px 14px;margin:0 0 12px;background:var(--card)}
.kr .theme.pos{border-left-color:var(--pos)} .kr .theme.neg{border-left-color:var(--neg)} .kr .theme.obj{border-left-color:var(--warn)}
.kr .theme h3{font-size:16px;margin:0 0 2px;display:flex;justify-content:space-between;gap:12px}
.kr .theme h3 small{font-weight:400;color:var(--muted);font-size:12px;white-space:nowrap}
.kr .theme p{margin:2px 0 8px}
.kr .answer{font-size:14px;background:#fff6e5;border-radius:6px;padding:6px 10px;margin:6px 0 8px}
.kr blockquote{margin:6px 0;padding:6px 10px;border-left:2px solid var(--line);font-size:14px;background:#fff;border-radius:0 6px 6px 0}
.kr blockquote .en{display:block;color:var(--muted);font-size:13px}
.kr blockquote .src{display:block;color:var(--muted);font-size:12px;margin-top:2px}
.kr blockquote a{color:var(--muted)}
.kr table{border-collapse:collapse;width:100%;font-size:14px}
.kr th,.kr td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line)}
.kr th{font-size:12px;color:var(--muted);font-weight:600}
.kr .pos-t{color:var(--pos)} .kr .neg-t{color:var(--neg)}
.kr ol.angles li{margin:0 0 8px}
.kr .empty{color:var(--muted);font-style:italic}
.kr .theme.spn{border-left-color:#c2185b}
.kr .takeaway{font-size:16px;background:#fdf0f5;border-radius:8px;padding:10px 14px;margin:0 0 14px}
.kr .tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:10px;background:#fdf0f5;color:#8a1048;margin-left:6px}
.kr td small{color:var(--muted)}
.kr .notes{font-size:12px;color:var(--muted)} .kr .notes li{margin:0}
"""


def _quote_html(q: Quote) -> str:
    who = " · ".join(x for x in (_pname(q.source), q.author) if x)
    link = f' · <a href="{escape(q.url)}" target="_blank" rel="noopener">open</a>' if q.url else ""
    en = f'<span class="en">“{escape(q.english)}”</span>' if q.english else ""
    return f'<blockquote>“{escape(q.text)}”{en}<span class="src">{escape(who)}{link}</span></blockquote>'


def _themes_html(items: list[Theme], cls: str, empty: str) -> str:
    if not items:
        return f'<p class="empty">{escape(empty)}</p>'
    out = []
    for t in items:
        answer = getattr(t, "answer", "")
        ans = f'<div class="answer"><b>How to answer it:</b> {escape(answer)}</div>' if answer else ""
        out.append(
            f'<div class="theme {cls}"><h3>{escape(t.title)}<small>{t.mentions} mention{"s" * (t.mentions != 1)}</small></h3>'
            f'<p>{escape(t.detail)}</p>{ans}{"".join(_quote_html(q) for q in t.quotes)}</div>')
    return "".join(out)


def _views(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}K" if n >= 1e3 else str(n)


def _paid_tag(p: SponsoredPost) -> str:
    return "Paid" if p.paid == "paid" else "Likely paid"


def _sp_compare_rows(sp: SponsoredReaction):
    """(label, paid value, compare value) rows for the side-by-side table."""
    a, b = sp.sponsored, sp.compare
    if not a:
        return []

    def col(x: ReactionStats | None, f):
        return f(x) if x else "–"

    return [
        ("Comments read", col(a, lambda x: x.comments), col(b, lambda x: x.comments)),
        ("About the brand", col(a, lambda x: _pct(x.about_brand, x.comments)), col(b, lambda x: _pct(x.about_brand, x.comments))),
        ("Positive (of those about the brand)", col(a, lambda x: _pct(x.positive, x.about_brand)), col(b, lambda x: _pct(x.positive, x.about_brand))),
        ("Negative (of those about the brand)", col(a, lambda x: _pct(x.negative, x.about_brand)), col(b, lambda x: _pct(x.negative, x.about_brand))),
        ("Net sentiment", col(a, lambda x: f"{x.net:+.2f}"), col(b, lambda x: f"{x.net:+.2f}")),
        ("Talk about buying", col(a, lambda x: _pct(x.buying, x.comments)), col(b, lambda x: _pct(x.buying, x.comments))),
        ("Praise the sponsorship / trust the creator", col(a, lambda x: x.sponsorship_positive), col(b, lambda x: x.sponsorship_positive)),
        ("Criticise it ('paid review', 'sold out')", col(a, lambda x: x.sponsorship_negative), col(b, lambda x: x.sponsorship_negative)),
    ]


def _sponsored_html(sp: SponsoredReaction | None, brand: str) -> str:
    if sp is None:
        return ""
    head = ('<h2>How viewers reacted to sponsored content</h2><p class="sub">Paid influencer videos are found from '
            "YouTube's own paid-promotion label and disclosure words like #ad, “paid partnership” or “in association "
            "with”, then checked by the model for who the sponsor is.</p>")
    if not sp.posts:
        others = (f" {len(sp.other_brand_posts)} were paid for by other brands "
                  f"({escape(', '.join(sorted({p.sponsor or '?' for p in sp.other_brand_posts})))}).") if sp.other_brand_posts else ""
        return head + f'<p class="empty">Checked {sp.videos_checked} video(s): none look like paid promotions for {escape(brand)}.{others}</p>'

    def vrow(p: SponsoredPost) -> str:
        link = f'<a href="{escape(p.url)}" target="_blank" rel="noopener">{escape(p.title)}</a>' if p.url else escape(p.title)
        why = escape("; ".join(p.signals[:3]))
        spn = f" · sponsor: {escape(p.sponsor)}" if p.sponsor else ""
        return (f"<tr><td>{link}<span class='tag'>{_paid_tag(p)}</span><br><small>{why}{spn}</small></td>"
                f"<td>{escape(p.channel)}</td><td>{_views(p.views)}</td><td>{p.comments}</td></tr>")

    vids = ("<table><thead><tr><th>Video</th><th>Creator</th><th>Views</th><th>Comments read</th></tr></thead><tbody>"
            + "".join(vrow(p) for p in sp.posts) + "</tbody></table>")
    cmp_label = sp.compare.label if sp.compare else "Other"
    rows = "".join(f"<tr><td>{escape(k)}</td><td>{escape(str(a))}</td><td>{escape(str(b))}</td></tr>"
                   for k, a, b in _sp_compare_rows(sp))
    table = (f"<table style='margin-top:14px'><thead><tr><th></th><th>Paid videos</th><th>{escape(cmp_label)}</th></tr></thead>"
             f"<tbody>{rows}</tbody></table>")
    take = f'<div class="takeaway">{escape(sp.takeaway)}</div>' if sp.takeaway else ""
    others = ""
    if sp.other_brand_posts:
        others = ('<p class="sub" style="margin-top:12px">Also found paid videos for other brands (left out above): '
                  + escape("; ".join(f"{p.title} ({p.sponsor or 'sponsor unclear'})" for p in sp.other_brand_posts)) + "</p>")
    return (head + take + vids + table + "<h3 style='font-size:16px;margin:18px 0 8px'>What viewers said under the paid videos</h3>"
            + _themes_html(sp.themes, "spn", "No clear patterns in these comments yet.") + others)


def _sponsored_md(sp: SponsoredReaction | None, brand: str) -> str:
    if sp is None:
        return ""
    out = ["## How viewers reacted to sponsored content\n"]
    if not sp.posts:
        out.append(f"_Checked {sp.videos_checked} video(s): none look like paid promotions for {brand}._\n")
        return "\n".join(out)
    if sp.takeaway:
        out.append(f"**{sp.takeaway}**\n")
    out.append("| Video | Creator | Views | Comments read | Why flagged |\n|---|---|---|---|---|")
    cell = lambda t: (t or "").replace("|", "/").replace("\n", " ")  # noqa: E731
    out += [f"| [{cell(p.title)}]({p.url}) ({_paid_tag(p)}) | {cell(p.channel)} | {_views(p.views)} | {p.comments} | "
            f"{cell('; '.join(p.signals[:3]))}{' · sponsor: ' + cell(p.sponsor) if p.sponsor else ''} |" for p in sp.posts]
    rows = _sp_compare_rows(sp)
    if rows:
        out.append(f"\n| | Paid videos | {sp.compare.label if sp.compare else 'Other'} |\n|---|---|---|")
        out += [f"| {k} | {a} | {b} |" for k, a, b in rows]
    out.append("\n### What viewers said under the paid videos\n")
    out.append(_themes_md(sp.themes, "No clear patterns in these comments yet."))
    if sp.other_brand_posts:
        out.append("_Paid videos for other brands, left out above: "
                   + "; ".join(f"{p.title} ({p.sponsor or 'sponsor unclear'})" for p in sp.other_brand_posts) + "_\n")
    return "\n".join(out)


def to_html_fragment(r: BrandReport) -> str:
    """The report body, with its own scoped styles: safe to drop into another page (e.g. st.html)."""
    s = r.stats
    buying = sum(v for k, v in s.purchase_intent.items() if k in ("will_buy", "already_bought", "considering"))
    sources = ", ".join(_pname(p.platform) for p in r.platforms) or "no platforms"
    kpis = [
        (s.about_brand, "mentions about the brand"),
        (f"{s.net_sentiment:+.2f}", "net sentiment (−1 to +1)"),
        (_pct(s.positive, s.about_brand), "positive"),
        (_pct(s.negative, s.about_brand), "negative"),
        (buying, "talk about buying"),
        (s.needs_attention, "need attention"),
    ]
    rows = "".join(
        f"<tr><td>{escape(_pname(p.platform))}</td><td>{p.about_brand}</td>"
        f'<td class="pos-t">{_pct(p.positive, p.about_brand)}</td><td class="neg-t">{_pct(p.negative, p.about_brand)}</td>'
        f"<td>{p.net:+.2f}</td><td>{escape(p.top_praise or '–')}</td><td>{escape(p.top_complaint or '–')}</td></tr>"
        for p in r.platforms)
    angles = ("<ol class='angles'>" + "".join(f"<li>{escape(a)}</li>" for a in r.pitch_angles) + "</ol>"
              if r.pitch_angles else '<p class="empty">Run with Claude or Gemini to get pitch angles.</p>')
    notes = "".join(f"<li>{escape(n)}</li>" for n in r.coverage + r.errors)
    langs = ", ".join(f"{k} {v}" for k, v in list(s.languages.items())[:6])

    return f"""<div class="kr"><style>{CSS}</style>
<div class="eyebrow">Kahani by Ping · Brand report</div>
<h1>{escape(r.brand)}</h1>
<div class="meta">What people say online about {escape(r.brand)} · {escape(r.generated_at)} · from {escape(sources)}</div>
<div class="headline">{escape(r.headline)}</div>
<p class="summary">{escape(r.summary)}</p>
<div class="kpis">{"".join(f'<div class="kpi"><b>{escape(str(v))}</b><span>{escape(k)}</span></div>' for v, k in kpis)}</div>

<h2>What people praise</h2><p class="sub">Themes that come up again and again, in their own words.</p>
{_themes_html(r.praise, "pos", "Not enough praise to show yet.")}

<h2>What people complain about</h2><p class="sub">The problems people raise most.</p>
{_themes_html(r.complaints, "neg", "No clear complaints found.")}

<h2>What stops people from buying</h2><p class="sub">Reasons people hesitate, refuse, or stopped buying, and how content could answer them.</p>
{_themes_html(r.objections, "obj", "No purchase objections found in these mentions.")}

{_sponsored_html(r.sponsored, r.brand)}

<h2>By platform</h2><p class="sub">Where the conversation happens and how it differs.</p>
<table><thead><tr><th>Platform</th><th>Mentions</th><th>Positive</th><th>Negative</th><th>Net</th><th>Most praised</th><th>Top complaint</th></tr></thead>
<tbody>{rows}</tbody></table>

<h2>Pitch angles</h2><p class="sub">Content ideas backed by what people said above.</p>
{angles}

<h2>How this was made</h2>
<p class="sub">{s.total} public mentions read and labelled by {escape(r.provider)} (languages: {escape(langs or 'n/a')}); write-up by {escape(r.written_by)}.
Every quote is a real public comment, post, review or headline. Numbers cover only the mentions collected, not the whole internet.</p>
<ul class="notes">{notes}</ul>
</div>"""


def to_html(r: BrandReport) -> str:
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(r.brand)} · Kahani brand report</title></head>"
            f'<body style="margin:0;padding:24px;background:#fff">{to_html_fragment(r)}</body></html>')


# ---------------- Markdown ----------------


def _quote_md(q: Quote) -> str:
    who = " · ".join(x for x in (_pname(q.source), q.author) if x)
    en = f" _({q.english})_" if q.english else ""
    link = f" · [open]({q.url})" if q.url else ""
    return f"> “{q.text}”{en}  \n> — {who}{link}\n"


def _themes_md(items: list[Theme], empty: str) -> str:
    if not items:
        return f"_{empty}_\n"
    out = []
    for t in items:
        out.append(f"### {t.title} ({t.mentions} mention{'s' * (t.mentions != 1)})\n\n{t.detail}\n")
        if getattr(t, "answer", ""):
            out.append(f"**How to answer it:** {t.answer}\n")
        out += [_quote_md(q) for q in t.quotes]
    return "\n".join(out)


def to_markdown(r: BrandReport) -> str:
    s = r.stats
    rows = "\n".join(
        f"| {_pname(p.platform)} | {p.about_brand} | {_pct(p.positive, p.about_brand)} | {_pct(p.negative, p.about_brand)} "
        f"| {p.net:+.2f} | {p.top_praise or '–'} | {p.top_complaint or '–'} |" for p in r.platforms)
    angles = "\n".join(f"{i}. {a}" for i, a in enumerate(r.pitch_angles, 1)) or "_None yet._"
    notes = "\n".join(f"- {n}" for n in r.coverage + r.errors)
    return f"""# {r.brand}: what people say online

_Kahani by Ping · Brand report · {r.generated_at}_

**{r.headline}**

{r.summary}

| Mentions about the brand | Net sentiment | Positive | Negative | Need attention |
|---|---|---|---|---|
| {s.about_brand} | {s.net_sentiment:+.2f} | {_pct(s.positive, s.about_brand)} | {_pct(s.negative, s.about_brand)} | {s.needs_attention} |

## What people praise

{_themes_md(r.praise, "Not enough praise to show yet.")}

## What people complain about

{_themes_md(r.complaints, "No clear complaints found.")}

## What stops people from buying

{_themes_md(r.objections, "No purchase objections found in these mentions.")}

{_sponsored_md(r.sponsored, r.brand)}

## By platform

| Platform | Mentions | Positive | Negative | Net | Most praised | Top complaint |
|---|---|---|---|---|---|---|
{rows}

## Pitch angles

{angles}

## How this was made

{s.total} public mentions read and labelled by {r.provider}; write-up by {r.written_by}. Every quote is a real public comment, post, review or headline.

{notes}
"""
