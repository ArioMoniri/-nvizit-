import os

"""Persona driver (r26, r27). SIM_PERSONAS picks the persona module, SIM_ROUND the session tag. Usage: python3 drive.py PERSONA_ID  (writes r26/<id>.log.json).
Differences from r25: a story screen is handled wherever it comes (RB-22 prompt 2 reopens the story);
the follow prompt n is answered from the persona's ``follow`` map; a timeline of screens, red-flag items
and follow prompts is kept; the follow prompt's speaker is read once per prompt (no TTS call); a failed
call is never resent (the state is read again instead)."""
import base64, json, os, re, subprocess, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PERSONAS = __import__(os.environ.get("SIM_PERSONAS", "personas27")).PERSONAS

SIMCTL = os.path.join(HERE, "simctl")
OUT = os.environ.get("SIM_OUT", os.path.join(HERE, "out"))


def fold(t):
    t = (t or "").lower().replace("ı", "i").replace("İ", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def sim(*args):
    p = subprocess.run([SIMCTL, *args], capture_output=True, text=True, timeout=1000)
    out = p.stdout.strip()
    try:
        return json.loads(out.splitlines()[-1] if out else "null")
    except (ValueError, IndexError):
        return None


def main(pid):
    P = PERSONAS[pid]
    name = pid + "-" + os.environ.get("SIM_ROUND", "r27")
    log = {"persona": pid, "dept": P["dept"], "steps": [], "timeline": [], "voices": {}}

    def rec(kind, sent, res):
        log["steps"].append({"kind": kind, "sent": sent, "res": res})
        json.dump(log, open(f"{OUT}/{pid}.log.json", "w"), ensure_ascii=False, indent=1)

    def call(kind, sent, *args):
        r = sim(*args)
        if r is None:  # never resend: read the state again
            time.sleep(4)
            v = sim("view", name)
            r = {"harness_note": "call output lost; state re-read", "now": v}
        rec(kind, sent, r)
        return r

    def mark(now):
        s = (now or {}).get("screen")
        q = (now or {}).get("question") or {}
        nar = (now or {}).get("narrative") or {}
        fp = nar.get("follow_prompt")
        ev = {"screen": s}
        if s == "narrative":
            ev["follow"] = fp and fp.get("n")
        elif q:
            ev.update(item=q.get("item_id"), rf=bool(q.get("red_flag")), told=bool(q.get("told_check")))
        log["timeline"].append(ev)
        if fp and str(fp.get("n")) not in log["voices"]:
            log["voices"][str(fp["n"])] = {
                "text": fp.get("text_tr"),
                "voice": sim("voice", name, fp.get("text_tr")),
            }

    story = list(P["story"])
    follows = dict(P.get("follow", {}))

    def narrative(now):
        guard = 0
        while (now or {}).get("screen") == "narrative" and guard < 6:
            guard += 1
            fp = (now.get("narrative") or {}).get("follow_prompt")
            n = fp and fp.get("n")
            if n and n in follows:
                text = follows.pop(n)
                r = call("follow%d" % n, text, "say", name, text)
            elif story:
                text = story.pop(0)
                r = call("story", text, "say", name, text)
            else:
                r = call("done", None, "done", name)
                now = r.get("now") if "harness_note" in r else r
                mark(now)
                continue
            now = r.get("now") or now
            mark(now)
            if (
                fp is None
                and not story
                and (now or {}).get("screen") == "narrative"
                and not (now.get("narrative") or {}).get("follow_prompt")
            ):
                r = call("done", None, "done", name)
                now = r.get("now") if "harness_note" in r else r
                mark(now)
        return now

    st = call("start", None, "start", name, P["dept"])
    now = st
    mark(now)
    now = narrative(now)
    seen, calls, qn = {}, 0, 0
    while calls < 50:
        calls += 1
        screen = (now or {}).get("screen")
        if screen == "narrative":
            now = narrative(now)
            continue
        if screen in ("question", "red_core") and now.get("question"):
            q = now["question"]
            key = q.get("item_id")
            seen[key] = seen.get(key, 0) + 1
            qn += 1
            hay = fold(
                " ".join(
                    [
                        q.get("text") or "",
                        (q.get("told_check") or {}).get("confirm_tr") or "",
                        " ".join(q.get("options") or []),
                    ]
                )
            )
            ans = P["answer"](key, hay, q, seen[key], qn, screen)
            if seen[key] >= 4:
                ans = "bilmiyorum"
            if seen[key] >= 6:
                rec("abort", "loop on " + key, now)
                break
            r = call("answer", ans, "say", name, ans)
            now = r.get("now") or now
            mark(now)
        elif screen == "confirm":
            r = call("confirm", "all", "confirm", name)
            now = r.get("now") if "harness_note" in r else r
            if (now or {}).get("screen") == "confirm":
                r = call("confirm_again", "all", "confirm", name)
                now = r.get("now") if "harness_note" in r else r
            mark(now)
        elif screen == "red_core":
            r = call("view", None, "view", name)
            if not r.get("question"):
                break
            now = r
        else:
            break
    rec("summary", None, sim("summary", name))
    rec("pq", None, sim("pq", name))


if __name__ == "__main__":
    main(sys.argv[1])
