# v14 — mini app: songs no longer get stuck on "Preparing…" (and stop burning your credits)

Symptom: only a few songs played, the rest stayed on "Preparing song…".
Cause found in the code: when a song could not be resolved, the player retries up to 10 times (every ~2.5 s) and the server treated
EVERY retry as a brand-new job — a new search + match = 1-3 paid API calls. One unplayable song cost 10-30 credits, so a handful of
them used up a whole day's credits; after that EVERY song failed (`quota_exceeded`) and the player kept retrying.

* **Failures are remembered per song**: "not in the music API" for 6 h, credits/key problems for 2 min, network/upstream for 20 s.
  The 10 retries now cost nothing (answered instantly from memory). Status codes: 404 = not in the API, 503 = temporary problem.
* **The player skips at once**: after the first error it asks `/api/status/<id>`; if the song definitively failed it shows the reason
  ("not available in the music API", "credits are used up"…) and skips to the next song instead of looping 25 s.
* **Matches are saved** (YouTube id -> music-API id, MongoDB collection `miniapp_map`): a song is matched ONCE, ever. Later plays are a
  single `/song?id=` call — no search, no matching, no title needed. A stale saved match is dropped and matched again.
* **More songs match**: if "title artist" finds nothing, a title-only search is tried (artist spellings often differ).
* **API paused / out of credits in API-only mode** (`MELODY_MODE=only`): answered immediately with the reason; the old yt-dlp downloader is
  never started (it only hung for 12 s per song and then failed).
* `prep` (pre-loading the next song) no longer starts work for a song that just failed.
* Not every song exists on JioSaavn: songs that are genuinely missing now fail fast with a clear message instead of hanging.

---

# v13 — ffmpeg repairs itself at play time; API-only by default (no Shruti / yt-dlp)

Log (29 Nov): `[PLAY] unreadable media https://…/s/…: /app/.apt/usr/bin/ffprobe: error while loading shared libraries: libblas.so.3`
— the apt ffprobe is still the one in use (no static build active), and my recovery code then did the wrong thing.

* **Play-time ffmpeg repair.** When ffprobe fails, the bot now tells a broken TOOL from a broken FILE
  (`mediacheck.is_tool_failure`: missing library, exec format error, permission…). For a broken tool it does NOT delete and
  re-download the song (that cannot help, and in auto mode it sent the bot to Shruti / yt-dlp): it runs the repair
  (library path -> static ffmpeg download, ~20 s the first time, shared by concurrent plays, not repeated within 2 min) and
  retries the SAME media. If it still fails the chat is told "audio engine (ffmpeg) is not working" and the owner gets ONE Telegram
  message (every 6 h at most) with the fix (`/ffmpeg fix`).
  Log lines: `[PLAY] ffprobe cannot run — repairing ffmpeg now`, `[ffmpeg] downloading a static ffmpeg build…`, `[PLAY] ffmpeg repair succeeded`.
* **API-only by default.** `MELODY_MODE` now defaults to `only` (was `auto`), so a failure is reported instead of falling back to
  Shruti / yt-dlp. The hard-coded default Shruti key was removed from `config.py` (`SHRUTI_API_KEY` is empty unless you set it).
  Use `MELODY_MODE=auto` to get the old fallbacks back. If you set `SHRUTI_API_KEY` in Heroku, delete it.
  (If `MELODY_API_URL` / `MELODY_API_KEY` are not set the bot still works the old way.)

---

# v12 — ffmpeg can no longer be broken by missing libraries (libblas.so.3 again)

Log (28 Nov): `ffprobe: error while loading shared libraries: libblas.so.3` — the same family of errors as before. On 15 Nov the
library fixer repaired this automatically, so the startup `[ffmpeg]` lines are needed to know what differs now; instead of
chasing one library at a time, the bot now has a fallback that cannot hit this class of problem:

* **Static ffmpeg, downloaded automatically.** If the apt ffmpeg still cannot start after the library fixes, the bot downloads a
  self-contained static ffmpeg + ffprobe (johnvansickle.com release, ~30 MB, once per dyno start, into /tmp/shizu-ffmpeg),
  puts it first on PATH and uses it. It needs NO system libraries. Disable with `FFMPEG_AUTO_DOWNLOAD=0`.
  Only `ffmpeg` and `ffprobe` are extracted (fixed names, never paths from the archive).
