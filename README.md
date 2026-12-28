# ✂️ StreamClipper

Automatically finds and cuts the **funniest / hypest moments** from Twitch, YouTube, Kick and TikTok streamers,
from past videos **and from live streams while they're happening (including TikTok LIVE)**.

## How it picks moments
Each second of the video gets a score from:
- **Audio spikes**: sudden yelling, screaming, laughing or hype compared to the minute around it.
- **Chat explosions** (Twitch VODs, YouTube stream replays, Twitch live, TikTok LIVE): bursts of messages, weighted extra for `KEKW`, `LUL`, `LMAO`, `😂`, `💀`, `Pog`, `clip it`…

The top moments (no overlaps) become clips, with lead-in before the peak so the joke has its setup.
Clips grow (up to 60s) while the moment keeps going and start and end on a pause, so they don't cut someone off mid-word.
You can also export **vertical 9:16** versions ready for TikTok, Shorts and Reels.

**Auto captions & titles** (on your PC): every clip is transcribed with Whisper. It gets big TikTok-style captions
(current word in yellow) burned in, plus a quote of what was said at the peak to use as a title.
Install with `pip install -r requirements-captions.txt` (the Windows installer does it for you).

**It learns from you:** rate clips 👍/👎. Once you've rated a few, it raises the bar for weak moments and
weighs chat vs. audio the way you like. The new values show in Settings.

