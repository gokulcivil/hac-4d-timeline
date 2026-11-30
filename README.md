# Django 4D Structural Timeline & Element Progress Tracker

Self-contained Django project in `django_4d_tracker/` ready for both **local execution** and **Vercel Serverless Deployment**.

---

## 1. Local Execution
Double-click `run_django_tracker.bat` or run:
```powershell
..\.venv\Scripts\python.exe scripts\seed_db.py
..\.venv\Scripts\python.exe scripts\build_4d_data.py
..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```
Open `http://127.0.0.1:8000/`.

---

## 2. Deploying to Vercel

### Option A — Deploy via Vercel CLI
From inside the `django_4d_tracker` folder:
```powershell
cd d:\HAC\Programmes\34.timeline\django_4d_tracker
npx vercel
```
*(Or `npx vercel --prod` for production deployment).*

### Option B — Deploy via GitHub / Vercel Dashboard
1. Push this repository (or the `django_4d_tracker` directory) to GitHub.
2. In the Vercel Dashboard, click **Add New Project** and import the repository.
3. Set **Root Directory** to `django_4d_tracker` (if pushing the whole monorepo) or `./` (if pushing `django_4d_tracker` as its own repo).
4. Click **Deploy** — Vercel will automatically read `vercel.json` and `requirements.txt`.

### Database Persistence on Vercel
- **Zero-Config Default**: On Vercel, `timeline_project/settings.py` automatically copies the bundled `db/tracker.sqlite3` to `/tmp/tracker.sqlite3` (writable in serverless runtime) and also syncs actual progress edits to browser `localStorage`.
- **Cloud PostgreSQL (Optional)**: Attach **Vercel Postgres / Neon / Supabase** in the Vercel dashboard (which sets `POSTGRES_URL` or `DATABASE_URL`), and `settings.py` will automatically switch to PostgreSQL.