* Library search now also covers the system folders, not just `.apt`.
* **`/ffmpeg fix`** (owner): downloads the static build right now and switches to it — no redeploy needed once this version runs.
* `/ffmpeg` shows which ffprobe is in use. Startup log: `[ffmpeg] … using the static build /tmp/shizu-ffmpeg/ffprobe`.
* The static-ffmpeg buildpack (see earlier entry) is still the most permanent option, but is no longer required.

---

# v11 — much faster start, instant player post, mini app plays from your API, bot survives a revoked assistant

## Why songs took so long (found by tracing /play end to end)
1. `ensure_assistant` asked Telegram twice (get_me + get_chat_member) on EVERY /play, before searching.
2. The whole file (≈7 MB) was downloaded through your API BEFORE playback could start.
3. The player post was created only AFTER the stream had started, and after each Heroku restart it re-uploaded your
   videos (the file-id cache was a local file Heroku wipes) — twice when an emoji was rejected.
4. Blocking MongoDB writes (`add_served_chat`, `increment_play_count`) ran on the event loop.
5. YouTube-id songs spent ~8 s on an API call that always fails (`upstream_blocked`).

## Fixes
* **Fast start** (`FAST_START=1`, default): ffmpeg plays the API's signed stream URL immediately while a background task saves
  the file (seek / effects / replay / next-song preload use it). Effects and video still use the full download. `FAST_START=0` = old way.
* **Player post in parallel** with joining the voice chat / starting the stream; removed again if the stream fails.
* **No uploads on the hot path:** videos are uploaded once in the BACKGROUND (`media.warm_all` at start-up), the file_ids are kept
  in MongoDB (`media_cache`) and survive restarts/deploys (cache key is now file name + size, not path/mtime). Until a video is
  warmed the post uses the banner.
* **Assistant check** cached for 15 min and run WHILE the search runs; the assistant's id is fetched once.
* DB stats run in a thread; banner image candidates are fetched concurrently (7 s timeout).
* After `upstream_blocked` for a YouTube id, YouTube ids skip the API for 3 min (saavn ids unaffected).

## Mini app
* Search uses your API first (JioSaavn ids `sv_…`, covers from saavncdn, correct title/artist); YouTube Music lists still work.
* Playing: `/api/audio` now REDIRECTS the player to the API's stream URL (instant start, seekable, nothing downloaded on Heroku).
  YouTube-id songs are matched to the same song in the API by title / artist / duration first.

## Assistant account logged out (`SESSION_REVOKED`)
Your last log: the bot exited, Heroku restarted it forever (H10 crash loop). Now the bot, mini app and commands stay ONLINE;
the owner gets a Telegram message with the fix and `/play` explains that playback is unavailable. Create a new session with
`python tools/gen_session.py` (run on your computer) and put it in `STRING_SESSION`. Do not use "Terminate all other sessions"
on that account again.

## Housekeeping
Delete `ShizuMusic/utils/rich_ui.py` and `ShizuMusic/utils/normal_ui.py` from your repo (old files, not used).
Tests: `python tests/run_all.py` (316 tests).

---

# Mini app plays songs through your music API

Log: the mini app asked for YouTube ids (`/api/audio/uzaEsJPWr7I` -> 502). Every YouTube route is blocked from Heroku:
your API says `upstream_blocked`, yt-dlp says "Sign in to confirm you're not a bot", and Shruti's certificate is invalid
(`api.shrutibots.site`, hostname mismatch — a problem on their side, not yours). The group bot worked because `/play` now gets
JioSaavn tracks from your API; the mini app's Home/charts/mixes/search are YouTube Music lists, so they could not.

Change (mini app ids, lists, favourites and playlists are untouched): at PLAY time each YouTube song is matched to the same song
in your API by title + artist + duration (`miniapp/resolver.py`), downloaded, and saved as `downloads/<youtube id>.m4a`.
* `/api/audio` and `/api/prep` use your API first; replays, seeking and next-song preload then hit the file cache (no credits).
* Cost: 1 credit per NEW song (`/song?q=`, +1 if its top hit is a different song). Replays are free while the file is on disk.
* Title/artist/duration of every song the server has shown are remembered (memory + MongoDB collection `miniapp_meta`, written in
  batches) so playback still works after a Heroku restart. Unknown songs fall back to YouTube's public oEmbed for the title.
