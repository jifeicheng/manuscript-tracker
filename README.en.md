# Manuscript Tracker

[简体中文](README.md) · English

Track Elsevier and Springer Nature submissions in a self-hosted dashboard. Set a different interval for each manuscript, follow changes in reviewer counts, and receive SMTP alerts when a review progresses.

![Compact English submission list in dark mode](docs/screenshots/list-en.png)

## Quick start

Install Python 3.13, uv and Node.js 22.12+ with npm. From the repository root, run the following commands.

```sh
cd front
npm ci
npm run build
cd ../backend
uv sync --locked
uv run python main.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) and create the single administrator account before exposing the service. Flask serves the built Vue app and the API on the same port. On subsequent starts, run `uv run python main.py` in `backend/`.

## Tracking a submission

- **Elsevier** accepts a tracking URL or UUID. **Springer Accounts** discovers submissions periodically and supports password or ORCID sign-in. For ORCID, first sign in at [Springer Nature](https://submission.springernature.com/your-submissions), authorize access and check that your submissions appear. Two-factor authentication and additional verification can interrupt renewal.
- Click a check interval to change it. The minimum is 10 minutes. Paused submissions still support manual checks.
- Save your SMTP settings and send a test email. The first successful check establishes a baseline. Later changes to status, stage, publisher notes, reviewer counts or timeline events can trigger alerts. Recipient selection uses the first configured address list in this order — submission, Springer account, global default, administrator.
- The globe menu switches between the browser language, Simplified Chinese and English. Publisher statuses, stages and timeline events always appear in English. Email language is a separate server setting under **Email Notifications** and defaults to Simplified Chinese. Changing the interface language leaves snapshots and the notification schedule intact.

## Screenshots

All screenshots use fictional submissions and example addresses.

| [Dashboard](docs/screenshots/overview-zh.png) | [Submission history](docs/screenshots/detail-zh.png) | [Email settings](docs/screenshots/email-zh.png) | [Mobile](docs/screenshots/mobile-en.png) |
| --- | --- | --- | --- |
| ![Dashboard](docs/screenshots/overview-zh.png) | ![Timeline](docs/screenshots/detail-zh.png) | ![Email](docs/screenshots/email-zh.png) | ![Mobile](docs/screenshots/mobile-en.png) |

## Deploying the bundle

After building the frontend, run `uv run python package_release.py` inside `backend/`. Copy `releases/tracker-backend.tar.gz` to your server. The server does not need Node.js.

```sh
tar -xzf tracker-backend.tar.gz
cd backend
uv sync --locked --no-dev
uv run --no-dev gunicorn -c gunicorn.conf.py 'app:create_app()'
```

Use one Gunicorn worker to avoid duplicate schedulers. Terminate HTTPS at your reverse proxy. See the [Nginx example and backend settings](backend/README.en.md) and [Vite development guide](front/README.en.md).

The default SQLite file is `backend/data/tracker.db`. Set `TRACKER_DB` to a persistent location outside the release directory. Account credentials, session cookies and SMTP passwords use AES-256-GCM. Without an external key, SQLite also stores the encryption key. To separate it from the database, set `AES_SECRET_KEY` to exactly 32 bytes before initial setup. Keep a secure backup of both the database and its original key. Never commit credentials, private screenshots or database files.

## Verification

Run `uv run pytest -v` in `backend/` for local protocol replays, temporary database tests and simulated SMTP. Run `npm run build` in `front/` for type checking and the production build.

This independent project is intended for accounts and manuscripts you are authorized to access. Publisher sign-in requirements and page layouts can change. Check the publisher’s site for the definitive submission status.
