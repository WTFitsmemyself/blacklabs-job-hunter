# BlackLabs Job Hunter

Milestones M0 (shell, sign-in, design system), M1 (resume upload, AI parsing, editable profile) M2 (job discovery), M3 (matching), M4 (contacts, tailored CVs, email drafts, Gmail sending) and M5 (tracking, replies, follow-ups, analytics). See the PRD for the full plan.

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

## What works in M4

- Contacts: Find public contacts reads the posting text (and the company page when the apply link leaves the job board, if robots.txt allows). Every address keeps the page it came from. Addresses whose domain has no mail server are dropped. Aggregator addresses and no-reply, press, support and similar inboxes are skipped. You can also add an address yourself. Nothing is guessed. Many postings list no email. Those become manual applications.
- Prepare application: builds a CV tailored to the job from your profile, as a plain single-column PDF that applicant tracking systems can read. It only reorders skills and picks bullets. Anything the AI suggests that is not already in your profile is thrown away, and an invented number in a rewritten summary makes it fall back to your original. Without the AI, rules do the selection.
- A first email draft is written by the AI with checks (names the company, says the CV is attached, no placeholders, no numbers that are not in your profile or the posting, not too similar to earlier emails). If the AI is down you get a plain template, labelled as one.
- Email Center: edit the recipient, subject and message, choose tailored CV or master resume, preview the PDF, send a test to yourself, approve, then send after a final confirmation.
- Safeguards: sending is off until you switch it on in Settings. Approval covers the exact recipient, subject, message and attachment, so any edit cancels it. Daily limit (default 10, resets at midnight UTC), minimum seconds between sends, no second email to the same address within 30 days, and a warning when you already applied to the same company. If Gmail does not confirm a send, it is not marked as sent and you are told to check your Sent folder before retrying.
- Gmail uses the official API with only the send permission. The refresh token is stored encrypted. Every step is written to the audit log (`/api/v1/audit`).
- Recruiters page lists the contacts found, with sources.

Setup: add the Gmail redirect URI from `.env.example` in Google Cloud and enable the Gmail API. Connect Gmail from Settings.

Not tested live: sending through Gmail and the contact search on real pages. Both are tested with stand-ins. Use "Send test to myself" first.

## What works in M5

- Applications page: every application with its stage (Prepared, Ready to send, Sent, Responded, Interview, Offer, Rejected), match score, recipient, follow-up date, and flags for new replies, bounces and follow-ups due. Click one for replies, status, notes, a reminder date and a history of what happened. Applications you made by hand can be tracked too.
- Reply detection is optional and off until you turn it on in Settings. It uses Google's read-only metadata permission: sender, subject-type headers, labels and Gmail's short preview. It cannot read the text of your emails. Replies are checked every hour, or on demand. A reply moves a sent application to Responded. Automatic replies and bounces are told apart from real replies. A bounce is flagged and blocks follow-ups.
- Hints such as "looks like an interview request" come from keywords in Gmail's preview. They never change a status by themselves: you confirm. If Gmail does not return the preview for this permission, you simply set the status yourself.
- Follow-ups: due after a number of days you choose (default 7). The AI (or a plain template) drafts a short note. Same rules as the first email: you edit, approve and confirm, and the daily limit and pause between sends apply. It is sent in the same thread, to the same address, without attachment. At most 2 follow-ups, at least 5 days apart, and none after a response.
- Analytics: funnel, response and interview rates, applications per week and month, jobs found per week, sources that got replies, and average listed salary per currency. Everything is computed from real records and empty until there is data. Sources do not provide an industry, so tags on jobs that replied stand in.
- The Overview response card now shows replies against emails sent.

Google setup for reply detection: add the `gmail.metadata` scope to your OAuth consent screen. With a Workspace account, set the app type to Internal so no Google review is needed.

## Not built yet

Automation rules, the audit log screen and notifications (M6), then hardening (M7).