* Matching handles Hindi titles in Devanagari (cross-script match needs the same artist and a duration within 3 s). A wrong
  version (e.g. a 10-minute loop) is rejected rather than played.
* `MELODY_MODE=only`: no fallback, the app shows "this song is not available in the music API" / "credits are used up".
* `/api/diag` now shows the music API state.

---

# Next missing library: libblas.so.3

Log: `ffprobe: error while loading shared libraries: libblas.so.3` (the pulse error was already gone; the music API download worked:
`[melody] audio ready: sv_....m4a`).

Why the old fixer could not help: on Debian/Ubuntu `libblas.so.3` is created by `update-alternatives` in the package's install
script. Heroku's apt buildpack only unpacks files, so only `blas/libblas.so.3.12.0` exists and the name ffprobe asks for is
missing (or a dangling link to /etc/alternatives).

* `envfix.heal()` now finds the versioned file and creates the expected name as a symlink in `/tmp/shizu-libs`, adds that folder to
  `LD_LIBRARY_PATH`, and repeats for the next missing library (up to 8 per tool: blas, lapack, ...). Dangling symlinks no longer
  count as "found".
* If a library is truly absent, it still falls back to the static ffmpeg in `/app/vendor/ffmpeg` (buildpack
  heroku-buildpack-ffmpeg-latest). With the apt ffmpeg this can keep happening (it has ~100 dependencies) — the static buildpack
  is the permanent fix; see the previous entry.

---

# ffprobe "libpulsecommon-16.1.so: cannot open shared object file" — Heroku setup

Why: the apt `ffmpeg` loads `libpulse.so.0`, whose built-in search path is the absolute `/usr/lib/.../pulseaudio` (does not
exist on Heroku, the files live under `/app/.apt`). Result: ffprobe AND ffmpeg cannot start -> every song fails.

Fixes, in order of effort (any ONE is enough):
1. **Config var, no deploy:** Heroku -> Settings -> Config Vars -> `LD_LIBRARY_PATH` = `/app/.apt/usr/lib/x86_64-linux-gnu/pulseaudio`, restart.
   (the apt buildpack PREPENDS its own paths, your value is kept)
2. **This version, automatic:** at start-up the bot fixes the path itself and, if the apt ffmpeg still cannot run, switches to a
   static ffmpeg in `/app/vendor/ffmpeg` when present.
3. **Static ffmpeg buildpack (what `app.json` already lists, but your live app does not have):** Settings -> Buildpacks -> add
   `https://github.com/jonathanong/heroku-buildpack-ffmpeg-latest.git` (after `heroku/python`), then redeploy. No pulse dependency at all.
* `Aptfile` had no trailing newline (last line `libpulse0` can be skipped by the buildpack) — fixed.
* Owner `/ffmpeg` now also shows where libpulse was found and which ffprobe is used. Startup log: `[ffmpeg] ...`.

---

# Premium emoji disappearing (and how to find the bad ids)

Cause: one rejected message used to switch custom emoji OFF for the whole bot (for a while), so the home screen lost its
premium emoji whenever any other message happened to contain an emoji id Telegram refuses.

* A rejection now only affects that message. If it contained a single custom emoji, that id is learned as bad and excluded
  from rich messages — all other ids keep working. Custom emoji are switched off globally only after 3 rejections IN A ROW
  with no success in between, and are re-tried after 10 minutes.
* **`/rich emoji`** (owner) tests ALL your emoji ids with Telegram (one test message, split in halves only if refused; test
  messages are deleted at once) and lists exactly which ids are refused. Replace those ids in `utils/emoji.py`.
* If Telegram refuses custom emoji in rich messages and `RICH_PREFER_PREMIUM=1`, the start page / player / queue posts now
  use the classic post (premium emoji + coloured buttons) instead of a rich post with normal emoji.
* **`/ffmpeg`** (owner) checks on the live server: can ffprobe/ffmpeg start, and can ffprobe read a test audio file?
  (also re-applies the library-path fix). Use it first if songs fail.

---

# Root cause of "file could not be read": ffprobe/ffmpeg could not START on Heroku

    /app/.apt/usr/bin/ffprobe: error while loading shared libraries: libpulsecommon-16.1.so: cannot open shared object file

