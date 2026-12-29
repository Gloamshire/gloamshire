# Gloamshire

Fictional British mysteries, told in parts. One animated episode a day, made entirely on GitHub Actions.

The stories are original fiction. Scripts, narration and animation are made with AI, and every post says so.

## What runs each day

At 05:55 UTC, `.github/workflows/daily_tiktok.yml`:

1. exports the brand SVGs to PNG (`export_branding.py`)
2. refreshes the style brief (`research_trends.py`)
3. writes, voices, animates, mixes and schedules the episode (`pipeline.py`)
4. rebuilds the dashboard (`update_metrics.py`) and publishes it to GitHub Pages

Without a scheduler, the run is a test: the finished MP4 is attached to the run for 3 days and nothing is posted.

## Settings

In **Settings > Secrets and variables > Actions**:

| Name | Type | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | Secret | Optional and paid. Writes new stories once `stories/` runs out, and researches trends. Without it, everything is free. |
| `SCHEDULER_UPLOAD_URL` | Secret | https address that receives finished videos. Setting it turns posting on. |
| `SCHEDULER_API_KEY` | Secret | Optional bearer token for that address. |
| `DAILY_SLOTS` | Variable | Episodes a day, 1 to 3. Default 1. |
| `VIDEO_FPS` | Variable | 24 to 60. Default 30. |

The scheduler receives a multipart form: `video`, `caption`, `publish_at`, `timezone`, `is_aigc=true`, `playlist` and `idempotency_key`. Most scheduling apps need a small adapter to accept this.

## Entering your TikTok figures

**Actions > Daily TikTok episode > Run workflow**, tick "Only save the figures below", and copy the numbers from TikTok Studio. This repository and the dashboard are public, so anything you enter there is too.

## Font

Outfit, used under the SIL Open Font Licence 1.1.
