# BlackLabs Job Hunter

Milestones M0 (shell, sign-in, design system) and M1 (resume upload, AI parsing, editable profile). See the PRD for the full plan.

## Run it

```bash
cp .env.example .env     # set SECRET_KEY; add Google and FreeLLMAPI details when you have them
docker compose up --build
```

- App: http://localhost:3000
- API docs: http://localhost:8000/docs

With `ALLOW_DEV_LOGIN=true` the login page offers a local dev user. Turn it off outside your own machine.

## What works in M0

- Google sign-in (OAuth, optional Workspace domain lock). Not tested against real credentials yet.
- Settings shows live status of PostgreSQL, Redis, the FreeLLMAPI gateway and Google sign-in. Job sources and Gmail show as unavailable until M2 and M4.
- All ten navigation screens exist. Overview carries the Orion layout with real empty states. The other nine say which milestone builds them.
- Light and dark themes.

## What works in M1

- Upload a resume PDF on My Profile. It is stored privately, read with PyMuPDF, then structured by the model through FreeLLMAPI. Reading runs in the background and the page updates when it finishes.
- Email, LinkedIn, Portfolio and the project links are taken straight from the PDF, not from the model, so they cannot be invented.
- The first parsed resume fills your profile automatically. Later resumes only replace it if you click "Use for profile".
- Every field is editable and saved. Job preferences (titles, seniority, remote scope, salary floor, work and excluded countries) are saved too.
- If the gateway is down, the resume shows "Could not be read" with the reason. Nothing is faked.

Tests: `pip install -r backend/requirements-dev.txt && cd backend && python -m pytest tests` (uses a stubbed model, so no gateway needed).

Schema note: M1 creates tables on startup. Alembic migrations arrive before M2. Profile lists (skills, experience, and so on) are stored as JSON on one profile row instead of separate tables, since they are edited as a whole.

## Not built yet

Job sources (M2), matching (M3), contacts, emails and sending (M4), tracking (M5), automation (M6).