The apt buildpack puts `libpulsecommon` in `/app/.apt/usr/lib/x86_64-linux-gnu/pulseaudio`, which is not on `LD_LIBRARY_PATH`,
so BOTH ffprobe and ffmpeg fail for EVERY file (that is why all songs failed, regardless of source).

* `utils/envfix.py` runs at start-up: adds the pulseaudio folder(s) found under `.apt` to `LD_LIBRARY_PATH` (appended, never
  shadowing), then runs `ffprobe -version` / `ffmpeg -version`; if the loader still names a missing library it searches `.apt`
  for that exact file, adds its folder and retries (up to 8 libraries). Child processes (pytgcalls' ffprobe/ffmpeg) inherit it.
* The log shows the result: `[ffmpeg] ffmpeg + ffprobe start correctly` or `[ffmpeg] NOT working — <exact reason>`.
* Manual fallback if you ever need it: Heroku config var `LD_LIBRARY_PATH=/app/.apt/usr/lib/x86_64-linux-gnu/pulseaudio`.

---

# "Playback failed: Expecting value: line 1 column 1 (char 0)"

That is `json.loads('')` inside pytgcalls: it runs `ffprobe` on the file, ffprobe printed NOTHING (it could not read the
file) and pytgcalls tries to parse the empty output. (The earlier `ProcessLookupError` hid this; fixed in v4.)
Because finished files are reused from disk, one bad file made EVERY replay of that song fail the same way.

* `utils/mediacheck.py` — checks the file's real signature (mp4/mp3/ogg/flac/wav/webm…) and can run ffprobe to get its
  real error text.
* The music API downloader refuses anything that is not media (e.g. an HTML/JSON error page served with HTTP 200) and
  never gives it the final filename.
* `resolve_stream` validates memory-cache hits, disk-cache hits and fresh downloads; invalid files are DELETED. A
  download that is not media is retried once WITHOUT the music API (Shruti / yt-dlp).
* If `play()` still reports an unreadable file, the player logs ffprobe's real message (`[PLAY] unreadable media …: <why>`),
  deletes the file, fetches it again from another source and retries; if that fails the song is skipped with the reason.

---

# Heroku run: ffprobe crash, premium emoji, button colours

* **`ProcessLookupError` in `pytgcalls/ffmpeg.py check_stream`** — pytgcalls kills its `ffprobe` helper after
  it already exited; Python 3.11 raises, and that error replaced the real result so `play()` failed.
  `utils/compat.py` now makes `Process.kill/terminate/send_signal` ignore that one error (killing a dead
  process is a no-op), and `_start_stream` retries once if it still happens.
* **Premium emoji missing** — root cause found in my code: button icons were sent with the alternative text
  `"•"` (not an emoji) which Telegram can reject with `RICH_MESSAGE_EMOJI_INVALID`. Alt text is now the real emoji
  (reverse lookup of your emoji table, validated). After a rejection custom emoji are re-tried every 30 min.
  If Telegram STILL refuses them in rich messages, `RICH_PREFER_PREMIUM=1` (default) keeps messages that contain
  premium emoji as classic messages (premium emoji + coloured buttons). `RICH_PREFER_PREMIUM=0` = rich + normal emoji.
* **Buttons not coloured** — my env switch defaulted to plain grey. Default is now coloured; `BUTTON_STYLES=0` = grey.
* **`/rich emoji`** (owner) asks Telegram directly whether custom emoji work in rich messages and shows the raw answer.

---

# Fixes after your first run (log of 14-Nov)

Your log showed rich messages partly working (`sendRichMessage` 200, live progress edits every ~11 s) and four real problems, all fixed:

* **`RICH_MESSAGE_EMOJI_INVALID`** — Telegram rejects custom (premium) emoji in rich messages for your bot.
  Now: a rejected send is retried ONCE with normal emoji (button icons dropped), the bot remembers it, and
  emoji errors no longer count towards the circuit breaker (that is what paused rich mode after 5 failures).
  `RICH_CUSTOM_EMOJI=0` skips the first try completely.
* **`RICH_MESSAGE_DOCUMENT_INVALID`** — rich posts reused video `file_id`s cached by the OLD classic sends (wrong media
  type). Rich now has its own cache (`rich:<kind>:<source>`), drops a stale id and re-uploads. Media errors don't trip the breaker.
* **No banner-less posts** — if the video AND banner cannot be sent as rich, the classic post (with banner) is used
  instead of a text-only rich card.
* **`[melody] http_405`** — `MELODY_API_URL` ended in `/api/v1` (requests became `/api/v1/api/v1/song`). The URL is now
  normalised; a 404/405 pauses the API and logs exactly what to fix.
* **Security: your bot token was printed in the log** (httpx logs full URLs). httpx/httpcore logging is now silenced.
  **Rotate the token in @BotFather (/revoke)** because it was in the log you shared.

---

# Melody API integration (your own music API)

The bot now uses your **melody-api** app as its primary music source.

## Setup (2 minutes)
1. In your API bot press **🔑 My API Key → Create** (or copy your key).
2. Add to the music bot's environment (Heroku config vars / `.env`):
   `MELODY_API_URL=https://YOUR-API-APP.herokuapp.com`  and  `MELODY_API_KEY=your_key`
3. Restart, then send `/api test` as owner. It checks ping -> key -> search -> song -> stream and
   marks each step ✅/❌.

## How it works
* `/play <text>` -> ONE `/api/v1/song?q=` call (metadata + signed stream link, 1 credit). The link is
  cached (~5 h), so the download costs nothing extra. File lands in `downloads/<id>.m4a` (atomic
  `.part` rename) so seek, effects, preload and the disk cache keep working unchanged.
* `/search` -> `/api/v1/search`; picking a result -> `/song?id=`.
* `/vplay`, YouTube links and playlists keep using YouTube search; the download tries
  `/api/v1/video` first (needs a video plan), then Shruti, then yt-dlp.
* `MELODY_MODE`: `auto` (default; API first, old sources as fallback) | `only` | `off`.
  Owner: `/api auto|only|off`, `/api` (status + credits), `/api test`.
* Quota / key / maintenance problems pause the API for a while and the bot falls back silently;
  the owner gets ONE Telegram alert (credits < 10 %, credits exhausted, key rejected).
* JioSaavn tracks (`sv_...`) are supported everywhere: queue, favourites, history, yt-dlp fallback.
* The Telegram mini app is unchanged (it works with YouTube ids); its downloads also go through the API now.

## Tests
`python tests/run_all.py` (208 tests, no Telegram / network needed).

---

# Rich Messages upgrade (Bot API 10.1 – 10.4)

## What changed
* **Every text message is now a Rich Message** (start/help/search/settings/stats/errors…).
  `utils/rich.py` wraps `send_message` / `edit_message_text` once; the old HTML strings are
  converted to rich blocks and every inline keyboard becomes **rich-text button rows**.
  No call site had to change. Any failure falls back to the classic message.
* **Player post** = one rich message: video/banner + heading + title link + info table +
  live progress bar + coloured button rows (loop button shows its state). Edited in place.
* **Queue post** and **/start page** are rich too (start page gets the 🎉 message effect in private chats).
* **Queue button**: with `EPHEMERAL_REPLIES=1` shows a rich queue card only the tapper sees.
* **Literal text blocks**: titles like `AC<3DC & "Live"` can no longer break a message.
* Premium emoji work inside rich text/buttons; auto-retry without them if Telegram rejects.
* `/rich on|off|status` (owner) switches it live. Env: `RICH_MODE`, `RICH_BUTTON_STYLES`,
  `RICH_PLAYER`, `EPHEMERAL_REPLIES`, `START_EFFECT_ID`, `BUTTON_STYLES`.

## Bugs fixed
* `Message.edit_text() got an unexpected keyword argument 'disable_web_page_preview'`
  (search results never showed, status messages never updated) -> `utils/compat.py` adapts
  legacy kwargs to the installed Kurigram signature.
* Edit failures were hidden at DEBUG / swallowed; now logged.
* `utils/rich_ui.py` (opaque compressed blob, `exec`'d at import) and unused `normal_ui.py` removed.
* Colourless buttons are now an env switch (`BUTTON_STYLES`) instead of a code edit.

## Safety
Timeouts never trigger a classic re-send (no duplicate player cards). A circuit breaker pauses
rich messages after 5 straight failures and retries after 5 min.

## Tests
`python tests/run_all.py`.

---

# What changed

## Bugs fixed
1. **Assistant leaves the VC but the bot still shows "playing"**
   Nothing listened for voice-chat loss events. Now `core/call.py` handles kicked / left /
   VC closed / call discarded, clears the queue + player post and tells the chat.
   `core/watcher.py` also runs a health check every 25 s (2 strikes) as a safety net, and
   stream-end errors can no longer leave a ghost session behind.
2. **/start "goes back and clears the chat" for new users**
   The user's `/start` was deleted *before* the reply, and a failing start photo (or the
   string `style`) crashed the handler, leaving an empty chat. Now: `/start` is never
   deleted in private chats, and the start page falls back video → photo → text, each
   step guarded. Help / Home buttons send the new page *before* deleting the old one.
3. Autoplay songs had no id (queue buttons could not find them) — fixed.

## Custom (premium) emoji — `ShizuMusic/utils/emoji.py`
Fill the IDs in the `EMOJI_IDS` table (`"🎵": "5368..."`). Every message, caption and edit is
upgraded automatically; a leading emoji on a button becomes its icon. Empty = unchanged.
If Telegram rejects an ID the message is re-sent with the normal emoji.
(Custom emoji need the bot owner to have Telegram Premium.)

## Buttons
All 45 buttons use `btn("Text", ..., style="primary")` (`utils/buttons.py`).
To recolour one: change that word to `"success"` (green) or `"danger"` (red).

## Videos
- Player post: drop your 8 videos in `ShizuMusic/assets/videos/player/`
  (or list paths / links / file_ids in `config.PLAYER_VIDEOS` or `.env`).
  Every new song picks one at random; all 8 are used before any repeat.
- Start page: put one video in `ShizuMusic/assets/videos/start/` (or `START_VIDEO`).
- Uploaded once, then reused by file_id (`video_cache.json`).
- No videos configured = the old banner is used, so nothing breaks.
- Optional flags: `VIDEO_AS_ANIMATION`, `QUEUE_POST_USES_VIDEO`, `PLAYER_MEDIA_SPOILER`.

## Rich message style removed
`utils/rich_ui.py` is deleted. All messages are normal HTML (`utils/msg.py`).


---

# Upgrade: advanced features + hardening

## New commands
| Command | What it does |
|---|---|
| `/search <song>` | Top 5 YouTube results as buttons — pick the right one (requester or admin) |
| `/fav`, ❤ player button | Save the playing song to **your** favorites (50 max, works in every chat) |
| `/favs` · `/playfav [n\|all]` · `/unfav <n>` | List, queue and remove favorites |
| `/radio` | Endless similar songs seeded from the playing song (uses the autoplay engine) |
| `/voteskip`, `/skip` by non-admins | Vote skip; admins skip instantly. Threshold per chat |
| `/volume [1-200]` | Admins: playback volume (re-applied on every new song) |
| `/settings` | Admins: who can add songs, auto-leave, vote threshold, queue limit — saved per chat |
| `/history`, `/top` | Recently played / most played in the chat |
| `/ytupdate`, `/restart`, `/logs` | Owner: upgrade yt-dlp, restart, get the log tail |

## Fixes
- **Two chats downloading the same song** (or the "preload next" task racing a play) wrote the same file,
  and a half-written file could be played as a cache hit. Downloads are now one-at-a-time per file and
  written to `.part`, then renamed.
- **yt-dlp could hang a song forever** — now a timeout plus fallback player clients (`YT_PLAYER_CLIENTS`).
- **`log.txt` grew to 277 MB** (an old watchdog bug looped without sleeping). Logs now rotate (5 MB × 3).
- **Disk could fill up** between cleanups — `DOWNLOAD_CACHE_MB` caps the cache (queued songs are protected).
- **Docker image contained `.env`, the 277 MB log and `downloads/`** — added `.dockerignore`, healthcheck, Python 3.11.
- Playlist limit now counts only songs that pass the duration filter.
- Non-admin `/skip` was silently ignored — it now counts as a vote.
- The bot leaves an empty voice chat after `AUTO_LEAVE_SECONDS` (needs `get_participants` in your py-tgcalls build).
- `/status` JSON endpoint next to `/health`.

## Tests
`python -m unittest discover -s tests -v` — 20 tests (pure logic + import smoke test with Telegram mocked).
Not covered: real Telegram / voice-chat behaviour — test the new commands in a private group first.
