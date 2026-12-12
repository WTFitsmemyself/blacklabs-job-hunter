# BlackLabs Job Hunter

Milestones M0 (shell, sign-in, design system), M1 (resume upload, AI parsing, editable profile) M2 (job discovery) and M3 (matching). See the PRD for the full plan.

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

## What works in M2

- Job sources: Remotive, Remote OK, We Work Remotely, Working Nomads and Himalayas (public APIs and feeds), plus Greenhouse, Lever and Ashby company boards that you add in Settings.
- Sync from Settings or Discover. A Celery worker and beat also sync every `SYNC_INTERVAL_HOURS` (default 4). Each source has a minimum interval (Remotive 6 hours, others 2 hours) and the app will not sync faster.
- Jobs are cleaned (plain text, region, seniority, employment type, yearly salary when stated), and the same company plus title seen on two sources is listed once.
- Discover Jobs: search, region, type, seniority, date, salary, sort, Saved and Dismissed tabs, a detail drawer with a link to the original posting. The Overview widgets and job cards now read real data.
- Salary is only shown when the posting states a yearly figure. Nothing is estimated.
- Settings shows each source as connected, disconnected or unavailable, with the real reason.

First real sync: the parsers are tested on sample data written to each provider's documented format. Live responses may differ in small ways, so check each source's status after your first sync and tell me if one shows unavailable.

Migrations: the Docker backend runs `alembic upgrade head` on start. Installs from M1 upgrade in place.

## What works in M3

- Every remote job gets a quick score from rules: skills overlap, title fit, experience years, seniority, industry and remote eligibility. Weights: skills 35, experience 15, seniority 15, industry 15, remote eligibility 20.
- Hard requirements rule a job out with a stated reason: open only to countries you cannot work from, an excluded country, pay below your minimum, an employment type you do not want, or a level two steps away from yours.
- The best candidates are then reviewed by the AI (15 after each sync, 30 per click on "Review more with AI"). It scores skills, experience, seniority and industry, and explains why, with quotes from the posting. Quotes that are not in the posting are dropped.
- If the gateway is down, quick scores stay and the page says AI review is paused. Scores update when you edit your profile or preferences.
- Recommended Jobs, the Overview cards and the job drawer show the score and breakdown. Quick scores are labelled as such.
- Eligibility needs the countries you can work from (My Profile, Job preferences). Without them it stays neutral, and the Recommended page says so.
- Postings that mention sanctions or export restrictions get a caution when your work countries include a sanctioned country. It does not rule the job out.

Limits: the AI sees the job text and a trimmed profile (no name or contact details). Set `AI_MATCHING_ENABLED=false` to keep everything on your machine. Embeddings are not used yet.

## Not built yet

Contacts, emails and sending (M4), tracking (M5), automation (M6).
