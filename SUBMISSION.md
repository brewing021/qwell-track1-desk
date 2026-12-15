# Submission: QWELL Volunteer & Gift Desk

## 1. Team and track

- Team name: **[FILL IN]**
- Team members: **Inks (@brewing021) [add teammates]**
- Track: **Modern Organization Operations (Track 1)**
- How far we got: **Minimum demo complete** (gift notice → editable record → approval → CSV + thank-you draft, duplicate blocked). **Full brief, partly:** Alex's journey on the scenario clock (first offer with reasons, availability change from email AX-08, follow-up, per-purpose preferences, outbox approval) and a digest for Clayton whose counts match `GET /org/activation`.
- QWELL user: **General Operations Lead**, with **Executive Director Clayton Gibson** reading the digest.

**Summary.** A small local web app. The ops lead pastes a gift notice and gets a record they can check against the source, plus a thank-you draft. The volunteer agent reads a person's whole history (signup, emails, preferences) and proposes the next step: a fitting first task, a smaller task when their time drops, a follow-up, or nothing. It never sends anything; a person approves every message into the mock outbox. Clayton gets one digest with counts copied from the API, the stalled, duplicate and paused people found by code, and the signups Claude routes to a person (CRO, Spanish reply, accessibility, remote-only). Claude does the reading and writing. Plain code enforces the rules.

## 2. The demo judges see by 8:00

- Starting point: mock API at `http://127.0.0.1:8787`, clock reset to `start` (Nov 2, 2026, 9:00). Endpoints: `/clock`, `/story/alex`, `/org/signups`, `/org/opportunities`, `/org/assignments`, `/org/activation`, `/org/onboarding/status`, `/contact-preferences`, `/outbox`.
- Steps:
  1. **Gift intake:** paste the Juniper Circle notice → Claude extracts date, donor, amount, purpose and reference. Code confirms the amount appears verbatim in the source. A volunteer approves → one CSV row plus a thank-you that keeps "volunteer training". Paste again → flagged as a duplicate of DEMO-017, saving blocked, total still $250, one draft.
  2. **Alex at `start`:** the agent offers OPP-101 (newsletter proofread, 30 min) and says why it fits (editing skills, 40 min/week, remote). Approve → recorded in the outbox and the assignment recorded.
  3. **`availability_drop`:** the agent cites AX-08 ("about 15 minutes a week") and replans to a ≤15-minute task.
  4. **`appeals_paused`:** fundraising_appeals shows paused; a fundraising draft is blocked by code, and program updates are still allowed.
  5. **Digest at `event_day`:** 14 active / 2 inactive / 65 never activated / 1 paused / 2 withdrawn (copied from the API), exceptions and routing.
