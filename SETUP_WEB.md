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

## 4. Streamlit Community Cloud

1. Open share.streamlit.io and sign in with GitHub.
2. Click **Create app**, then choose the repo `kahani-sentiment`, the branch `main` and the file `app.py`.
3. Open *Advanced settings > Secrets* and paste this, with your keys filled in:

```toml
ANTHROPIC_API_KEY = "..."
GEMINI_API_KEY = "..."
YOUTUBE_API_KEY = "..."
APP_PASSWORD = "choose-a-password"
```

4. Click **Deploy**. Share the link and the password only with people who should spend your credits.

Every push to `main` on GitHub updates the app automatically.

## Run it on your computer instead

```bash
pip install -r requirements.txt
cp .env.example .env      # then paste your keys into .env
streamlit run app.py
```

Never paste keys into chat or commit them to GitHub. `.env` and `.streamlit/secrets.toml` are git-ignored.
