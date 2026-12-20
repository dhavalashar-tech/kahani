"""Web page: paste a YouTube link (or comments, or a CSV) and see brand sentiment.

Run locally:   streamlit run app.py
Hosted:        Streamlit Community Cloud (see SETUP_WEB.md)
"""
from __future__ import annotations

import csv
import hmac
import io
import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

HERE = Path(__file__).resolve().parent
st.set_page_config(page_title="Kahani · Sentiment", page_icon="📊", layout="wide")


def secret(name: str) -> str:
    try:
        v = st.secrets.get(name)
        if v:
            return str(v)
    except Exception:
        pass
    return os.environ.get(name, "")


# Make the SDKs see keys whether they came from Streamlit secrets or the environment.
for _k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "YOUTUBE_API_KEY", "X_BEARER_TOKEN", "APIFY_TOKEN"):
    if secret(_k):
        os.environ[_k] = secret(_k)

from kahani.engine import analyze  # noqa: E402  (after keys are in the environment)
from kahani.schema import AnalyzeRequest, AnalyzeResponse, Mention  # noqa: E402
from kahani.report import ALL_PLATFORMS, BrandReport, compose, off_topic_warning  # noqa: E402
from kahani.report_render import to_html, to_html_fragment, to_markdown  # noqa: E402
from kahani.sources import SEARCH_PLATFORMS, apify, dedupe, fetch_links, search_brand  # noqa: E402

MODELS = {
    "Claude": "claude",
    "Gemini": "gemini",
    "Claude + Gemini (compare)": "ensemble",
    "Offline demo (keyword match, no keys)": "mock",
}


def password_ok() -> bool:
    """If APP_PASSWORD is set, ask for it once per browser session so strangers can't spend your credits."""
    pw = secret("APP_PASSWORD")
    if not pw or st.session_state.get("authed"):
        return True
    st.title("Kahani · Sentiment")
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, pw):
            st.session_state.authed = True
            st.rerun()
        st.error("That password is not right.")
    return False


@st.cache_data(ttl=1800, show_spinner=False)
def get_search(brand: str, platforms: tuple[str, ...], per: int, terms: tuple[str, ...] = ()):
    r = search_brand(brand, list(platforms), per, list(terms) or None)
    return [m.model_dump() for m in dedupe(r.mentions)], r.notes


@st.cache_data(ttl=1800, show_spinner=False)
def get_links(urls: tuple[str, ...], per: int):
    r = fetch_links(list(urls), per)
    return [m.model_dump() for m in dedupe(r.mentions)], r.notes


def show_notes(notes: list[str]):
    for n in notes:
        (st.warning if ("skipped" in n or "failed" in n or "Not a supported" in n) else st.caption)(n)


@st.cache_data(ttl=3600, show_spinner=False)
def run_analysis(brand: str, ctx: str, mentions: list[dict], provider: str) -> dict:
    req = AnalyzeRequest(brand=brand, brand_context=ctx or None, provider=provider,
                         mentions=[Mention(**m) for m in mentions])
    return analyze(req).model_dump(mode="json")


@st.cache_data(ttl=3600, show_spinner=False)
def run_report(brand: str, ctx: str, plats: tuple[str, ...], per: int, urls: tuple[str, ...], provider: str,
               terms: tuple[str, ...] = ()):
    """Gather from every platform + links, analyse, write up. Each step reuses the caches above."""
    mentions, notes = get_search(brand, plats, per, terms)
    if urls:
        more, more_notes = get_links(urls, per)
        mentions, notes = [m.model_dump() for m in dedupe([Mention(**x) for x in mentions + more])], notes + more_notes
    mentions = mentions[:500]
    if not mentions:
        return None, notes
    res = AnalyzeResponse.model_validate(run_analysis(brand, ctx, mentions, provider))
    return compose(res, ctx or None, notes).model_dump(mode="json"), notes


