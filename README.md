# Gloamshire

Fictional British mysteries, made entirely on GitHub Actions. Four videos a day: two are whole stories in one video, and two are the next parts of longer stories.

The stories are original fiction. Scripts, narration and animation are made with AI, and every post carries TikTok's AI-generated label, which TikTok requires for realistic AI voices.

## What runs each day

At 07:50 UTC, and again at 14:50 and 22:50 to top up the queue as posts go out, `.github/workflows/daily_tiktok.yml`:

1. exports the brand SVGs to PNG (`export_branding.py`)
2. refreshes the style brief (`research_trends.py`)
3. writes, voices, animates, mixes and schedules the episode (`pipeline.py`)
4. rebuilds the dashboard (`update_metrics.py`) and publishes it to GitHub Pages

Until `BUFFER_API_KEY` is set, the run is a test: the finished MP4 is attached to the run for 3 days and nothing is posted.

## Automatic posting

`posting.py` uploads each episode to Buffer, which publishes it on TikTok at the scheduled time with the AI-generated label on. Buffer's free plan is enough: it holds 10 scheduled posts, which is two days or more at four a day.

1. Connect the TikTok account to Buffer.
2. In Buffer, open **Settings > API** and create a key with every permission ticked.
3. Save it here as the repository secret `BUFFER_API_KEY`.
4. Run the workflow with "Only check the TikTok connection" ticked.

The first live episode is Part 1 of the first story in `stories/` that hasn't been posted. To stop posting, delete the secret. If a post fails, the next day's run fails too and GitHub emails the repository owner.

## Evening check

After the upload time, `.github/workflows/evening_check.yml` checks that the episodes went out, all of today's were made, the last runs worked and the dashboard loads. It resends a post that TikTok turned down and rebuilds a missing episode, once each. Anything else fails the run, so GitHub emails the owner. The result is on the `status` branch.

At about 23:00 London time a scheduled Claude task reads that result. It looks for the cause of any problem and proposes a fix as a pull request, which is never merged automatically. It also drafts replies to new comments, following [REPLIES.md](REPLIES.md). `.github/workflows/send_replies.yml` checks them and sends them through Buffer. Nobody reads the replies before they are sent. To stop them, disable that workflow.

## New stories

A scheduled Claude task follows [stories/README.md](stories/README.md), writes new stories before the saved ones run out, and pushes them to a `claude/` branch. `.github/workflows/add_stories.yml` checks them and copies them to main. It refuses a branch that changes anything other than new story files. Nobody reads the stories before they are posted. When fewer than 14 episodes (two days) are left, the daily run fails so that GitHub emails the owner.

## Learning from the figures

Each daily run reads every episode's views, likes, comments, shares and average watch time from Buffer, which updates them once a day. They are stored in `metrics.json` and shown on the dashboard. On Sundays a scheduled Claude task compares them and writes what it learned to `stories/LESSONS.md`, which the story writer reads. `.github/workflows/save_lessons.yml` lets that one file through and nothing else.

## Settings

In **Settings > Secrets and variables > Actions**:

| Name | Type | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | Secret | Optional and paid. Writes new stories once `stories/` runs out, and researches trends. Without it, everything is free. |
| `BUFFER_API_KEY` | Secret | Turns on posting to TikTok through Buffer. |
| `TIKTOK_CHANNEL` | Variable | TikTok username. Only needed when Buffer has more than one TikTok channel. |
| `SCHEDULER_UPLOAD_URL` | Secret | Instead of Buffer: an https address that receives finished videos. |
| `SCHEDULER_API_KEY` | Secret | Optional bearer token for that address. |
| `DAILY_SLOTS` | Variable | Videos a day, 1 to 7. Slots 1 and 2 take whole stories, the others take stories in parts. Default 1, set to 4. |
| `VIDEO_FPS` | Variable | 24 to 60. Default 30. |

That address receives a multipart form: `video`, `caption`, `publish_at`, `timezone`, `is_aigc=true`, `playlist` and `idempotency_key`. Most scheduling apps need a small adapter to accept this.

## Entering your TikTok figures

**Actions > Daily TikTok episode > Run workflow**, tick "Only save the figures below", and copy the numbers from TikTok Studio. Only followers, completion rate, qualified views and rewards need this; the rest comes from Buffer. This repository and the dashboard are public, so anything you enter there is too.

## Font

Outfit, used under the SIL Open Font Licence 1.1.
