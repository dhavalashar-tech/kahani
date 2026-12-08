"""Web page: paste a YouTube link (or comments, or a CSV) and see brand sentiment.

Run locally:   streamlit run app.py
Hosted:        Streamlit Community Cloud (see SETUP_WEB.md)
"""
from __future__ import annotations

import csv
import hmac
import io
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
for _k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
    if secret(_k):
        os.environ[_k] = secret(_k)

from kahani.engine import analyze  # noqa: E402  (after keys are in the environment)
from kahani.schema import AnalyzeRequest, AnalyzeResponse, Mention  # noqa: E402
from kahani.youtube import YouTubeError, extract_video_id, fetch_comments, fetch_video_info  # noqa: E402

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


@st.cache_data(ttl=3600, show_spinner=False)
def get_youtube(video_id: str, max_comments: int, order: str, yt_key: str):
    video = fetch_video_info(video_id, yt_key)
    comments = fetch_comments(video_id, yt_key, max_comments=max_comments, order=order)
    return video, [c.to_dict() for c in comments]


@st.cache_data(ttl=3600, show_spinner=False)
def run_analysis(brand: str, ctx: str, mentions: list[dict], provider: str) -> dict:
    req = AnalyzeRequest(brand=brand, brand_context=ctx or None, provider=provider,
                         mentions=[Mention(**m) for m in mentions])
    return analyze(req).model_dump(mode="json")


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
        "intent": m.purchase_intent.value, "author": m.author or "",
        **({"models agree": m.agreement} if res.provider == "ensemble" else {}),
    } for m in res.mentions]
    df = pd.DataFrame(rows)
    pick = st.multiselect("Show", ["positive", "negative", "mixed", "neutral"],
                          default=["positive", "negative", "mixed", "neutral"])
    st.dataframe(df[df.sentiment.isin(pick)], hide_index=True, width="stretch")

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

    tab_yt, tab_paste, tab_csv = st.tabs(["YouTube video", "Paste comments", "Upload CSV"])
    mentions: list[dict] | None = None

    with tab_yt:
        with st.form("yt"):
            url = st.text_input("YouTube video link", placeholder="https://www.youtube.com/watch?v=...")
            a, b = st.columns(2)
            max_c = a.select_slider("Comments to read", options=[50, 100, 250, 500], value=100)
            order = b.selectbox("Which comments", ["Top comments", "Newest first"])
            if st.form_submit_button("Analyse video comments", type="primary"):
                yt_key = secret("YOUTUBE_API_KEY")
                if not yt_key:
                    st.error("The app is missing its YouTube key. Add YOUTUBE_API_KEY in the app's Secrets settings.")
                else:
                    try:
                        vid = extract_video_id(url)
                        with st.spinner("Reading comments from YouTube..."):
                            video, raw = get_youtube(vid, max_c, "time" if order == "Newest first" else "relevance", yt_key)
                        st.info(f"**{video['title']}** · {video['channel']} · {len(raw)} comments")
                        if not brand:
                            brand = video["channel"]
                        ctx = ctx or f"Comments on the YouTube video '{video['title']}' by {video['channel']}"
                        mentions = [{"id": c["id"], "text": c["text"], "source": "youtube", "author": c["author"],
                                     "published_at": c["published_at"]} for c in raw if c["text"].strip()]
                    except ValueError:
                        st.error("That doesn't look like a YouTube video link.")
                    except YouTubeError as e:
                        st.error(str(e))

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