- Planted cases handled: duplicate gift notice (DEMO-017); SU-0009 + SU-0038 merged as one person (same phone, email differs only in case); SU-0023 paused (no asks); Alex's availability drop only in AX-08; Alex's fundraising pause on Dec 8; the never-replied and stalled signups (from `/org/onboarding/status`); Claude triage for SU-0044 (business → CRO), SU-0047 (Spanish), SU-0031 (accessibility), SU-0042 (remote-only).
- Scorer: Track 1 has none. Digest counts are taken from `GET /org/activation` for the same date, so they match by construction.
- Simulated: sending (mock outbox only), time (scenario clock), data (the pack's synthetic files).

## 3. How another volunteer runs it

- Needs: Python 3.9+ and an Anthropic API key. **No packages to install** (standard library only).
- Setup:
  ```bash
  git clone <this repo> && cd <repo>
  echo 'ANTHROPIC_API_KEY=sk-ant-...' > .env      # .env is git-ignored
  python mock-api/server.py                        # terminal 1
  python app/app.py                                # terminal 2 → http://127.0.0.1:5050
  ```
- Settings: `CLAUDE_MODEL` (default `claude-sonnet-5-5`), `MOCK_API`, `PORT` as environment variables. Prompts and the brand voice are at the top of `app/app.py` (`VOICE`, and the system text in each `api_*` function). Change the wording, not the code checks.
- Setup time: about 5 minutes.
- Test run: follow section 2. A pass means one gift row and one draft after two pastes, the agent citing AX-08 after `availability_drop`, a fundraising draft blocked after `appeals_paused`, and digest counts equal to `/org/activation`.
- **How to pause it:** stop `app/app.py` (Ctrl+C). The agent only acts when a person clicks "Run agent", and nothing reaches the outbox without "Approve", so stopping it leaves nothing queued. Gift records and drafts stay in `app/store/`. Restarting re-reads them, and duplicates are still blocked by reference, so nothing is recorded twice.

## 4. What it costs after the free credits (estimates, not measured)

- Example volume: 40 signups, 60 gifts and 4 digests a month; about 80 agent runs.
- Model: Claude Sonnet 5.5, for reliable reading of messy emails and good drafts. Gift extraction could move to Haiku 5.5.
- Tokens (estimated): gift ≈ 900 in / 450 out; agent run ≈ 8,000 in / 1,000 out; digest ≈ 12,000 in / 3,000 out.
- AI cost per month: ≈ 0.74M input + 0.12M output tokens ≈ **$2.70/month** on Sonnet 5.5 (at the list prices in `starter/README.md`).
- Hosting and software: **$0**. It runs on a laptop.
- Volunteer minutes: about 2–3 minutes of review per signup and 1 minute per gift.
- With a zero AI budget: gift intake falls back to a pattern parser and a template thank-you, and the duplicate check, CSV export, preference blocking and digest counts all still work. Agent planning and signup triage stop.

## 5. Decisions that stay with a person

- Every outgoing message / ops lead or director / an editable draft with its purpose, the preference status and the reason.
- Approving a gift record / a finance volunteer / the extracted row beside the source text, with an amount check.
- A thank-you to a donor / the Executive Director / a draft that keeps the donor's stated purpose.
- A possible duplicate / the ops lead / the matching existing record (saving is blocked until they decide).
- Business and sponsorship signups / the CRO / the triage flag with the signup's words.
- Accessibility requests, wrong-language replies, remote-only fits / the ops lead / a triage flag and the suggested action.
- Anyone who may be in crisis / a person, immediately / the agent stops and shows 988 and The Trevor Project (1-866-488-7386, text START to 678-678); it never counsels.
- Anything the agent isn't sure about / the ops lead / the agent returns "wait" with its reasoning.

## 6. Owner and backup

- Owner: General Operations Lead. Backup: Executive Director.
- January contact: **@brewing021 on GitHub**
- Weekly: Monday, advance to the week (or, in production, read real signups), build the digest, run the agent on new signups and approve the drafts (about 30 minutes).

## 7. Portable export

- Format: CSV (`gifts.csv`) and JSON (`thank_you_drafts.json`); outbox items via `GET /outbox`.
- Contents: date, donor, amount, stated purpose, reference, source text, approver, approval time.
- Command: the **Export CSV** button, or `GET http://127.0.0.1:5050/export/gifts.csv`.
- Load into: any spreadsheet, or a CRM import (Attio, HubSpot, Mailchimp via CSV).
- Third-party lock-in: none. Everything stays in plain files in `app/store/`.

## 8. The January measure

- Measure: share of new signups who get a first reply within 2 days and complete a first task within 7 days, plus leadership minutes per 10 signups.
- Collection: timestamps already recorded by the app (agent run, approval, outbox time) compared with signup time; no extra logging work.
- Baseline (planning estimate, unverified): median 11 days to a first task; 150 leadership minutes per 10 signups; 14 signups with no reply.
- Success after four weeks: every signup replied to within 2 days, at least half complete a first task within 7 days, and under 40 leadership minutes per 10 signups.

## 9. Data and privacy

- Uses: the mock API endpoints listed in section 2; no pack files are read directly.
- Sent to Claude: the pasted gift notice; Alex's events, signup, open remote opportunities and preference statuses; signup free text and notes for triage; the digest's counts. Stays local: gift records, drafts and the CSV.
- Preferences: checked per purpose with `GET /contact-preferences` before a draft is shown. Code removes any draft whose purpose is paused or opted out, and the mock outbox refuses it again (409). Fundraising appeals and program updates are separate.
- Research: the agent is told never to mention the GREATER survey, and code blocks any draft containing "survey". No survey data is read or stored.
- No answer-key file went into a prompt (Track 1 has no scorer).
- Before real data: the crisis keyword check should be reviewed by QWELL, along with consent for sending signup text to the API, an access-controlled store for gift records, and a real sender with unsubscribe handling.

## 10. Repo

- Repo URL: **https://github.com/brewing021/qwell-track1-desk**
- MIT License in root: **yes** (`LICENSE` from the pack)
- Commit to judge: **[latest commit on main]**
- Video: **[link to the 2-minute recording]**
