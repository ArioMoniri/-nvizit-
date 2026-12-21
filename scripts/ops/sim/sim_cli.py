"""Drive the booth flow like apps/patient-web does. Usage (inside the api container):
  sim_cli.py start NAME DEPT        new session (typed, tr), consents, department
  sim_cli.py say NAME B64TEXT       patient speaks/types (narrative turn, or answer to the current question)
  sim_cli.py done NAME              "that's all" for the narrative
  sim_cli.py confirm NAME [B64JSON] end check: confirm all, or {"reject":[fact_id..],"edit":{fact_id:text}}
  sim_cli.py view NAME              current state
  sim_cli.py wait NAME SECONDS      poll until the AI wait ends (or timeout)
  sim_cli.py summary NAME           summary + triage as the patient sees it, plus the staff view
  sim_cli.py staff NAME             the staff view only (staff-summary handoff, "Doktor dikkatine" lines,
                                    story red flags and the story_red_flag_alerted staff pre-alerts)
Sim review r16 (m1, M11): every story turn reports the staff side too (``staff``): the story red flags the
staff view shows and the ``story_red_flag_alerted`` pre-alerts (ops safety view), with
``harness_assert`` set when a story red flag is in the staff view without its pre-alert. The patient
screen alone (red=null until the check) never shows the staff alert.
"""

import base64, datetime, json, sys, time, urllib.request, urllib.error, os, hashlib

BASE = "http://127.0.0.1:%s/api/v1" % os.environ.get("SIM_PORT", "8765")
ROOT_BASE = "http://127.0.0.1:%s" % os.environ.get("SIM_PORT", "8765")
TOKEN = open("/tmp/sim/token").read().strip()


def call(method, path, body=None, cookie=None, staff=False):
    url = (BASE if not path.startswith("/api") else ROOT_BASE) + path
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("content-type", "application/json")
    if staff:
        req.add_header("authorization", "Bearer " + TOKEN)
    if cookie:
        req.add_header("cookie", "__Host-onvizit_booth=" + cookie)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw, headers, code = r.read(), r.headers, r.status
    except urllib.error.HTTPError as e:
        raw, headers, code = e.read(), e.headers, e.code
    try:
        payload = json.loads(raw or b"null")
    except ValueError:
        payload = raw.decode(errors="replace")
    return code, payload, headers


def path_of(name):
    return f"/tmp/sim/{name}.json"


def load(name):
    return json.load(open(path_of(name)))


def save(name, d):
    json.dump(d, open(path_of(name), "w"))


def ts():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def view(state):
    if not isinstance(state, dict) or "screen" not in state:
        return {"error": state}
    q = state.get("question") or None
    out = {
        "screen": state["screen"],
        "ai": state.get("ai"),
        "progress": state.get("progress"),
    }
    if q:
        out["question"] = {
            "item_id": q.get("item_id"),
            "kind": q.get("kind"),
            "text": q.get("text_tr"),
            "options": [o.get("text_tr") for o in q.get("options") or []],
            "red_flag": q.get("red_flag"),
        }
        out["question"]["clip"] = bool(q.get("clip_url"))
        for k in ("speaker", "why_section", "voice", "said_by"):
            if q.get(k) is not None:
                out["question"][k] = q.get(k)
        if q.get("told") is not None and q.get("confirm_tr"):
            # a told-check: the booth shows confirm_tr ("Anlattığınıza göre … doğru mu?"), not text_tr
            out["question"]["told_check"] = {"confirm_tr": q.get("confirm_tr"), "told": q.get("told")}
    if state.get("red_core"):
        out["red_core"] = state["red_core"]
    for k in ("answerer", "presentation", "follow_prompt", "dialogue", "utterance"):
        if state.get(k):
            out[k] = state[k]
    if q:
        for k in ("decoration", "audience", "wording"):
            if q.get(k):
                out["question"][k] = q[k]
    n = state.get("narrative")
    if state.get("deferred"):
        out["already_told_pending_check"] = state["deferred"]
    if n and state["screen"] == "narrative":
        out["narrative"] = {
            k: n.get(k)
            for k in (
                "open",
                "turns",
                "max_turns",
                "queued",
                "closed_reason",
                "follow_prompt",
                "prompt_tr",
                "follow",
            )
        }
        out["narrative"]["covered"] = [c.get("label_tr") for c in n.get("covered") or []]
    if state.get("pending_confirmations") and state["screen"] == "confirm":
        out["to_check"] = [
            {"fact_id": f["fact_id"], "label": f.get("label_tr"), "value": f.get("value_tr")}
            for f in state["pending_confirmations"]
        ]
    if state.get("red"):
        out["red"] = {
            "patient_text": state["red"].get("text"),
            "staff_text": state["red"].get("staff_text_tr"),
            "staff_handoff": state["red"].get("staff_handoff"),
        }
    if state.get("edit_results"):
        out["edit_results"] = state["edit_results"]
    return out


