# Put Kahani Sentiment online (same setup as Audience Voice)

About 15 minutes. You need a GitHub account (this repo), a Google account and an Anthropic account.

## 1. Google Cloud: YouTube key

You can reuse the Google Cloud project and YouTube key you made for Audience Voice. To make new ones:

1. Open console.cloud.google.com and create a project, for example `kahani`.
2. *APIs & Services > Library*: search **YouTube Data API v3** and click **Enable**.
3. *APIs & Services > Credentials > Create credentials > API key*. Click **Restrict key**, choose *YouTube Data API v3*, and save.

## 2. Gemini key (only for the Gemini and "Claude + Gemini" options)

1. Open aistudio.google.com and click **Get API key**.
2. Choose the same Google Cloud project (`kahani`) and create the key.

## 3. Claude key

1. Open console.anthropic.com and go to *Settings > API keys*.
2. Click **Create key**. You can reuse the Audience Voice key, but a separate key lets you see each product's cost on its own.

## 4. Other platforms (optional, add any time)

Each key turns on more platforms. Without it, that platform is skipped and everything else still works.

| Key | Turns on | Where to get it | Cost |
|---|---|---|---|
| `YOUTUBE_API_KEY` | YouTube search and video links | step 1 | free (10,000 units a day) |
| *(none)* | News headlines | Google News, nothing to set up | free |
| `X_BEARER_TOKEN` | X / Twitter search (last 7 days) and replies to a post | developer.x.com > Developer Console: add credits, create an app, copy the **Bearer Token** | about $0.005 per post read |
| `APIFY_TOKEN` | Instagram, Facebook, Amazon, Flipkart, Google Maps reviews, Reddit, and any other site through "Advanced" | console.apify.com > Settings > API & Integrations > Personal API token | about $2 per 1,000 comments; free plan includes $5 a month |

Apify reads public pages, so it can break when a platform changes its site, and some platforms' terms limit commercial use of scraped data. Each run is capped at $2 (`KAHANI_APIFY_MAX_USD`).

## 5. Streamlit Community Cloud

1. Open share.streamlit.io and sign in with GitHub.
2. Click **Create app**, then choose the repo `kahani-sentiment`, the branch `main` and the file `app.py`.
3. Open *Advanced settings > Secrets* and paste this, with your keys filled in:

```toml
ANTHROPIC_API_KEY = "..."
GEMINI_API_KEY = "..."
YOUTUBE_API_KEY = "..."
X_BEARER_TOKEN = "..."
APIFY_TOKEN = "..."
APP_PASSWORD = "choose-a-password"
```

Leave out any key you don't have yet.

4. Click **Deploy**. Share the link and the password only with people who should spend your credits.

Every push to `main` on GitHub updates the app automatically.

## Run it on your computer instead

```bash
pip install -r requirements.txt
cp .env.example .env      # then paste your keys into .env
streamlit run app.py
```

Never paste keys into chat or commit them to GitHub. `.env` and `.streamlit/secrets.toml` are git-ignored.
