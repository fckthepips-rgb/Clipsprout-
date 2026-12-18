# ClipSprout

A mobile-friendly website that helps TikTok creators improve a video's caption,
hashtags and opening. Flask backend, SQLite database, plain HTML, CSS and
JavaScript. No build step and no API keys.

## What it does, and what it does not

| It does | It does not |
|---|---|
| Check that a link is a supported TikTok video link | Add, sell or send views, likes or followers |
| Ask TikTok's public oEmbed service for the caption, creator and thumbnail | Watch the video or read its views or watch time |
| Run 8 fixed writing checks on the caption | Predict how a video will perform |
| Build captions, descriptions, hooks and up to 5 hashtags from templates | Use AI or live trend data |
| Save requests and contact messages in SQLite | Email you the contact messages |

If TikTok cannot be reached, the result says so and uses only what was typed.

## Project layout

```
clipsprout/
├── app.py               Routes, input validation, rate limit, security headers
├── tiktok.py            Link validation, short links, oEmbed lookup
├── optimizer.py         Caption checks and writing templates
├── db.py                SQLite functions
├── schema.sql           Database tables
├── wsgi.py              Entry point for production servers
├── templates/index.html The page
├── static/
│   ├── css/style.css
│   ├── js/main.js
│   └── favicon.svg
├── tests/
│   ├── test_app.py      Backend tests
│   ├── e2e.py           Browser tests
│   ├── fake_tiktok.py   TikTok stand-in, used by tests only
│   └── conftest.py
├── requirements.txt
├── requirements-dev.txt
├── render.yaml          Settings for Render
├── .env.example
└── .gitignore
```

## Run it on a computer (Windows, macOS, Linux)

1. Install Python 3.9 or newer from python.org. On Windows, tick **Add Python to PATH**.
2. Unzip the project and open a terminal inside the `clipsprout` folder.
3. Create a virtual environment:

   ```bash
   python -m venv .venv
   ```

   Activate it. Windows: `.venv\Scripts\activate`. macOS and Linux: `source .venv/bin/activate`.
   (If `python` is not found, use `python3`.)
4. Install the packages:

   ```bash
   pip install -r requirements.txt
   ```
5. Optional: copy `.env.example` to `.env` and set `ADMIN_TOKEN`.
6. Start the site:

   ```bash
   python app.py
   ```
7. Open <http://127.0.0.1:5000>. Press `Ctrl+C` to stop.

The database is created automatically at `instance/clipsprout.db`. To create it
by hand: `flask --app app init-db`.

## Run it on an Android phone (Termux)

These steps have not been tried on a real phone.

1. Install **Termux** from F-Droid.
2. Download `clipsprout.zip`, then in Termux:

   ```bash
   pkg update && pkg install python unzip
   termux-setup-storage          # allow access to your Downloads
   cd ~
   unzip ~/storage/downloads/clipsprout.zip
   cd clipsprout
   pip install -r requirements.txt
   python app.py
   ```
3. Open <http://127.0.0.1:5000> in your phone's browser.

## Put it online

A site running on your own device is only visible to you. To share it, use a host.

### Render

1. Put the project in a GitHub repository. From Termux or a terminal, inside the folder:

   ```bash
   pkg install git gh        # Termux only; on a computer install Git and GitHub CLI
   gh auth login
   git init -b main
   git add .
   git commit -m "ClipSprout"
   gh repo create clipsprout --private --source=. --push
   ```

   Git may first ask you to set your name and email; it shows the two commands.
2. At render.com, sign in, choose **New > Blueprint**, connect the repository and apply.
   `render.yaml` supplies the settings.
3. Without the blueprint, choose **New > Web Service** and set:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn wsgi:app --workers 2 --threads 4 --timeout 60`
   - Environment: `TRUST_PROXY=1` and your own `ADMIN_TOKEN`
4. Open `https://YOUR-SITE.onrender.com/api/health`. It should show `"status":"ok"`.
   Then submit one real video link.

On Render's free plan the service sleeps after 15 minutes without visitors, and
its files are erased on each restart, redeploy or sleep. **That deletes the
SQLite database**, including contact messages. To keep data, use a paid instance
with a persistent disk and point `DATABASE_PATH` at it.
See <https://render.com/docs/free>.

### PythonAnywhere

1. Create an account, upload `clipsprout.zip` in **Files**, then in a Bash console:

   ```bash
   unzip clipsprout.zip && cd clipsprout
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. In **Web**, add a web app with **Manual configuration** and the same Python
   version that `python3 --version` shows. Set the virtualenv to
   `/home/YOURNAME/clipsprout/.venv`.
3. Replace the WSGI configuration file's contents with:

   ```python
   import sys
   sys.path.insert(0, "/home/YOURNAME/clipsprout")
   from wsgi import application
   ```
4. Press **Reload**.

Free accounts can only call sites on PythonAnywhere's allowlist. If
`www.tiktok.com` is blocked, results will say TikTok details are unavailable.
The database stays on disk here.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `ADMIN_TOKEN` | empty | Enables `/api/admin/messages` |
| `DATABASE_PATH` | `instance/clipsprout.db` | SQLite file |
| `RATE_LIMIT_PER_MINUTE` | `20` | Per visitor, per server process. Raise it if real visitors get "Too many requests" |
| `TRUST_PROXY` | `0` | Number of proxies in front of the app |
| `APP_HOST`, `PORT` | `127.0.0.1`, `5000` | For `python app.py` |

## Reading contact messages

On your own machine or a host with a terminal:

```bash
flask --app app messages
```

Online, with your token:

```bash
curl -H "Authorization: Bearer YOUR_TOKEN" https://YOUR-SITE/api/admin/messages
```

## API

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Server and database check |
| `POST /api/validate` | `{url}`: format check only |
| `POST /api/submissions` | `{url, service, topic, tone, caption}`: create results |
| `GET /api/submissions/<id>` | Reopen results |
| `DELETE /api/submissions/<id>` | Delete results |
| `POST /api/contact` | `{name, email, message}` |
| `GET /api/admin/messages` | List messages (token required) |

`service` is `analysis`, `captions`, `hashtags` or `optimization`.
`tone` is `casual`, `funny`, `educational` or `inspirational`.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
python -m playwright install chromium
python tests/e2e.py
```

## Before you open it to the public

- Test a few real links on the live site. The automated tests use a stand-in for
  TikTok, so they do not prove that TikTok currently answers your host.
- TikTok has announced changes to its embed service. If lookups stop working,
  check <https://developers.tiktok.com/docs/en/embed-videos>.
- Saved data includes names and email addresses. Publish a short privacy notice
  and delete messages you no longer need.
- The rate limit is basic and resets on restart. A busy public site needs more.
