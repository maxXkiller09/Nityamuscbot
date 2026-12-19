Isha Tunes Mini App - full rebuild
Extract this zip over your bot folder (it replaces only these 2 files):
  ShizuMusic/miniapp/__init__.py
  ShizuMusic/miniapp/static/index.html
Then redeploy. Nothing else changes (same WEBAPP_URL, same /app link).
Health check: open <your-url>/api/diag