def state_of(s):
    code, st, _ = call("GET", f"/sessions/{s['sid']}/state", cookie=s["cookie"])
    return st


#: The patient-web guide's fixed "why" line (apps/patient-web/src/i18n/tr.ts booth2.guide.why), shown when
#: the question has no signed ``why_tr``.
APP_WHY_TR = (
    "Haklısınız, ilgisiz görünebilir. Bazı önemli soruları herkese soruyoruz, böylece gözden bir "
    "şey kaçmasın. Kısaca cevaplarsanız hemen devam ederiz."
)


try:
    from onvizit_protocols.dialogue import LINES_TR as SIDE_LINES
except Exception:  # older image
    SIDE_LINES = {"side_return": "Şimdi sorumuza dönelim.", "restate_ack": "?"}


def ops_token():
    """The ops-role internal token of this container (``ONVIZIT_INTERNAL_TOKENS`` metrics=...), never
    printed; None when not configured."""
    for pair in os.environ.get("ONVIZIT_INTERNAL_TOKENS", "").split(","):
        caller, _, token = pair.strip().partition("=")
        if caller == "metrics" and token:
            return token
    return None


def story_alerts(s):
    """The ``story_red_flag_alerted`` staff pre-alerts of this session (ops safety view, last day)."""
    token = ops_token()
    if token is None:
        return {"error": "no ops token in this container"}
    req = urllib.request.Request(ROOT_BASE + "/internal/ops/safety", method="GET")
    req.add_header("x-internal-token", token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = json.loads(r.read() or b"null")
    except (urllib.error.URLError, ValueError) as e:
        return {"error": str(e)[:200]}
    return [
        {
            "item_id": f.get("item_id"),
            "item_ids": f.get("item_ids") or [f.get("item_id")],
            "rule_id": f.get("rule_id"),
            "text": f.get("text_tr"),
            "at": f.get("at"),
        }
        for f in (body or {}).get("story_red_flags_today") or []
        if f.get("session_id") == s["sid"]
    ]


def staff_view(s):
    """What staff see for the session: triage, the handoff's story red flags, every prompt line (the
    "Doktor dikkatine" lines listed on their own), told facts, the RED core and the story brief."""
    code, summ, _ = call("GET", f"/sessions/{s['sid']}/staff-summary", staff=True)
    if code != 200 or not isinstance(summ, dict):
        return {"error": code, "body": summ}
    h = summ.get("handoff") or {}
    prompts = [p.get("text_tr") for p in h.get("prompts") or [] if p.get("text_tr")]
    return {
        "triage": summ.get("triage"),
        "level": h.get("level"),
        "trigger": h.get("trigger"),
        "story_red_flags": [
            {k: r.get(k) for k in ("item_id", "label_tr", "quote_tr", "episode_tr") if r.get(k)}
            for r in h.get("story_red_flags") or []
        ],
        "priority": h.get("priority"),
        "doktor_dikkatine": [p for p in prompts if p.startswith("Doktor dikkatine")],
        "prompts": prompts,
        "told_unconfirmed": [(t.get("label_tr"), t.get("value_tr")) for t in h.get("told") or []],
        "conflicts": h.get("conflicts"),
        "core_status": h.get("core_status"),
        "story_text_tr": summ.get("story_text_tr"),
    }


def staff_check(s, st):
    """m1: after a story turn, the staff side; ``harness_assert`` when the staff view shows a story red
    flag (not yet RED) that has no ``story_red_flag_alerted`` pre-alert."""
    view_ = staff_view(s)
    alerts = story_alerts(s)
    out = {
        "story_red_flag_alerted": alerts,
        "story_red_flags": view_.get("story_red_flags"),
        "priority": view_.get("priority"),
    }
    # r23 m7: a rule-level pre-alert is one event naming every told input of its rule (``item_ids``).
    alerted = (
        {i for a in alerts for i in (a.get("item_ids") or [a["item_id"]]) if i}
        if isinstance(alerts, list)
        else None
    )
    red = isinstance(st, dict) and st.get("red")
    told = {r.get("item_id") for r in view_.get("story_red_flags") or []}
    if alerted is not None and not red:
        missing = sorted(i for i in told - alerted if i)
        if missing:
            # (a stroke alert from the words alone, with no told fact, has no pre-alert event by design)
            out["harness_assert"] = (
                "FAIL: story red flag(s) in the staff view without story_red_flag_alerted: %s" % missing
            )
        elif alerted:
            out["harness_assert"] = "ok: story_red_flag_alerted for %s" % sorted(alerted)
    return out


def answer(s, item_id, value, text, premise=False):
    body = {"item_id": item_id, "value": value, "mode": "typed", "client_ts": ts(), "text": text}
    # like apps/patient-web ChatScreen: replies to this question that were not taken go as earlier_text
    earlier = (s.get("earlier") or {}).get(item_id)
    if earlier:
        body["earlier_text"] = "\n".join(earlier)
    if premise:
        body["premise"] = True
    code, st, _ = call("POST", f"/sessions/{s['sid']}/answers", body, cookie=s["cookie"])
    return code, st


def main():
    cmd, name = sys.argv[1], sys.argv[2]
    os.makedirs("/tmp/sim", exist_ok=True)
    if cmd == "start":
        dept = sys.argv[3]
        # r25: no GPU spend: the harness no longer warms the AI lane (POST /booth/warm)
        code, body, headers = call(
            "POST",
            "/booth/sessions",
            {
                "first_name": "Simülasyon",
                "last_name": "Hasta",
                "protocol_no": "SIM-" + name[:20],
                "language": "tr",
                "booked_department": dept,
                "mode": "typed",
            },
            staff=True,
        )
        if code != 201:
            print(json.dumps({"error": code, "body": body}, ensure_ascii=False))
            return
        cookie = None
        for k, v in headers.items():
            if k.lower() == "set-cookie" and "__Host-onvizit_booth=" in v:
                cookie = v.split("__Host-onvizit_booth=")[1].split(";")[0]
        s = {"sid": body["session_id"], "cookie": cookie, "log": []}
        h = hashlib.sha256(b"sim").hexdigest()
        scopes = ["health_data_processing", "ai_processing_cross_border"]
        code, st, _ = call(
            "POST",
            f"/sessions/{s['sid']}/consent",
            {"terms_version": "v1", "scopes": scopes, "text_sha256": {x: h for x in scopes}},
            cookie=cookie,
        )
        if isinstance(st, dict) and st.get("screen") == "department":
            code, st, _ = call("POST", f"/sessions/{s['sid']}/department", {"code": dept}, cookie=cookie)
        save(name, s)
        print(json.dumps(view(st), ensure_ascii=False))
        return
    s = load(name)
    if cmd == "raw":
        st = state_of(s)
        print(
            json.dumps(
                {
                    k: st.get(k)
                    for k in ("screen", "narrative", "deferred", "pending_confirmations", "question")
                },
                ensure_ascii=False,
            )
        )
        return
    if cmd == "view":
        print(json.dumps(view(state_of(s)), ensure_ascii=False))
        return
    if cmd == "wait":
        end = time.time() + float(sys.argv[3])
        while True:
            st = state_of(s)
            ai = (st or {}).get("ai") or {}
            if ai.get("state") != "warming" or time.time() > end:
                break
            time.sleep(5)
        print(json.dumps(view(st), ensure_ascii=False))
        return
    if cmd == "done":
        code, st, _ = call(
            "POST",
            f"/sessions/{s['sid']}/narrative",
            {"text": None, "source": "typed", "done": True},
            cookie=s["cookie"],
        )
        print(json.dumps(view(st), ensure_ascii=False))
        return
    if cmd == "answerer":
        code, st, _ = call(
            "POST",
            f"/sessions/{s['sid']}/answerer",
            {"answerer": sys.argv[3], "reason": sys.argv[4] if len(sys.argv) > 4 else "start"},
            cookie=s["cookie"],
        )
        print(json.dumps(view(st) if code < 400 else {"error": code, "body": st}, ensure_ascii=False))
        return
    if cmd == "pq":
        # r25: the side questions and the closing answer as the pre-visit record keeps them
        # (_onvizit.side_replies, _onvizit.patient_questions), from the sim-only route
        req = urllib.request.Request(ROOT_BASE + "/sim/pq/" + s["sid"], method="GET")
        req.add_header("x-sim-token", TOKEN)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print(r.read().decode())
                return
        except urllib.error.HTTPError as e:
            print(json.dumps({"error": e.code, "body": e.read().decode()[:300]}))
            return
    if cmd == "ai":
        req = urllib.request.Request(ROOT_BASE + "/sim/ai", method="GET")
        req.add_header("x-sim-token", TOKEN)
        with urllib.request.urlopen(req, timeout=60) as r:
            print(r.read().decode())
            return
    if cmd == "voice":
        # r26: who would speak a line (sim-only route; no TTS call, no GPU)
        from urllib.parse import quote

        text = base64.b64decode(sys.argv[3]).decode()
        req = urllib.request.Request(
            ROOT_BASE + "/sim/voice/" + s["sid"] + "?text=" + quote(text), method="GET"
        )
        req.add_header("x-sim-token", TOKEN)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print(r.read().decode())
                return
        except urllib.error.HTTPError as e:
            print(json.dumps({"error": e.code, "body": e.read().decode()[:300]}))
            return
    if cmd == "staff":
        print(
            json.dumps(
                {"staff": staff_view(s), "story_red_flag_alerted": story_alerts(s)}, ensure_ascii=False
            )
        )
        return
    if cmd == "summary":
        # r16 (M11, m12): the staff view for every session, GREEN/YELLOW too; on the RED screen the
        # patient summary is invalid_screen by design and the staff handoff is what counts.
        code, summ, _ = call("GET", f"/sessions/{s['sid']}/summary", cookie=s["cookie"])
        print(
            json.dumps(
                {"patient": summ, "staff": staff_view(s), "story_red_flag_alerted": story_alerts(s)},
                ensure_ascii=False,
            )
        )
        return
    if cmd == "confirm":
        st = state_of(s)
        spec = json.loads(base64.b64decode(sys.argv[3]).decode()) if len(sys.argv) > 3 else {}
        decisions = []
        for f in st.get("pending_confirmations") or []:
            fid = f["fact_id"]
            if fid in spec.get("reject", []):
                decisions.append({"fact_id": fid, "decision": "reject"})
            elif fid in (spec.get("edit") or {}):
                decisions.append({"fact_id": fid, "decision": "edit", "value": {"text": spec["edit"][fid]}})
            else:
                decisions.append({"fact_id": fid, "decision": "confirm"})
        code, st, _ = call(
            "POST", f"/sessions/{s['sid']}/confirmations", {"decisions": decisions}, cookie=s["cookie"]
        )
        out = view(st)
        if code >= 400:
            out = {"error": code, "body": st}
        print(json.dumps(out, ensure_ascii=False))
        return
    if cmd == "say":
        text = base64.b64decode(sys.argv[3]).decode()
        st = state_of(s)
        screen = st.get("screen")
        result = {}
        if screen == "narrative":
            code, st, _ = call(
                "POST",
                f"/sessions/{s['sid']}/narrative",
                {"text": text, "source": "typed", "done": False},
                cookie=s["cookie"],
            )
            result["booth_heard"] = "narrative turn"
            result["staff"] = staff_check(s, st)
        elif screen in ("question", "red_core") and st.get("question"):
            # the RED core asks its questions on the same question card (POST /answers)
            q = st["question"]
            item = q["item_id"]
            code, interp, _ = call(
                "POST", f"/sessions/{s['sid']}/answers/{item}/interpret", {"text": text}, cookie=s["cookie"]
            )
            if item.startswith("pc-") and (code >= 400 or not isinstance(interp, dict)):
                t = text.lower()
                yn = (
                    "no"
                    if any(w in t for w in ("hayır", "hayir", "var ", " var", "ağrıyor", "agriyo"))
                    else ("yes" if any(w in t for w in ("evet", "yok", "geçti", "gecti")) else None)
                )
                interp = {
                    "intent": None,
                    "source": "harness",
                    "yes_no": yn,
                    "candidates": [],
                    "note": "interpret %s on the premise check; harness read the tap as %s" % (code, yn),
                }
            result["interpret"] = (
                {
                    k: interp.get(k)
                    for k in (
                        "intent",
                        "source",
                        "display",
                        "yes_no",
                        "abstain",
                        "premise",
                        "side",
                        "correction",
                        "told_check",
                        "note",
                    )
                    if interp.get(k) is not None
                }
                if isinstance(interp, dict)
                else interp
            )
            cands = (interp or {}).get("candidates") or [] if isinstance(interp, dict) else []
            result["interpret"]["candidates"] = [
                {"label": c.get("label"), "confidence": c.get("confidence"), "related": c.get("related")}
                for c in cands
            ]
            value = None
            premise = False
            if (
                isinstance(interp, dict)
                and interp.get("intent") == "premise_denied"
                and interp.get("premise")
            ):
                # the booth apologises and posts the correction (premise: true); the server decides
                p = interp["premise"]
                premise = True
                value = None
                result["booth_does"] = "apologises for the wrong premise ('Özür dilerim…'); %s%s" % (
                    "passes the question over as not applicable" if p.get("skip") else "asks it again",
                    ("; noted: " + ", ".join(p.get("noted") or [])) if p.get("noted") else "",
                )
            elif isinstance(interp, dict) and interp.get("intent") == "why_asked" and len(cands) == 1:
                c = cands[0]
                value = c.get("code") if c.get("code") is not None else c.get("value")
                if q.get("kind") == "yes_no":
                    value = interp.get("yes_no") or value
                result["booth_does"] = (
                    "explains why it asks: '%s', then 'Yani %s, doğru mu?' (simulated 'Evet, doğru')"
                    % ((q.get("why_tr") or "").strip() or APP_WHY_TR, c.get("label"))
                )
            elif (
                isinstance(interp, dict)
                and interp.get("intent") == "why_asked"
                and q.get("why_section")
                and not (q.get("why_tr") or "").strip()
            ):
                result["booth_does"] = (
                    "explains why it asks (signed section %s): '%s', then shows the question again"
                    % (q["why_section"], SIDE_LINES.get("why_" + q["why_section"], "?"))
                )
            elif isinstance(interp, dict) and interp.get("intent") == "why_asked":
                # like apps/patient-web guideReply("why"): the signed why_tr, else the app's fixed line,
                # then the question again
                why = (q.get("why_tr") or "").strip()
                result["booth_does"] = "explains why it asks (%s): '%s', then shows the question again" % (
                    "signed why_tr" if why else "no signed why_tr: the app's fixed line",
                    why or APP_WHY_TR,
                )
            elif isinstance(interp, dict) and interp.get("intent") == "side_question" and len(cands) == 1:
                # r26 (#226 D4, useConversation side): Vela's line, then the answer said beside it read
                # back ("Yani …, doğru mu?"), simulated "Evet"
                side = interp.get("side") or {}
                c = cands[0]
                line = side.get("text") or SIDE_LINES.get(
                    side.get("phrase_id"), "<phrase %s>" % side.get("phrase_id")
                )
                value = c.get("code") if c.get("code") is not None else c.get("value")
                if q.get("kind") == "yes_no":
                    value = c.get("code") or c.get("value") or interp.get("yes_no")
                result["booth_does"] = (
                    "side_question reply [%s/%s/%s speaker=%s]: '%s', then 'Yani %s, doğru mu?' (simulated yes)"
                    % (
                        side.get("topic"),
                        side.get("phrase_id"),
                        side.get("source"),
                        side.get("speaker"),
                        line,
                        c.get("label"),
                    )
                )
            elif isinstance(interp, dict) and interp.get("intent") in (
                "side_question",
                "off_topic",
                "restated",
            ):
                # r25: owner decisions 98/99/103: Vela says the side line (signed phrase_id or a checked
                # model variation), then "Şimdi sorumuza dönelim." and the same question
                side = interp.get("side") or {}
                line = side.get("text") or SIDE_LINES.get(
                    side.get("phrase_id"), "<phrase %s>" % side.get("phrase_id")
                )
                if interp["intent"] == "restated" and not side:
                    line = SIDE_LINES["restate_ack"]
                result["booth_does"] = (
                    "%s reply [%s/%s/%s speaker=%s]: '%s' then '%s' and the same question"
                    % (
                        interp["intent"],
                        side.get("topic"),
                        side.get("phrase_id"),
                        side.get("source"),
                        side.get("speaker"),
                        line,
                        SIDE_LINES["side_return"],
                    )
                )
            elif isinstance(interp, dict) and interp.get("intent"):
                result["booth_does"] = "re-asks the question (intent: %s)" % interp["intent"]
            elif isinstance(interp, dict) and interp.get("abstain"):
                result["booth_does"] = "reader abstained (%s); asks again" % interp["abstain"]
            elif (
                q.get("told") is not None
                and q.get("confirm_tr")
                and s.get("told_declined") != item
                and q.get("kind") != "yes_no"
                and interp.get("yes_no") in ("yes", "no")
                and not cands
            ):
                # told-check (pack r10 F7, like apps/patient-web answer.ts toldConfirm): "Evet" answers
                # with the told value; "Hayır" asks the question itself (text_tr) next.
                if interp["yes_no"] == "yes":
                    value = q["told"].get("value")
                    result["booth_does"] = "told-check 'Evet': records the told value (%s)" % q["told"].get(
                        "value_tr"
                    )
                else:
                    s["told_declined"] = item
                    save(name, s)
                    result["booth_does"] = "told-check 'Hayır': now asks the question itself: %s" % q.get(
                        "text_tr"
                    )
            elif q.get("kind") == "yes_no" and interp.get("yes_no") in ("yes", "no", "unknown"):
                value = interp["yes_no"]
            elif cands:
                c = cands[0]
                value = c.get("code") if c.get("code") is not None else c.get("value")
                if q.get("kind") == "multi_choice":
                    value = [c.get("code") for c in cands if c.get("code")] or [value]
                if c.get("confidence") != "confident" or len(cands) > 1:
                    rb = interp.get("readback") if isinstance(interp, dict) else None
                    result["booth_confirmed_with_patient"] = "Yani: %s, doğru mu? (simulated yes)" % (
                        rb or ", ".join(x.get("label") or "" for x in cands)
                        if q.get("kind") == "multi_choice"
                        else c.get("label")
                    )
            elif q.get("kind") == "free_text":
                value = text
            else:
                result["booth_does"] = "did not understand; asks again"
            if value is None and not premise:
                s.setdefault("earlier", {}).setdefault(item, []).append(text)
                bd = result.get("booth_does") or ""
                if bd.startswith("did not understand") or bd.startswith("reader abstained"):
                    # r26 (#226 U1, model.ts guideReply unclear): from the second unread reply in a row the
                    # answer buttons are offered (not for free text)
                    u = s.get("unread") or {}
                    n = (u.get("n", 0) + 1) if u.get("item") == item else 1
                    s["unread"] = {"item": item, "n": n}
                    if n >= 2 and q.get("kind") != "free_text":
                        result["offer_buttons"] = n
                        result["booth_does"] = bd + "; answer buttons offered (unread %d)" % n
            else:
                s["unread"] = None
            if value is not None or premise:
                code, st2 = answer(s, item, value, text, premise=premise)
                if code >= 400:
                    result["answer_error"] = {"code": code, "body": st2}
                else:
                    st = st2
                    result["recorded"] = (
                        {"item_id": item, "value": value}
                        if not premise
                        else {"item_id": item, "premise": True}
                    )
        elif screen == "red_core":
            result["booth_does"] = "RED core: no question open (staff on the way)"
        elif screen == "confirm":
            result["booth_does"] = (
                "this is the end check: use `confirm` (all) or reject/edit specific fact ids"
            )
        else:
            result["booth_does"] = f"screen {screen}: nothing to say here"
        s["log"].append({"screen": screen, "text": text, "result": result})
        save(name, s)
        result["now"] = view(st)
        print(json.dumps(result, ensure_ascii=False))
        return
    print("unknown command")


main()
