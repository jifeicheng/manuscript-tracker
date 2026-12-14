# Manuscript Tracker Backend

[简体中文](README.md) · English

The Flask backend stores Elsevier and Springer Nature manuscripts, publisher timelines, check history, and email delivery logs in SQLite. Create the administrator account from the web interface on first use. Authenticated API requests use a Bearer JWT. Each manuscript has its own check interval and can be paused or checked manually.

## Development

Install Python 3.13 and uv, then run the following commands from the repository root.

```sh
cd backend
uv sync --locked
uv run python main.py
```

The backend listens on `127.0.0.1:5000` by default and creates `backend/data/tracker.db` on first start. Use `--host`, `--port`, and `--db` to override those defaults. From `backend/`, you can run these commands to start with a separate database, check the setup endpoint from another terminal, or run the tests.

```sh
uv run python main.py --host 127.0.0.1 --port 5000 --db ./data/development.db
curl http://127.0.0.1:5000/api/setup/status
uv run pytest -v
```

After building the frontend, open [http://127.0.0.1:5000](http://127.0.0.1:5000). For live reload, run Vite separately using the instructions in `front/README.en.md` in the source checkout. Local HTTP replay tests bind to the loopback interface and use anonymized HTML fixtures to verify the two-step sign-in.

## Connect a Springer Account via ORCID

1. Open the [Springer submissions page](https://submission.springernature.com/your-submissions) in your browser and sign in with ORCID. Select **Authorize access** if prompted and confirm your submissions are visible.
2. In the tracker, add or edit the Springer account and select **ORCID sign-in**. Enter your Springer submission email, ORCID email or iD, and ORCID password, then select **Verify and save**.

The server verifies the credentials over HTTPS and encrypts them and the Springer session before storing them. It reuses the session and tries to sign in again when it expires. Two-factor authentication, CAPTCHA, or IP restrictions may prevent automatic renewal. If prompted to authorize access, complete the prompt on Springer and retry in the tracker.

If an existing account displays **Add ORCID credentials**, edit that account. Keep the same Springer submission email to retain its manuscripts and history.

## Environment Variables

| Variable | Purpose |
| --- | --- |
| `TRACKER_DB` | SQLite file path. The CLI flag `--db` takes precedence. |
| `AES_SECRET_KEY` | Optional encryption key. It must be exactly 32 bytes in UTF-8. An empty value is invalid. If unset, the key is stored in SQLite. Retain both the original key and database when restoring the service. |
| `TRACKER_CORS_ORIGINS` | Comma-separated frontend origins, such as `https://tracker.example.org`. Same-origin deployments can leave this unset. |
| `TRACKER_START_SCHEDULER` | Defaults to `1`. Set it to `0` to disable the background scheduler. |
| `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` | Proxy environment variables used by HTTPX. The global proxy in the tracker takes precedence over the environment. A Springer account proxy takes precedence over the global proxy. |

The backend sends email after committing the new snapshot. Failed deliveries appear in the email audit log. SMTP connection tests and per-manuscript test emails use the saved SMTP configuration and are available before automatic alerts are enabled. The Outlook preset supplies the host and port. The tracker can send using a password or app password with providers that support it. Outlook.com requires OAuth 2.0. [Microsoft SMTP settings](https://support.microsoft.com/en-us/outlook/pop-imap-and-smtp-settings-for-outlook-com)

## Build the Deployment Bundle

Build Vue from a full source checkout and package its static assets with the backend. The frontend uses the same-origin `/api` by default.

```sh
cd front
npm ci
npm run build
cd ../backend
uv export --locked --no-dev --no-emit-project --no-hashes --output-file requirements.txt
uv run python package_release.py
```

The build writes static assets to `backend/frontend_dist/`. The archive `backend/releases/tracker-backend.tar.gz` contains a deployable `backend/` directory with the application and static assets. Keep your existing SQLite database and encryption key settings when upgrading.

## Production Deployment

Extract the bundle on a server with Python 3.13. You can install the pinned dependencies with pip and start the backend directly.

```sh
cd backend
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Use uv to run Gunicorn in production. It serves the web interface, static assets, and `/api` on the same port.

```sh
tar -xzf tracker-backend.tar.gz
cd backend
uv sync --locked --no-dev
uv run --no-dev gunicorn -c gunicorn.conf.py 'app:create_app()'
```

Gunicorn listens on `127.0.0.1:5000` by default. Use one worker so there is one APScheduler instance. Rebuild the deployment bundle when updating the frontend.

To serve HTTPS with Nginx, forward all requests to Gunicorn. Flask handles Vue routes, static asset caching, and API requests.

```nginx
server {
    listen 443 ssl;
    server_name tracker.example.org;
    ssl_certificate /etc/letsencrypt/live/tracker.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tracker.example.org/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Authorization $http_authorization;
        proxy_read_timeout 180s;
    }
}
```

After deploying, open the site through a private access point to create the administrator and configure SMTP. Use SQLite's backup facilities to back up the database. If you set the encryption key through the environment, back it up separately.

## Interface and Email Languages

API messages are available in Simplified Chinese and English. The API reads `Accept-Language`, defaults to Simplified Chinese, and reports the selected language in `Content-Language`. Manuscript titles, publisher statuses, raw snapshots, and previously sent email bodies retain their original text.

Set the email language under **Email Notifications**, or send `{"notification_language":"en"}` to `PUT /api/settings`. Supported values are `zh-CN` (the default) and `en`. The setting is stored in `system_settings`. You can also set it through `PUT /api/smtp` in the same transaction as the SMTP configuration. The setting applies to connection tests, per-manuscript test emails, and automatic notifications.