**Your streamers are remembered** on each phone/computer you use. If the server loses its data
(Render's free plan does when it restarts), opening the site brings them back automatically.

## Setup (once)
1. Install **Python 3.10+** and **ffmpeg** (Windows: `winget install ffmpeg`, Mac: `brew install ffmpeg`).
2. In this folder:
   ```
   pip install -r requirements.txt
   pip install -r requirements-captions.txt    # optional: auto captions & titles
   ```

## Put it online as a website (no PC needed)
Runs on [Render](https://render.com) so you can open it from any phone or computer, anywhere.
1. Sign in to render.com with GitHub.
2. Click **New → Blueprint**, pick this repo and click **Connect**.
3. When it asks for **APP_PASSWORD**, type the password you want for the site.
4. Click **Apply** or **Deploy**, wait a few minutes, then open the `….onrender.com` link at the top of the page.

Notes on Render's **free** plan:
- It falls asleep after 15 minutes with nobody on the site. The first visit after that takes about a minute,
  and live watching pauses while it's asleep.
- Clips are wiped when it restarts, so download the ones you want to keep. Your streamers and settings
  come back automatically from your browser.
- Auto captions aren't installed online (too heavy for the free plan). Use your PC for captioned clips.
- Render's paid **Starter** plan stays awake. Add a **Disk** mounted at `/var/data` and set
  `CLIPPER_DATA=/var/data` to keep clips and streamers across restarts.
- Some sites block servers in data centers. YouTube is the strictest ("confirm you're not a bot"),
  then TikTok and Kick. Twitch usually works. Run it on your own PC for those.

## Easiest on your own PC: install it as an app (Windows)
After installing Python and ffmpeg, double-click **`Install StreamClipper.bat`**.
It installs everything and puts a **StreamClipper** icon on your desktop.

Double-click that icon to open StreamClipper in its own window, with no console.
- Closing the window keeps it running in the background, so live clipping keeps going.
  Double-click the icon again to bring the window back.
- Click **⏻ Quit** in the top corner to stop it completely.
- Anything it logs goes to `data/app.log`.

## Updating the PC version

Click **⬆ Update** at the top of the dashboard (it says **⬆ Update available** when there's a new
version). StreamClipper downloads the newest version, keeps your streamers, clips and settings,
and restarts by itself. The website version updates on its own.

## On your iPhone (like an app)
With StreamClipper running on your PC and your phone on the same Wi-Fi:
1. Open Safari and go to `http://<your PC's IP>:5000` (shown in the console as "Running on…", or run `ipconfig`).
2. Tap **Share → Add to Home Screen → Add**.
3. Open it from the home-screen icon. It runs full-screen like a normal app.

## Use the dashboard
```
python -m clipper web     # or: python -m clipper app   (opens in its own window)
```
Open http://localhost:5000, then:
- **Add streamers**: type a name and pick a platform, or paste a channel URL. A profile card pops up as you type
  (picture, name, followers, bio, and whether they're live) so you know it's the right person.
  Tap a saved streamer to see their card again.
- **🔴 Watch & clip LIVE streams**: keeps checking every streamer. When one goes live it records the stream
  and drops clips into the dashboard *during* the stream. Each streamer shows `● LIVE · clipping` or `offline`.
- **Scan videos**: grabs each streamer's latest videos and clips them (already-clipped videos are skipped).
- **Clip a single video**: paste any VOD, Kick video or TikTok URL.
- Watch, download or delete clips. Files are saved in `data/clips/`.

## IRL streamers
Set the loadout's **Game** to `IRL` (a channel name with "IRL" or "Streets" in it, like *Clip The Streets*, is picked up automatically). Game clipping is unchanged; for IRL:
- **Judged on what happens, not how loud:** confrontations, security/police, strangers, laughing, "chat look at this", falls and wild moments count; thanking subs, mic checks and calm walking-and-talking are skipped.
- **Clips tell the whole story** (needs Auto captions, PC app): the clip starts at the setup ("chat look at this guy…") and ends when the reaction is over, never mid-sentence.
- **Only IRL / Just Chatting parts** are clipped (game parts of the stream are skipped).
- **TikTok layout:** Auto uses *Zoom* for IRL (people bigger). Settings → TikTok layout also has Fit and Fill.
- Titles, captions and hashtags are written for IRL (#irl, #irlclips…, no game words).

## Team chat - send clips to your partner
Nothing extra to set up: the chat goes through your StreamClipper website (the Render one), like a mailbox.
1. On each PC: **Settings → 👥 Team** → type **Your name** and the **Website password** (the one you open the website with) → **Save settings**.
2. Press **📨 Send** on a clip, add a note, press Send.
3. Your partner gets a red number on the **💬** button (bottom-right). He watches the clip in the chat and taps **📤 Post**. The clip is also added to his clip list.

The website only keeps a message until the other PC picks it up (then deletes the video). If the website was asleep, the first message can take about a minute.

## Only clips while the window is open (PC app)
Closing the StreamClipper window keeps it ready in the background, but **nothing gets clipped or recorded**: live watching pauses (it finishes the clips of what it already recorded) and starts again by itself when you open StreamClipper. The 🚨 alarm still checks and shows a **Windows notification** - open StreamClipper to record it. 🎯 Viewer clips refreshes every 10 minutes while the window is open, and right when you open it.

## 🎯 Viewer clips
**🎯 Viewer clips** (under Streamers) shows the moments viewers clipped the most in the last day on Twitch and Kick - for your streamers and the biggest live ones for this loadout. Clips of the same moment are grouped: "🔥 3 people clipped it" means a banger. The list is ranked by how fast the views are coming in (views per hour, so fresh clips that are blowing up come first), weak moments are left out, and "🚀 going viral" marks the hottest ones. **✂️ Clip it** downloads it and makes your own version (your captions, TikTok layout, watermark, title). YouTube has no viewer clips, so for YouTube it uses the **"Most replayed"** graph instead (the bump above the video's timeline): it finds the parts of a streamer's newest past lives and videos that people rewatch the most, and ✂️ downloads only that part (about 2 minutes), not the whole stream. TikTok isn't included - it doesn't share this.

## 🚨 "Something big is happening" alarm (PC app)
Every 5 minutes StreamClipper looks at the popular live streamers for the loadout's game. If one suddenly gets many more viewers (+25% and +1,500 - a raid, drama…) or lots of viewer clips in 10 minutes, a red alert shows at the top of the page and it records that streamer for 20 minutes (then stops and makes the clips). Only 1 alarm recording at a time. Turn it off or change the minutes in Settings → 🚨.

## Trending now
Every few hours StreamClipper looks at this week's most-watched YouTube videos for each loadout's topic (Roblox, GTA 6, IRL) and finds the names everyone is using (e.g. a new Roblox game). When a clip is really about one (it's in the stream title or what was said), the title gets "| Grow a Garden" and the tags get #growagarden. The 📤 Post window shows them as **🔥 Trending now** chips - ✓ green = this clip is about it; tap one to add it.

## Team folder (optional): sync ALL clips with your partner
Both PCs use one folder that OneDrive / Google Drive / Dropbox keeps in sync. In **Settings → 👥 Team** type **Your name** and paste the **Team folder** path (the same shared folder on both PCs), then Save. Every ~45 seconds:
- clips made on one PC show up on the other (marked **👤 from …**); recent clips (last 3 days) are shared when you first turn it on
- 👍/👎, **posted where & by whom** ("✓ YouTube · Bully") and deletes sync both ways; trimmed clips are re-shared
- the same live moment clipped on both PCs gets **⚠ also clipped on the other PC** - post only one

## Best streamers scoreboard
**🏆 Best streamers** (under Streamers) ranks the streamers you clip by how good their clips turned out for you: 📤 posted and 👍 count most, 👎 and deleted clips count against. It shows "% good", and tips like "🔥 great clips - keep them", "mostly 👎 / deleted - think about removing" or "no new clips in 2+ weeks". All time, last 30 or last 7 days.

## Find popular streamers
**🔥 Find popular streamers** (under Streamers) shows who's live right now with the most viewers for the current loadout's kind of channel (IRL, Roblox, GTA 6…), on **Kick, Twitch and YouTube**, plus a few hand-picked well-known names. Tap **➕ Add**. Switch loadout to see that channel's list. TikTok doesn't share its live lists, so add TikTok names by hand.

## Live chat, follow the person, bleeping
- **Live chat:** while recording a live, Twitch, **Kick** and TikTok chat is read too - floods of KEKW / LMAO / 💀 / "CLIP IT" help pick moments.
- **Follow the person (TikTok layout):** for IRL, the 9:16 clip follows the streamer's face so they stay in frame. If there's no steady face (camera pointing away), it uses Zoom instead.
- **Bleep:** slurs (or slurs + strong swears) get a beep and show masked in the captions (n****). Needs Auto captions.

## Skipping boring moments
Every moment is checked before it becomes a clip. With **Auto captions** on, it listens to what's said: reactions (laughing, screaming, "no way", "let's go", swearing, "they're shooting") count for it, and streamer chores count against it (thanking subs/donations, "follow", ads, explaining settings, long calm talking). Fights and chases count for it too. Boring moments are skipped and shown in Activity ("⏭ skipped a boring moment…"). A dull video now gives *fewer* clips instead of weak ones.
- **Settings → How picky:** Relaxed (more clips), Normal, or Picky (only the best).
- Your 👍/👎 teach it: once you've rated a few of each, it gets pickier if the 👎 clips were the dull ones.
- It also learns **words**: what keeps getting said in your 👍 clips (and not your 👎 ones) counts extra on new
  clips, and the other way round. Learned separately for Roblox, GTA and IRL, from at least 3 clips each.
- **Tuned per game:** Roblox listens for jumpscares, rage, scams, glitches, "stole my brainrot"…; GTA for wanted
  stars, cops, chases, heists, crashes; IRL for security, confrontations, crowds, laughing. Lobby / queue / "my ping"
  talk counts against a game clip.
- **Cut for Shorts:** game clips start at a pause in the talking and skip dead air at the start (Roblox starts
  fastest, GTA keeps a bit of build-up, IRL keeps the whole setup). Every clip's sound is evened out to the loudness
  YouTube and TikTok use, so quiet streamers are clear and screams don't blast ears.

## Editing: trim & combine
- **✂️ Edit** on a clip: play it, tap **Start here** / **End here** (or nudge ±1s), **▶ Play the part I keep**, then **Save**. The TikTok (vertical) version is trimmed the same way. Tick *Keep the original too* to save it as a new clip instead.
- **🔗 Combine:** tick 2 or more clips, tap **Combine**, order them with ↑ ↓, and they're joined into one new clip (normal + vertical). The originals stay.

## Loadouts: settings for each channel
Running more than one channel (say **Blox Highlights** and **LS Highlights**)? Save your settings as a **loadout** for each one.
- **Make one:** in ⚙️ Settings set the watermark, channel name, hashtags and clip settings, type a name in **Save as loadout** and click **Save settings**.
- **Switch:** pick a loadout at the top of Settings and click **Switch to this loadout**. New clips use its watermark and hashtags.
- **Change one:** switch to it, edit, and click **Save settings** (keep the same name).
- **Game:** titles, descriptions and tags are written for the loadout's game (Roblox, GTA 6…). Leave it empty and it's guessed from the hashtags (`#gta` → GTA 6).
- **Only gameplay** (on by default): Twitch and Kick tell StreamClipper what's being streamed, so Just Chatting or other games are skipped and only your loadout's game gets clipped. For Twitch VODs it uses the game sections of the stream. Where the stream doesn't say (YouTube, TikTok), moments that are clearly just someone talking to the camera are skipped.
- "Start with Windows", the live check interval and what it learned from your 👍/👎 stay the same for every loadout.

## Watermark & skipping intros

- **Watermark** (Settings): your @handle is put on every new clip (top-right on normal clips, above the
  video on Shorts). Leave it empty for no watermark.
- **Skip intros, outros & credits** (Settings, on by default): the first and last bit of every video
  is never clipped, so you don't get "starting soon" screens, goodbyes or end credits.

## Post a clip in one tap

Every clip has a **📤 Post** button. It writes a catchy title (it spots scary / rage / clutch / fail / funny
moments from what was said, and the Roblox game from the stream title - tap **🎲 New title** for another),
a full YouTube description (with credit to the
streamer) and a TikTok caption for you, using your channel name and hashtags from Settings.

- **iPhone (the website):** tap 📤 Post → **Share video to YouTube / TikTok…** → pick the YouTube or
  TikTok app. The caption is already copied, so just paste it in. The vertical version is used if
  you made one.
- **PC:** tap 📤 Post → **Download video** → copy the title/description → **Open YouTube upload** or
  **Open TikTok upload** and drop the file in.
- Tap **✓ Posted on YouTube / TikTok** afterwards so you can see which clips you've posted already.

(YouTube and TikTok only let unreviewed apps upload *private* videos through their API, so StreamClipper
hands the clip to the real apps instead - that way your posts are public right away.)

## Short clips and long videos

- **Clip length** (Settings): *Short (~30s)* for Shorts/TikTok, *Medium (~1 min)* or *Long (~2-3 min)*.
  Clips still grow a bit longer when the moment keeps going, and always cut on a pause.
- **🎬 Make a long video**: pick how many clips (5-30), best or newest, all streamers or one, and it
  joins them into one YouTube video. Tap **📤 Post** on it for a title, a description with
  **chapters** (timestamps for every clip) and credit to every streamer, plus tags.
  Clips used in a long video get a "🎬 used" mark so the next one has fresh clips.

## Or use the command line
```
python -m clipper add xqc -p twitch
python -m clipper add https://kick.com/somestreamer
python -m clipper add @someone -p tiktok
python -m clipper add https://www.youtube.com/@somecreator   # uses past livestreams, else latest uploads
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

## YouTube says "confirm you're not a bot"
YouTube does this to servers (like Render) and sometimes to busy home connections. Fix it with cookies:
1. Use a **spare Google account** (YouTube can flag accounts used this way), sign into youtube.com in Chrome or Edge.
2. Install the browser extension **"Get cookies.txt LOCALLY"**, open youtube.com, click the extension, then **Export**.
3. In StreamClipper, under **YouTube cookies**, choose that file and click **Upload**.

On Render the upload is wiped when the server restarts. To keep it, add it in Render instead:
your service, then **Environment**, then **Secret Files**, then **Add**. Set the filename to `youtube_cookies.txt`, paste the file's contents,
and click **Save**. StreamClipper picks it up automatically.

YouTube also needs a small JavaScript engine called **deno**. It's in `requirements.txt`, so `pip install -r requirements.txt`
(or the Windows installer) sets it up for you.

## Clip live streams hands-free (PC)

1. Press **🔴 Watch & clip LIVE streams** once. StreamClipper remembers it: next time it opens, it
   carries on watching by itself until you press **⏹ Stop**.
2. Tick **Start with Windows** in Settings (and Save). StreamClipper then starts quietly in the
   background whenever you turn on the PC - no window - and clips your streamers whenever they go live.
3. Set Windows to not sleep while plugged in (Settings → System → Power → Sleep: Never), or it
   stops when the PC sleeps.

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
