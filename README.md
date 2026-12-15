# ✂️ StreamClipper

Automatically finds and cuts the **funniest / hypest moments** from Twitch, Kick and TikTok streamers,
from past videos **and from live streams while they're happening (including TikTok LIVE)**.

## How it picks moments
Each second of the video gets a score from:
- **Audio spikes**: sudden yelling, screaming, laughing or hype compared to the minute around it.
- **Chat explosions** (Twitch VODs, Twitch live, TikTok LIVE): bursts of messages, weighted extra for `KEKW`, `LUL`, `LMAO`, `😂`, `💀`, `Pog`, `clip it`…

The top moments (no overlaps) become clips, with lead-in before the peak so the joke has its setup.
You can also export **vertical 9:16** versions ready for TikTok, Shorts and Reels.

## Setup (once)
1. Install **Python 3.10+** and **ffmpeg** (Windows: `winget install ffmpeg`, Mac: `brew install ffmpeg`).
2. In this folder:
   ```
   pip install -r requirements.txt
   ```

## Use the dashboard
```
python -m clipper web
```
Open http://localhost:5000, then:
- **Add streamers**: type a name and pick a platform, or paste a channel URL.
- **🔴 Watch & clip LIVE streams**: keeps checking every streamer. When one goes live it records the stream
  and drops clips into the dashboard *during* the stream. Each streamer shows `● LIVE · clipping` or `offline`.
- **Scan videos**: grabs each streamer's latest videos and clips them (already-clipped videos are skipped).
- **Clip a single video**: paste any VOD, Kick video or TikTok URL.
- Watch, download or delete clips. Files are saved in `data/clips/`.

## Or use the command line
```
python -m clipper add xqc -p twitch
python -m clipper add https://kick.com/somestreamer
python -m clipper add @someone -p tiktok
python -m clipper list
python -m clipper remove twitch xqc

python -m clipper clip https://www.twitch.tv/videos/123456789 -n 8 --vertical
python -m clipper scan                # clip new videos from everyone once
python -m clipper scan --every 60     # keep running, check every hour
python -m clipper live                # watch everyone & clip live streams (Ctrl+C to stop)

python -m clipper set clips_per_video 8
python -m clipper set sensitivity 1.5   # lower = more clips
python -m clipper set vertical true
python -m clipper set live_clips_per_hour 10
python -m clipper set live_check_minutes 1
```

## Live mode details
- Records in 30-second pieces and only keeps the last ~4 minutes on disk, so a 10-hour stream doesn't fill your drive.
- Each new piece is checked as soon as it's recorded, so a clip appears about 30–60 seconds after the moment.
- Chat used for live: **Twitch** (built in, no login needed) and **TikTok LIVE** (needs the optional `TikTokLive`
  package from requirements.txt, otherwise audio only). Kick live is audio only.
- `live_clips_per_hour` stops it flooding you with clips during a long, loud stream.
- Your computer has to stay on with live mode running. It only clips streams it's watching.

## Notes
- Long VODs (6h+) are big downloads. The video is deleted after clipping and only the clips are kept.
- TikTok profile scanning depends on yt-dlp and sometimes breaks when TikTok changes its site.
  Pasting single TikTok video URLs always works. Run `pip install -U yt-dlp` to get fixes.
- Kick is sometimes blocked by Cloudflare for automated tools. If Kick fails, update yt-dlp first.
- Only repost clips you have the rights or the streamer's permission to use.
