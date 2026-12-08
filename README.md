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

The page takes a **YouTube video link** (reads its comments), **pasted comments**, or a **CSV**.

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
kahani/engine.py        batching, ensemble merge, brand summary
app.py                  Streamlit web page (YouTube link, paste, CSV)
api.py                  FastAPI service + plain HTML demo (static/index.html)
kahani/youtube.py       YouTube comment fetch (same as Audience Voice)
cli.py                  CSV in, summary out
samples/                18 sample comments for a fictional brand
```

## Next capabilities this plugs into

The per-mention output (aspects, purchase intent, sponsorship relevance) is the base for the higher-priority items in the sheet:
YouTube product review intelligence, purchase objection analysis, and sponsorship reaction analysis.
