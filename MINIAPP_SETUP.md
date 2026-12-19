# ShizuMusic Mini App – setup

1. Extract this zip **over your bot folder** (it only contains new/changed files: config.py, Procfile, app.json,
   ShizuMusic/__main__.py, utils/ui.py, modules/__init__.py, modules/app.py, miniapp/).
2. Heroku config vars:
   - `WEBAPP_URL` = `https://YOUR-APP.herokuapp.com`   (no trailing slash)
   - `APP_URL`    = same URL (self-ping so the dyno stays awake)
3. Procfile now says `web:`. After deploying run:  `heroku ps:scale worker=0 web=1`
4. BotFather -> /mybots -> your bot -> Bot Settings -> Menu Button -> set URL to `https://YOUR-APP.herokuapp.com/app`
   (optional: also /newapp for a t.me/yourbot/app direct link)
5. Open the bot: /start now shows an **Open Music App** button, and `/app` works too.

Needs: MongoDB (already required by the bot), ffmpeg buildpack + yt-dlp (already used). Pillow is used for square covers if installed.


## v2 – Apple Music style rebuild (what changed)

* **New dependency:** `ytmusicapi` (already added to `requirements.txt`). Heroku installs it on the next deploy.
* **Optional config vars:** `MUSIC_REGION` (default `IN`, used for charts), `MUSIC_LANG` (default `en`).
* Home / Search / category / album / artist pages now come from real YouTube Music data (charts, new releases,
  editorial playlists, albums, artists) – nothing is ranked by the bot's own play counts.
* Autoplay uses YouTube Music "radio" of the song you chose, filtered (no ads/clips/remix spam/repeats).
* Live updates: the server refreshes shelves in the background, the app polls `/api/pulse` every 60 s,
  refreshes on resume, and supports pull-to-refresh.
* Static files are now `miniapp/static/{index.html,app.css,app.js}`; `/app` adds a version so every deploy is picked up.
* If `ytmusicapi` is missing the app still works (basic search only) and logs a warning.
