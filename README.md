# Kahani by Ping: Sentiment analysis (capability 1)

A small service that reads brand mentions (YouTube comments, Instagram, tweets, reviews) and returns,
for each one: polarity and score, emotions, aspect-level sentiment with quoted evidence, sarcasm,
purchase intent, a "needs attention" flag, language/script, and a one-line English gist.
It also rolls everything up into a brand summary (net sentiment, most praised, top complaints,
language mix, purchase intent).

Built for Indian audiences: Hinglish, Hindi in Devanagari, Tamil/Bengali/etc., slang
("paisa vasool", "bakwas", "chuna laga diya"), emoji, sarcasm, and off-topic comments under sponsored videos.

## Models

| Provider | What it does | Default model (env var to change) |
|---|---|---|
| `claude` (default) | Anthropic Messages API, structured outputs, low effort, server-side refusal fallback | `claude-opus-5-5` (`KAHANI_CLAUDE_MODEL`, `KAHANI_CLAUDE_EFFORT`) |
| `gemini` | google-genai, JSON schema output | `gemini-3.8-flash` (`KAHANI_GEMINI_MODEL`) |
| `ensemble` | Runs both. Claude's labels lead, scores are averaged, and disagreements are flagged with lower confidence. If one fails, the other is used. | |
| `mock` | Offline keyword matcher so the app runs without keys. Not real analysis. | |

For high-volume monitoring, `KAHANI_CLAUDE_MODEL=claude-haiku-5-5` is far cheaper; compare its labels on your own data first.

## Run it

Web page (same setup as Audience Voice: Streamlit + secrets + password). To put it online, follow [SETUP_WEB.md](SETUP_WEB.md).

```bash
pip install -r requirements.txt
cp .env.example .env        # paste ANTHROPIC_API_KEY, GEMINI_API_KEY, YOUTUBE_API_KEY
streamlit run app.py
```

### Brand report (one click)

The first tab, **Brand report**, is the pitch feature: type a brand name (e.g. Tata Sampann), press **Build report**, and it
collects mentions from every platform that has a key (plus any product or post links you add), reads them, and writes one report:

- a headline and summary a brand manager can take in quickly
- **what people praise** and **what they complain about**, as themes with real quotes and links
- **what stops people from buying** (price, availability, trust, health doubts, competitors...), with how content could answer each one
- a **per-platform breakdown** and **pitch angles** tied to the evidence
- **how viewers reacted to sponsored content**: paid influencer videos among the YouTube results (and any YouTube links you add)
  are flagged, and their comments are compared with comments on unpaid videos: sentiment, talk about buying, praise or
  criticism of the sponsorship itself ("paid review", "bought it because of you"), and how much is about the creator, not the brand

How a video is flagged as paid (`kahani/sponsorship.py`): YouTube's own "includes paid promotion" label
(`paidProductPlacementDetails`, one extra quota unit per 50 videos), then disclosure words in the title, description and tags
(#ad, #sponsored, "paid partnership", "sponsored by", "in association with", प्रायोजित; promo codes and affiliate links count
as "likely paid"), then, with Claude or Gemini, one short model call that confirms it and names the sponsor, so a video paid
for by a competitor is listed separately instead of counted as the brand's campaign (`KAHANI_SPONSOR_MODEL`).
Creators who don't disclose and don't use the label can still be missed.

Download it as a self-contained HTML page (Print → Save as PDF for a deck), Markdown, or JSON.
Quotes can only come from collected mentions: the write-up step cites mention ids, and any id it invents is dropped.
The write-up is one extra Claude call (`KAHANI_REPORT_MODEL`, `KAHANI_REPORT_EFFORT`, default `medium`); with Gemini selected, Gemini writes it.
API: `POST /v1/report` with `{"brand": "...", "links": [...]}`; add `?format=html` or `?format=md` for the finished page.

The page also has four ways in for raw analysis:

- **Search by brand:** collects current mentions from YouTube (comments on top videos), X, news, Reddit and Instagram hashtags.
- **Links (any platform):** paste YouTube, Instagram, Facebook, X, Reddit, Amazon, Flipkart or Google Maps links and it reads their comments or reviews. "Advanced" runs any Apify actor for other sites (Nykaa, Myntra, Quora...).
- **Paste comments** or **upload a CSV** from anywhere else.

Results include a by-platform breakdown.

| Platform | How it's read | Key |
|---|---|---|
| YouTube | YouTube Data API (official) | `YOUTUBE_API_KEY` |
| X / Twitter | X API v2 recent search (official, pay per use) | `X_BEARER_TOKEN` |
| News | Google News RSS | none |
| Instagram, Facebook, Amazon, Flipkart, Google Maps, Reddit | Apify actors (public pages) | `APIFY_TOKEN` |

A platform without its key is skipped with a note, and the rest still run. Actor ids and inputs are in `kahani/sources/apify.py`; override one with `KAHANI_APIFY_<PLATFORM>=owner/actor`.

API for other Kahani services:

- `uvicorn api:app --reload` then http://localhost:8000/docs (a plain HTML demo is at http://localhost:8000/)
- CLI: `python cli.py samples/chai_comments.csv --brand "Chaiwala Co." --provider ensemble --out result.json`
- Tests (offline): `python -m pytest -q tests`

## API

`POST /v1/sentiment/analyze`

```json
{
  "brand": "Chaiwala Co.",
  "brand_context": "Instant masala chai premix; competitors: Brand X",
  "provider": "claude",
  "mentions": [{"id": "1", "text": "Taste accha hai par price zyada hai", "source": "youtube"}]
}
```

`POST /v1/sentiment/analyze-csv` takes a multipart form: `brand`, `file` (CSV with a `text` column, optional `id`, `source`),
and optional `brand_context`, `provider`.

Mentions are sent in batches of 20 (`KAHANI_BATCH_SIZE`), 4 in parallel (`KAHANI_MAX_WORKERS`), up to 500 per request (`KAHANI_MAX_MENTIONS`).
A failed batch doesn't fail the request: the response lists it under `errors`.

## Layout

```
kahani/schema.py        data contracts (what every provider must return)
kahani/prompt.py        the shared labelling rubric, with Indian-language guidance
kahani/providers/       claude.py, gemini.py, mock.py
kahani/report.py        brand pitch report: gather, analyse, write up (with quotes checked against real mentions)
kahani/report_render.py report as a shareable HTML page or Markdown
kahani/sponsorship.py   paid influencer video detection (YouTube label, disclosure words, model check)
kahani/engine.py        batching, ensemble merge, brand summary
app.py                  Streamlit web page (YouTube link, paste, CSV)
api.py                  FastAPI service + plain HTML demo (static/index.html)
kahani/sources/         platform connectors: yt_api.py, x_api.py, news.py, apify.py
cli.py                  CSV in, summary out
samples/                18 sample comments for a fictional brand
```

## Next capabilities this plugs into

The per-mention output (aspects, purchase intent, sponsorship relevance) is the base for the higher-priority items in the sheet:
YouTube product review intelligence, purchase objection analysis, and sponsorship reaction analysis.
