import json, sys

d = json.load(open(sys.argv[1]))
print("##", d["persona"], d["dept"])
print(
    "TIMELINE",
    " > ".join(
        (
            ("N%s" % (e.get("follow") or ""))
            if e["screen"] == "narrative"
            else (
                e.get("item", e["screen"]) + ("*RF" if e.get("rf") else "") + ("(t)" if e.get("told") else "")
            )
        )
        for e in d["timeline"]
    ),
)
for k, v in d.get("voices", {}).items():
    print("VOICE", k, v["voice"].get("speaker"), "clip" if v["voice"].get("clip") else "live")
prev = None
for s in d["steps"]:
    r = s["res"] or {}
    if s["kind"] in ("summary", "pq"):
        continue
    now = r.get("now") or r
    q = (now or {}).get("question") or {}
    it = r.get("interpret") or {}
    line = f"[{s['kind']}] {s['sent']!r}"
    if r.get("booth_does"):
        line += " | DOES " + r["booth_does"][:230]
    if r.get("booth_confirmed_with_patient"):
        line += " | CHK " + r["booth_confirmed_with_patient"]
    if r.get("recorded"):
        line += " | REC " + json.dumps(r["recorded"], ensure_ascii=False)
    if it.get("intent"):
        line += " | intent=" + str(it.get("intent"))
    if it.get("abstain"):
        line += " | abstain=" + str(it.get("abstain"))
    st = r.get("staff") or {}
    if st.get("story_red_flag_alerted"):
        line += " | ALERT " + json.dumps(
            [a.get("item_ids") for a in st["story_red_flag_alerted"]]
            if isinstance(st["story_red_flag_alerted"], list)
            else st["story_red_flag_alerted"]
        )
    if st.get("harness_assert"):
        line += " | " + st["harness_assert"]
    print(line)
    n = (now or {}).get("narrative") or {}
    if (now or {}).get("screen") == "narrative":
        print(
            "     -> N",
            "fp=%s" % ((n.get("follow_prompt") or {}).get("n")),
            "covered=",
            n.get("covered"),
            "closed=",
            n.get("closed_reason"),
        )
    elif q:
        tc = (q.get("told_check") or {}).get("confirm_tr")
        print(
            "     ->",
            now.get("screen"),
            q.get("item_id"),
            "RF" if q.get("red_flag") else "",
            "spk=%s" % q.get("speaker"),
            tc or q.get("text"),
        )
    elif now and now.get("screen"):
        print("     ->", now.get("screen"))
    if (now or {}).get("to_check"):
        print(
            "     TO_CHECK",
            json.dumps([(t["label"], t["value"]) for t in now["to_check"]], ensure_ascii=False)[:900],
        )
    if (now or {}).get("red"):
        print("     RED", (now["red"].get("patient_text") or "")[:200])
summ = [s for s in d["steps"] if s["kind"] == "summary"]
if summ and summ[0]["res"]:
    S = summ[0]["res"]
    st = S.get("staff") or {}
    print("TRIAGE", json.dumps(st.get("triage"), ensure_ascii=False)[:400])
    print("TRIGGER", st.get("trigger"), "PRIORITY", st.get("priority"))
    print("STORY_RF", json.dumps(st.get("story_red_flags"), ensure_ascii=False)[:500])
    print("DD", json.dumps(st.get("doktor_dikkatine"), ensure_ascii=False)[:600])
    print("TOLD", json.dumps(st.get("told_unconfirmed"), ensure_ascii=False)[:600])
    print("STORY", (st.get("story_text_tr") or "")[:1500])
    print("ALERTS", json.dumps(S.get("story_red_flag_alerted"), ensure_ascii=False)[:400])
pq = [s for s in d["steps"] if s["kind"] == "pq"]
if pq and pq[0]["res"]:
    print("PQ", json.dumps(pq[0]["res"], ensure_ascii=False)[:1200])