def show_report(r: BrandReport):
    slug = "".join(c if c.isalnum() else "-" for c in r.brand.lower()).strip("-") or "brand"
    d1, d2, d3 = st.columns(3)
    d1.download_button("Download report (HTML, to share)", to_html(r), file_name=f"kahani-report-{slug}.html",
                       mime="text/html", type="primary")
    d2.download_button("Download report (Markdown)", to_markdown(r), file_name=f"kahani-report-{slug}.md",
                       mime="text/markdown")
    d3.download_button("Download data (JSON)", r.model_dump_json(indent=2), file_name=f"kahani-report-{slug}.json",
                       mime="application/json")
    st.caption("The HTML file opens in any browser, and Print → Save as PDF turns it into a PDF for the pitch deck.")
    warn = off_topic_warning(r.brand, r.stats.total, r.stats.about_brand)
    if warn:
        st.warning(warn)
    st.html(to_html_fragment(r))


def show(res: AnalyzeResponse):
    s = res.summary
    for e in res.errors:
        st.warning(e)
    if not res.mentions:
        st.error("No mentions were analysed. Check the messages above.")
        return

    c = st.columns(6)
    c[0].metric("Net sentiment", f"{s.net_sentiment:+.2f}", help="(positive − negative) ÷ mentions about the brand")
    c[1].metric("Positive", s.positive)
    c[2].metric("Negative", s.negative)
    c[3].metric("Mixed / neutral", s.mixed + s.neutral)
    c[4].metric("Sarcastic", s.sarcastic)
    c[5].metric("Needs attention", s.needs_attention)
    st.caption(f"{s.about_brand} of {s.total} mentions are about the brand · "
               f"languages: {', '.join(f'{k} {v}' for k, v in s.languages.items())} · model: {res.provider}")

    left, right = st.columns(2)
    with left:
        st.subheader("Most praised")
        if s.top_praised:
            st.dataframe(pd.DataFrame([{"aspect": a.aspect, "category": a.category.value, "mentions": a.positive}
                                       for a in s.top_praised]), hide_index=True, width="stretch")
        else:
            st.write("Nothing specific yet.")
    with right:
        st.subheader("Top complaints")
        if s.top_complaints:
            st.dataframe(pd.DataFrame([{"aspect": a.aspect, "category": a.category.value, "mentions": a.negative}
                                       for a in s.top_complaints]), hide_index=True, width="stretch")
        else:
            st.write("No complaints found.")

    left, right = st.columns(2)
    with left:
        st.subheader("Emotions")
        if s.emotions:
            st.bar_chart(pd.Series(s.emotions, name="mentions"), horizontal=True)
    with right:
        st.subheader("Purchase intent")
        st.bar_chart(pd.Series(s.purchase_intent, name="mentions"), horizontal=True)

    if len(s.sources) > 1:
        st.subheader("By platform")
        by = pd.DataFrame([{"platform": m.source or "unknown", "polarity": m.polarity.value, "score": m.score}
                           for m in res.mentions if m.about_brand])
        if not by.empty:
            t = by.pivot_table(index="platform", columns="polarity", values="score", aggfunc="count", fill_value=0)
            t["avg score"] = by.groupby("platform")["score"].mean().round(2)
            st.dataframe(t, width="stretch")

    urgent = [m for m in res.mentions if m.needs_attention]
    if urgent:
        st.subheader(f"⚠ Needs attention ({len(urgent)})")
        for m in urgent:
            st.markdown(f"- **{m.english_gist}**  \n  _{m.text}_")

    st.subheader("All mentions")
    rows = [{
        "sentiment": m.polarity.value, "score": m.score, "mention": m.text, "meaning": m.english_gist,
        "aspects": ", ".join(f"{a.aspect} ({a.polarity.value})" for a in m.aspects),
        "emotions": ", ".join(e.value for e in m.emotions), "sarcasm": m.is_sarcastic,
        "attention": m.needs_attention, "about brand": m.about_brand, "language": m.language,
        "intent": m.purchase_intent.value, "platform": m.source or "", "author": m.author or "", "link": m.url or "",
        **({"models agree": m.agreement} if res.provider == "ensemble" else {}),
    } for m in res.mentions]
    df = pd.DataFrame(rows)
    pick = st.multiselect("Show", ["positive", "negative", "mixed", "neutral"],
                          default=["positive", "negative", "mixed", "neutral"])
    st.dataframe(df[df.sentiment.isin(pick)], hide_index=True, width="stretch",
                 column_config={"link": st.column_config.LinkColumn("link", display_text="open")})

    d1, d2 = st.columns(2)
    d1.download_button("Download table (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"kahani-sentiment-{s.brand}.csv", mime="text/csv")
    d2.download_button("Download full data (JSON)", res.model_dump_json(indent=2),
                       file_name=f"kahani-sentiment-{s.brand}.json", mime="application/json")


if password_ok():
    st.title("Kahani · Sentiment")
    st.caption("What people feel about a brand: English, Hinglish, Hindi and other Indian languages.")

    c1, c2, c3 = st.columns([2, 3, 2])
    brand = c1.text_input("Brand", placeholder="e.g. Chaiwala Co.")
    ctx = c2.text_input("About the brand (optional)", placeholder="Category, products, competitors, campaign")
    provider = MODELS[c3.selectbox("Model", list(MODELS))]
    if provider == "ensemble" and not (secret("GEMINI_API_KEY") or secret("GOOGLE_API_KEY")):
        st.info("No Gemini key is set, so Claude alone will be used. Add GEMINI_API_KEY in the app's "
                "Secrets to compare both models.")
        provider = "claude"

    tab_report, tab_search, tab_links, tab_paste, tab_csv = st.tabs(
        ["Brand report", "Search by brand", "Links (any platform)", "Paste comments", "Upload CSV"])
    mentions: list[dict] | None = None

    with tab_report:
        with st.form("report"):
            st.caption("One click: collects what people say about the brand on every platform that has a key, "
                       "reads it all, and writes a pitch-ready report: what people praise, complaints, what stops "
                       "them buying, real quotes, a per-platform breakdown, and how viewers reacted to paid influencer "
                       "videos. Platforms without a key are skipped.")
            r_terms = st.text_input(
                "Search words (optional)", key="r_terms",
                placeholder="Use when the brand name is also an everyday word, e.g. boAt earbuds, boAt Airdopes",
                help="Comma-separated. Each platform searches for these instead of the bare brand name.")
            r_plats = st.multiselect("Platforms", ALL_PLATFORMS, default=ALL_PLATFORMS,
                                     format_func=SEARCH_PLATFORMS.get, key="r_plats")
            r_per = st.select_slider("Mentions per platform", options=[25, 50, 100, 200], value=100, key="r_per")
            r_links = st.text_area("Also include these links (optional)", height=90,
                                   placeholder="Amazon or Flipkart product pages, the brand's Instagram posts, "
                                               "YouTube reviews... one per line")
            if st.form_submit_button("Build report", type="primary"):
                if not brand:
                    st.error("Add the brand name first.")
                elif provider == "mock":
                    st.warning("The offline demo can't write a real report. Pick Claude or Gemini above.")
                else:
                    urls = tuple(u.strip() for u in r_links.splitlines() if u.strip())
                    terms = tuple(t.strip() for t in r_terms.split(",") if t.strip())
                    with st.spinner(f"Collecting and reading everything about {brand}. "
                                    "This takes one to three minutes..."):
                        rep, notes = run_report(brand, ctx, tuple(r_plats), r_per, urls, provider, terms)
                    show_notes(notes)
                    if rep is None:
                        st.error("No mentions found. Check the platform notes above, or add links.")
                    st.session_state.brand_report = rep
        if st.session_state.get("brand_report"):
            show_report(BrandReport.model_validate(st.session_state.brand_report))

    with tab_search:
        with st.form("search"):
            st.caption("Finds what people are saying about the brand right now. Each platform needs its key "
                       "(see the setup guide); platforms without one are skipped.")
            plats = st.multiselect("Platforms", list(SEARCH_PLATFORMS), default=["youtube", "x", "news"],
                                   format_func=SEARCH_PLATFORMS.get)
            per = st.select_slider("Mentions per platform", options=[25, 50, 100, 200], value=50)
            if st.form_submit_button("Search and analyse", type="primary"):
                if not brand:
                    st.error("Add the brand name first.")
                elif plats:
                    with st.spinner("Collecting mentions from " + ", ".join(plats) + "..."):
                        got, notes = get_search(brand, tuple(plats), per)
                    show_notes(notes)
                    mentions = got

    with tab_links:
        with st.form("links"):
            st.caption("Paste links, one per line: YouTube videos, Instagram posts or reels, Facebook posts, "
                       "X posts, Reddit threads, Amazon or Flipkart products, Google Maps places.")
            links = st.text_area("Links", height=140, placeholder="https://www.instagram.com/p/...\nhttps://www.amazon.in/dp/...")
            per_link = st.select_slider("Comments or reviews per link", options=[25, 50, 100, 250, 500], value=100)
            if st.form_submit_button("Fetch and analyse", type="primary"):
                urls = tuple(u.strip() for u in links.splitlines() if u.strip())
                if urls:
                    with st.spinner(f"Reading {len(urls)} link(s). Instagram, Amazon and similar can take a few minutes..."):
                        got, notes = get_links(urls, per_link)
                    show_notes(notes)
                    mentions = got
        with st.expander("Advanced: run any Apify actor (for platforms not listed above)"):
            with st.form("custom"):
                actor = st.text_input("Actor id", placeholder="owner/actor-name")
                src_name = st.text_input("Source name", placeholder="e.g. nykaa, quora, myntra")
                run_input = st.text_area("Actor input (JSON, copy from the actor's Apify page)", height=120)
                if st.form_submit_button("Run and analyse"):
                    try:
                        payload = json.loads(run_input or "{}")
                        if not secret("APIFY_TOKEN"):
                            st.error("Add APIFY_TOKEN in the app's Secrets settings.")
                        else:
                            with st.spinner("Running the actor..."):
                                got = apify.custom(actor.strip(), payload, secret("APIFY_TOKEN"), src_name.strip() or "other")
                            st.info(f"{len(got)} items")
                            mentions = [m.model_dump() for m in got]
                    except json.JSONDecodeError:
                        st.error("The actor input isn't valid JSON.")
                    except Exception as e:
                        st.error(f"The actor run failed: {e}")

    with tab_paste:
        with st.form("paste"):
            text = st.text_area("One mention per line", height=200,
                                value=(HERE / "samples" / "paste_example.txt").read_text(encoding="utf-8"))
            if st.form_submit_button("Analyse", type="primary"):
                mentions = [{"id": str(i), "text": t.strip()} for i, t in enumerate(text.splitlines(), 1) if t.strip()]

    with tab_csv:
        with st.form("csv"):
            up = st.file_uploader("CSV with a 'text' column (optional: id, source, author)", type="csv")
            if st.form_submit_button("Analyse", type="primary") and up:
                rows = list(csv.DictReader(io.StringIO(up.getvalue().decode("utf-8-sig"))))
                if not rows or "text" not in rows[0]:
                    st.error("The CSV needs a column called 'text'.")
                else:
                    mentions = [{"id": r.get("id") or str(i), "text": r["text"], "source": r.get("source") or None,
                                 "author": r.get("author") or None}
                                for i, r in enumerate(rows, 1) if (r.get("text") or "").strip()][:500]

    if mentions is not None:
        if not mentions:
            st.warning("There was nothing to analyse.")
        elif not brand:
            st.error("Add the brand name first.")
        else:
            with st.spinner(f"Reading {len(mentions)} mentions. This usually takes under a minute..."):
                st.session_state.result = run_analysis(brand, ctx, mentions, provider)

    if st.session_state.get("result"):
        st.divider()
        show(AnalyzeResponse.model_validate(st.session_state.result))
