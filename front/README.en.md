# Manuscript Tracker Web Interface

[简体中文](README.md) · English

The frontend uses Vue 3, TypeScript, Vite, Pinia, Vue Router, and Tailwind CSS. It includes the manuscript overview, monitoring settings for each manuscript, Springer account management, email notifications, and system settings. Theme preferences are saved in the browser.

## Local Development

Use Node.js 22.12 or a newer LTS release. Start the backend with `uv run python main.py` from `backend/`. In a second terminal, run these commands from the repository root.

```sh
cd front
npm ci
npm run dev
```

Open the URL printed by Vite. The default is [http://localhost:5173](http://localhost:5173). The development server proxies `/api` requests to `http://127.0.0.1:5000`. On first use, the app opens the administrator setup page.

## Springer ORCID Sign-In

In **Springer Accounts**, select **ORCID sign-in**. Follow the on-screen instructions to authorize the connection on Springer's submissions page, then return to the tracker to enter and verify your credentials. See the [backend guide to ORCID sign-in and session renewal](../backend/README.en.md#connect-a-springer-account-via-orcid).

## Build and Deploy

From `front/`, run the build.

```sh
npm run build
```

The build runs `vue-tsc --noEmit` and writes the static assets to `../backend/frontend_dist/`. Flask serves the web interface and `/api` on the same port. Start the backend with `uv run python main.py` from `backend/` and open [http://127.0.0.1:5000](http://127.0.0.1:5000).

For a separate frontend deployment, set `VITE_API_BASE_URL=https://api.example.org` when building and add the frontend origin to `TRACKER_CORS_ORIGINS` on the backend. The combined deployment bundle uses the same-origin API by default. See the [backend packaging instructions](../backend/README.en.md#build-the-deployment-bundle).

## Display Language

Use the globe button on the sign-in page, setup page, or navigation bar to change the display language. The browser saves the choice as `system`, `zh-CN`, or `en` in `tracker.locale`. The system option uses Simplified Chinese when the browser language is Chinese and English otherwise. Set the email language separately under **Email Notifications**.

The interface uses Vue I18n. When editing interface text, update both `src/i18n/locales/en.ts` and `src/i18n/locales/zh-CN.ts`. Use `t()` in components and `computed()` for dynamic options so labels update when the language changes. Springer Nature and Elsevier manuscript statuses, stages, and official timeline entries always appear in English.
