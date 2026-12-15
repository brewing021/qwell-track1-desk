"""QWELL Volunteer & Gift Desk - Track 1 prototype (Claude Impact Lab Austin).

No packages to install: Python 3.9+ standard library only.
  1. Start the mock API:   python mock-api/server.py
  2. Put your key in .env at the repo root:  ANTHROPIC_API_KEY=sk-ant-...
  3. Run this app:         python app/app.py   ->  http://127.0.0.1:5050

Claude reads and writes (extracts fields, notices Alex's availability change, drafts messages).
Plain code enforces the rules (duplicates, per-purpose preferences, counts, approval before outbox).
Nothing is ever sent: approved drafts go to the mock API's outbox, which only records them.
"""
import csv, json, os, re, statistics, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
STORE = HERE / "store"; STORE.mkdir(exist_ok=True)
GIFTS_CSV = STORE / "gifts.csv"
DRAFTS_JSON = STORE / "thank_you_drafts.json"
MOCK = os.environ.get("MOCK_API", "http://127.0.0.1:8787")
PORT = int(os.environ.get("PORT", "5050"))

# ---------------------------------------------------------------- .env + Claude
def load_env():
    for p in (ROOT / ".env", HERE / ".env"):
        if p.exists():
            for line in p.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
load_env()
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")

def has_key():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))

def claude(system, user, max_tokens=1500):
    """Call the Messages API with urllib. Returns text. Raises RuntimeError with a readable message."""
    if not has_key():
        raise RuntimeError("No ANTHROPIC_API_KEY found. Add it to .env at the repo root and restart the app.")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps({"model": MODEL, "max_tokens": max_tokens, "system": system,
                         "messages": [{"role": "user", "content": user}]}).encode(),
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Claude API error {e.code}: {e.read().decode()[:300]}")
    return "".join(b.get("text", "") for b in data.get("content", []))

def claude_json(system, user, max_tokens=1500):
    text = claude(system + "\nReply with one JSON object only, no prose, no code fences.", user, max_tokens)
    text = re.sub(r"```(?:json)?", "", text)
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):  # parse the first complete JSON object, ignore anything after it
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(text[i:])
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    raise RuntimeError("Claude did not return valid JSON. Try running again. Start of reply: " + text[:200])

VOICE = ("You write for QWELL Community Foundation, an Austin LGBTQIA+ nonprofit. Voice: warm, plain, direct, "
         "community-first, never pushy, short sentences. Always write 'QWELL' in capitals. Use the person's pronouns. "
         "Never invent facts, amounts or dates that are not in the input.")

# ---------------------------------------------------------------- mock API
def mock(method, path, body=None):
    req = urllib.request.Request(MOCK + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {"error": str(e)}
    except urllib.error.URLError:
        raise RuntimeError(f"Mock API not reachable at {MOCK}. Start it with: python mock-api/server.py")

# ---------------------------------------------------------------- Screen 1: gifts
GIFT_FIELDS = ["date", "donor", "amount", "purpose", "reference", "source_text", "approved_by", "approved_at"]

def ensure_csv():
    """Always keep a header line, so a missing or empty file can never break reading."""
    if not GIFTS_CSV.exists() or not GIFTS_CSV.read_text().strip():
        GIFTS_CSV.write_text(",".join(GIFT_FIELDS) + "\n")
    elif not GIFTS_CSV.read_text().startswith("date,"):
        GIFTS_CSV.write_text(",".join(GIFT_FIELDS) + "\n" + GIFTS_CSV.read_text())

def read_gifts():
    ensure_csv()
    with GIFTS_CSV.open() as f:
        return [r for r in csv.DictReader(f) if r.get("amount")]

def read_drafts():
    return json.loads(DRAFTS_JSON.read_text()) if DRAFTS_JSON.exists() else []

def gift_key(g):
    ref = (g.get("reference") or "").strip().upper()
    if ref:
        return "REF:" + ref
    return "NOREF:" + "|".join(str(g.get(k, "")).strip().lower() for k in ("date", "donor", "amount"))

def find_duplicate(g):
    k = gift_key(g)
    return next((x for x in read_gifts() if gift_key(x) == k), None)

def regex_extract(text):
    """Fallback used only when Claude is unavailable, so the demo still runs."""
    m_amt = re.search(r"\$\s?([\d,]+(?:\.\d{2})?)", text)
    m_ref = re.search(r"reference\s+([A-Z0-9-]+)", text, re.I)
    m_date = re.search(r"([A-Z][a-z]{2,8}\.? \d{1,2}, \d{4})", text)
    m_donor = re.search(r"\.\s*([A-Z][\w&' .-]+?) gave", text)
    m_purp = re.search(r"\bfor ([^.]+)\.", text)
    return {"date": m_date.group(1) if m_date else "", "donor": m_donor.group(1).strip() if m_donor else "",
            "amount": m_amt.group(1).replace(",", "") if m_amt else "", "purpose": m_purp.group(1).strip() if m_purp else "",
            "reference": m_ref.group(1).rstrip(".") if m_ref else "", "extracted_by": "regex fallback (no Claude key)"}

def api_extract(body):
    text = (body.get("text") or "").strip()
    if not text:
        return 400, {"error": "Paste a gift notice first."}
    try:
        g = claude_json(
            "Extract one gift record from a donation notice. Keys: date (ISO YYYY-MM-DD), donor (as written), "
            "amount (number as string, no $), purpose (the donor's stated purpose, exact words, or empty), "
            "reference (gift/source reference as written, or empty), quote_amount and quote_purpose (the exact substring "
            "of the notice each came from). If something is not in the notice, leave it empty; never guess.",
            text, 600)
        g["extracted_by"] = "Claude (" + MODEL + ")"
    except Exception as e:
        g = regex_extract(text); g["warning"] = str(e)
    # code-side check: the amount Claude returned must literally appear in the notice
    amt = str(g.get("amount", "")).replace(",", "")
    g["amount_verified_in_source"] = bool(amt) and (amt in text.replace(",", "") or amt.rstrip("0").rstrip(".") in text.replace(",", ""))
    g["source_text"] = text
    dup = find_duplicate(g)
    g["duplicate_of"] = dup
    return 200, g

def api_approve(body):
    g = {k: str(body.get(k, "")).strip() for k in GIFT_FIELDS}
    if not g["approved_by"]:
        return 400, {"error": "Enter the name of the volunteer approving this record."}
    try:
        float(g["amount"])
    except ValueError:
        return 400, {"error": "Amount must be a number."}
    dup = find_duplicate(g)
    if dup:
        return 409, {"duplicate": True, "message": f"Duplicate of {dup.get('reference') or 'an existing gift'} "
                     f"approved by {dup['approved_by']}. Flagged for review; no new row and no new thank-you.",
                     "existing": dup, "total": gifts_total()}
    import datetime as dt
    g["approved_at"] = dt.datetime.now().isoformat(timespec="seconds")
    ensure_csv()
    with GIFTS_CSV.open("a", newline="") as f:
        csv.DictWriter(f, fieldnames=GIFT_FIELDS).writerow(g)
    try:
        ty = claude(VOICE + " Write a short thank-you note (60-90 words) from QWELL to the donor. Mention the exact "
                    "amount and their stated purpose in their words. No new ask for money. Sign off 'The QWELL team'. "
                    "Plain text only.", "Gift record: " + json.dumps({k: g[k] for k in ("date", "donor", "amount", "purpose")}), 800).strip()
    except Exception:
        ty = ""
    if not ty:
        ty = (f"Dear {g['donor']},\n\nThank you for your gift of ${g['amount']} for {g['purpose']}. "
              f"It goes straight to that work, and we're grateful.\n\nThe QWELL team")
    drafts = read_drafts()
    drafts.append({"reference": g["reference"], "donor": g["donor"], "purpose": g["purpose"],
                   "status": "draft - needs director approval", "body": ty})
    DRAFTS_JSON.write_text(json.dumps(drafts, indent=2))
    return 200, {"saved": g, "thank_you": ty, "total": gifts_total(), "rows": len(read_gifts())}

def gifts_total():
    return round(sum(float(x["amount"] or 0) for x in read_gifts()), 2)

def api_gifts(_):
    return 200, {"gifts": read_gifts(), "drafts": read_drafts(), "total": gifts_total()}

def api_reset_gifts(_):
    GIFTS_CSV.write_text(",".join(GIFT_FIELDS) + "\n")
    DRAFTS_JSON.write_text("[]")
    return 200, {"ok": True}

# ---------------------------------------------------------------- Screen 2: Alex
ALEX_EMAIL = "alex.reyes@example.net"
CRISIS = re.compile(r"(suicid|kill myself|end it all|end my life|self[- ]harm|hurt myself|harm myself|can'?t go on|cannot go on|"
                    r"no reason to live|don'?t want to be here|want to die|better off without me|not safe at home)", re.I)

def prefs_for(email):
    s, p = mock("GET", "/contact-preferences?email=" + email)
    out = {}
    for ent in p.get("entities", []):
        if ent.get("do_not_contact"):
            out["_do_not_contact"] = True
        for pr in ent.get("preferences", []):
            # strictest status across linked records wins
            cur = out.get(pr["purpose"])
            if cur is None or pr["status"] in ("opted_out", "paused"):
                out[pr["purpose"]] = pr["status"]
    return out

def api_clock(_):
    return mock("GET", "/clock")

def api_advance(body):
    return mock("POST", "/clock/advance", {"to": body.get("to")} if body.get("to") else {"days": body.get("days", 7)})

def api_reset_clock(_):
    mock("POST", "/outbox/reset", {})
    return mock("POST", "/clock/reset", {})

def api_alex_agent(_):
    _, clock = mock("GET", "/clock")
    _, story = mock("GET", "/story/alex")
    _, signup = mock("GET", "/org/signups/SU-ALEX")
    _, opps = mock("GET", "/org/opportunities?remote=1&status=open")
    _, assigns = mock("GET", "/org/assignments")
    _, outbox = mock("GET", "/outbox")
    prefs = prefs_for(ALEX_EMAIL)
    events = story.get("events", [])
    crisis = [e["event_id"] for e in events if e.get("from") == "alex" and CRISIS.search(e.get("body", ""))]
    if crisis:
        return 200, {"route_to_person": True, "reason": f"Possible crisis language in {crisis}. A person must respond now. "
                     "Resources: 988 Suicide & Crisis Lifeline (call or text 988); The Trevor Project 1-866-488-7386 or text START to 678-678.",
                     "prefs": prefs}
    ev = [{"id": e["event_id"], "at": e["at"], "kind": e["kind"], "from": e["from"], "subject": e.get("subject"),
           "body": e.get("body", "")[:900]} for e in events]
    opp_list = [{k: o.get(k) for k in ("opp_id", "title", "minutes_needed", "skills", "due", "voice_cue", "schedule")}
                for o in (opps if isinstance(opps, list) else [])]
    ctx = {"now": clock.get("now"), "signup": signup, "events_so_far": ev, "open_remote_opportunities": opp_list,
           "contact_preferences_by_purpose": prefs,
           "assignments": assigns if isinstance(assigns, list) else assigns.get("items", assigns),
           "outbox_already_recorded": [{k: i.get(k) for k in ("at", "purpose", "subject")} for i in outbox.get("items", [])]}
    sysmsg = (VOICE + " You are QWELL's volunteer operations agent, working for the General Operations Lead. "
        "Read Alex Reyes's (they/them) full history up to 'now' and decide the single best next step. "
        "Rules: (1) Alex's CURRENT availability comes from their most recent message about time, not the signup form; cite the event id. "
        "(2) Only offer an opportunity that fits current minutes/week, is remote, open and not past due relative to now. "
        "(3) Never draft a purpose whose preference is paused or opted_out; program_updates and volunteer_asks are separate from fundraising_appeals. "
        "(4) Do not repeat a message already in the outbox or already sent in the history. "
        "(5) Never mention or ask about the GREATER wellbeing survey answers; research stays out of the relationship record. "
        "(6) If nothing should be sent now, say so and set draft to null. "
        "JSON keys: availability_minutes_per_week (number), availability_source (event id + short quote), "
        "stage (one short phrase), what_changed (one sentence), plan (2-4 short bullet strings), "
        "next_action ('offer_task'|'follow_up'|'thank_and_next_step'|'program_update'|'reply'|'wait'), "
        "opp_id (or null), why_it_fits (one sentence, or null), follow_up_on (YYYY-MM-DD or null), "
        "draft (null or {purpose: one of volunteer_asks|program_updates|direct_reply|fundraising_appeals, related_id: event id if direct_reply, subject, body}). "
        "Draft bodies: under 140 words, sign 'The QWELL team', end with one line telling Alex how to change what they get or opt out.")
    try:
        plan = claude_json(sysmsg, json.dumps(ctx, default=str), 3000)
    except Exception as e:
        return 500, {"error": str(e)}
    # ---- code-enforced guardrails, independent of what Claude said
    checks = []
    d = plan.get("draft")
    if d:
        purpose = d.get("purpose")
        st = prefs.get(purpose)
        if prefs.get("_do_not_contact"):
            checks.append("BLOCKED: Alex is on do-not-contact."); plan["draft"] = None
        elif purpose != "direct_reply" and st in ("paused", "opted_out"):
            checks.append(f"BLOCKED: {purpose} is {st}. Draft removed."); plan["draft"] = None
        else:
            checks.append(f"OK: {purpose} preference is {st or 'n/a (direct reply)'}.")
        if plan.get("draft") and "survey" in (d.get("body", "").lower()):
            checks.append("BLOCKED: draft mentioned the survey. Research stays out of the relationship record."); plan["draft"] = None
    opp = next((o for o in opp_list if o["opp_id"] == plan.get("opp_id")), None)
    if opp and plan.get("availability_minutes_per_week") and opp["minutes_needed"] > plan["availability_minutes_per_week"]:
        checks.append(f"WARNING: {opp['opp_id']} needs {opp['minutes_needed']} min but Alex has ~{plan['availability_minutes_per_week']} min/week.")
    plan["guardrail_checks"] = checks
    plan["prefs"] = prefs
    plan["now"] = clock.get("now")
    plan["opp"] = opp
    return 200, plan

RESOURCES = ("988 Suicide & Crisis Lifeline: call or text 988. "
             "The Trevor Project: 1-866-488-7386, or text START to 678-678.")

def api_inbound_check(body):
    """Runs on every incoming message BEFORE any agent or Claude call. Code only, no AI."""
    text = (body.get("text") or "").strip()
    if not text:
        return 400, {"error": "Paste a message first."}
    hit = CRISIS.search(text)
    if hit:
        return 200, {"route_to_person": True, "matched": hit.group(0),
                     "action": "Agent stopped. No draft written. Alert the ops lead and Executive Director now; "
                               "a person replies today. The agent never counsels.",
                     "resources": RESOURCES}
    return 200, {"route_to_person": False,
                 "action": "No crisis signal found by the keyword check. Normal handling: the agent may draft, a person still approves. "
                           "The keyword check is a floor, not a guarantee, so people still read every message."}

def api_approve_outbox(body):
    d = body.get("draft") or {}
    payload = {"to": ALEX_EMAIL, "channel": "email", "purpose": d.get("purpose"), "subject": d.get("subject", ""),
               "body": d.get("body", "")}
    if d.get("purpose") == "direct_reply":
        payload["related_id"] = d.get("related_id") or "AX-01"
    s, r = mock("POST", "/outbox", payload)
    out = {"outbox_status": s, "outbox": r}
    if body.get("opp_id") and s in (200, 201):
        out["assignment_status"], out["assignment"] = mock("POST", "/org/assignments",
            {"person_ref": "SU-ALEX", "opp_id": body["opp_id"], "note": "Offered by agent, approved by " + (body.get("approved_by") or "volunteer")})
    return 200, out

def api_outbox(_):
    return mock("GET", "/outbox")

# ---------------------------------------------------------------- Screen 3: digest
def norm_phone(p):
    return re.sub(r"\D", "", p or "")[-10:]

def api_digest(_):
    _, clock = mock("GET", "/clock")
    as_of = (clock.get("now") or "2026-12-13")[:10]
    s, act = mock("GET", "/org/activation?as_of=" + as_of)
    counts = act.get("counts", {})
    _, sus = mock("GET", "/org/signups")
    signups = sus if isinstance(sus, list) else sus.get("items", sus.get("signups", []))
    _, onb = mock("GET", "/org/onboarding/status?as_of=" + as_of)
    onb_items = onb if isinstance(onb, list) else onb.get("items", [])
    ex = []
    # duplicates: same phone, or same email ignoring case
    seen = {}
    for su in signups:
        for key in ("p:" + norm_phone(su.get("phone")), "e:" + (su.get("email") or "").lower()):
            if key in ("p:", "e:"):
                continue
            if key in seen and seen[key] != su["signup_id"]:
                ex.append({"who": f"{seen[key]} + {su['signup_id']}", "issue": "Same person signed up twice", "owner": "Ops lead",
                           "action": "Merge into one record; reply once."})
            seen.setdefault(key, su["signup_id"])
    dedup = {}
    for e in ex:
        dedup[e["who"]] = e
    ex = list(dedup.values())
    for su in signups:
        sid, st = su["signup_id"], su.get("status")
        if st == "paused":
            ex.append({"who": sid, "issue": "Paused: " + (su.get("notes") or "")[:120], "owner": "Nobody (hold)",
                       "action": "Send no asks until the date they gave."})
        elif st == "new" and not su.get("first_reply_on") and su.get("submitted_at", "")[:10] < as_of:
            ex.append({"who": sid, "issue": f"Never heard back (signed up {su.get('submitted_at','')[:10]})", "owner": "Ops lead",
                       "action": "Draft a first reply today."})
    stuck = []
    for o in onb_items:
        try:
            days = int(o.get("stuck_for_days") or 0)
        except (TypeError, ValueError):
            days = 0
        if days >= 12 and o.get("stuck_at") not in (None, "", "done"):
            stuck.append((days, o))
    for days, o in sorted(stuck, key=lambda x: -x[0])[:15]:
        ex.append({"who": o.get("person_ref"), "issue": f"Stuck at '{o.get('stuck_at')}' for {days} days: {o.get('stuck_note') or ''}",
                   "owner": "Ops lead", "action": "Nudge or finish the step."})
    # Claude classifies free text for routing (business -> CRO, accessibility, language, remote-only, crisis)
    routing = []
    try:
        brief = [{"id": su["signup_id"], "status": su.get("status"), "skills": su.get("skills_free_text"),
                  "availability": su.get("availability_free_text"), "interests": su.get("interests_free_text"),
                  "notes": su.get("notes")} for su in signups if su["signup_id"] != "SU-ALEX"]
        r = claude_json(
            "You triage nonprofit volunteer signups. Flag ONLY signups that need a different fit or a person: "
            "a business/sponsorship offer (owner: CRO), accessibility or accommodation request (owner: Ops lead), "
            "a non-English signup or one answered in the wrong language (owner: Ops lead, reply in their language), "
            "remote-only person offered in-person work (owner: Ops lead), complaint (owner: Executive Director), "
            "possible crisis (owner: a person NOW, include 988 and Trevor Project). "
            "JSON: {flags: [{who: signup id, issue: short, owner, action: short}]}. Base each flag only on the text given.",
            json.dumps(brief), 4000)
        routing = r.get("flags", [])
    except Exception as e:
        routing = [{"who": "-", "issue": "Claude triage unavailable: " + str(e)[:120], "owner": "-", "action": "-"}]
    items = act.get("items", [])
    days = [i["days_to_first_task"] for i in items if i.get("days_to_first_task") is not None]
    metrics = {"median_days_to_first_task": statistics.median(days) if days else None,
               "people_with_first_task": len(days),
               "leadership_min_per_10_signups_baseline": 150,
               "leadership_min_per_10_signups_with_tool_estimate": 30,
               "note": "Baseline is the pack's unverified planning estimate. 'With tool' assumes ~3 min of a person's review per signup (approve the reply and task). Measure this in January."}
    summary = ""
    try:
        summary = claude(VOICE + " Write a 3-sentence Monday digest intro for Executive Director Clayton Gibson. "
                         "Use ONLY the numbers given, exactly. Say where his decision is needed.",
                         json.dumps({"as_of": as_of, "counts": counts, "exceptions": len(ex) + len(routing),
                                     "needs_director_or_cro": [x for x in routing if "CRO" in x.get("owner", "") or "Director" in x.get("owner", "")]}), 300)
    except Exception as e:
        summary = "(summary unavailable: " + str(e)[:100] + ")"
    return 200, {"as_of": as_of, "counts": counts, "counts_source": f"GET /org/activation?as_of={as_of} (copied by code, not by Claude)",
                 "rule": act.get("rule"), "summary": summary, "exceptions": ex, "routing": routing, "metrics": metrics}

# ---------------------------------------------------------------- web server
ROUTES = {("POST", "/api/extract"): api_extract, ("POST", "/api/approve"): api_approve,
          ("GET", "/api/gifts"): api_gifts, ("POST", "/api/gifts/reset"): api_reset_gifts,
          ("GET", "/api/clock"): api_clock, ("POST", "/api/clock/advance"): api_advance,
          ("POST", "/api/clock/reset"): api_reset_clock, ("POST", "/api/alex/agent"): api_alex_agent,
          ("POST", "/api/outbox/approve"): api_approve_outbox, ("POST", "/api/inbound/check"): api_inbound_check, ("GET", "/api/outbox"): api_outbox,
          ("GET", "/api/digest"): api_digest}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def send(self, code, obj, ctype="application/json"):
        b = obj.encode() if isinstance(obj, str) else json.dumps(obj, default=str).encode()
        self.send_response(code); self.send_header("content-type", ctype); self.send_header("content-length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def handle_any(self, method):
        path = self.path.split("?")[0]
        if method == "GET" and path in ("/", "/index.html"):
            return self.send(200, (HERE / "index.html").read_text(), "text/html; charset=utf-8")
        if method == "GET" and path == "/export/gifts.csv":
            return self.send(200, GIFTS_CSV.read_text() if GIFTS_CSV.exists() else ",".join(GIFT_FIELDS) + "\n", "text/csv")
        fn = ROUTES.get((method, path))
        if not fn:
            return self.send(404, {"error": "not found"})
        body = {}
        if method == "POST":
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        try:
            code, out = fn(body)
        except Exception as e:
            code, out = 500, {"error": str(e)}
        self.send(code, out)
    def do_GET(self):
        self.handle_any("GET")
    def do_POST(self):
        self.handle_any("POST")

if __name__ == "__main__":
    print(f"QWELL desk on http://127.0.0.1:{PORT}  (mock API {MOCK}, model {MODEL}, key {'found' if has_key() else 'MISSING - add to .env'})")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
