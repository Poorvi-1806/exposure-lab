"""Evaluate the AI Copilot on 40 hand-written questions (30 on-topic, 10 off-topic).

    cd backend
    python -m ml.eval_copilot                # uses GEMINI_API_KEY / GROQ_API_KEY if set, else templates

Measures (on a fixed sample scan of real catalogue breaches, demo mode):
  * topic accuracy: answers on-topic questions and refuses off-topic ones
  * citation rate: on-topic answers that cite at least one real source
  * privacy: no email / phone / Aadhaar / PAN from the question reaches the AI prompt
  * average response time
The questions are written by the project team (not a public benchmark), so treat the result as a
sanity check of behaviour, not a general accuracy figure.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from app import config, copilot, llm, risk, sources

ART = Path(__file__).resolve().parent / "artifacts"

ON = [  # (question, fact ids that would make a relevant answer; "B" = any of the user's breaches, "T" = any attack)
    ("What can someone do with my phone number?", {"s-scamcalls", "s-simswap", "g-tafcop", "g-dnd", "B"}),
    ("Should I change my passwords?", {"g-reuse", "s-takeover", "B"}),
    ("How do I report a scam call?", {"g-chakshu", "s-scamcalls", "g-1930"}),
    ("Is my email address leaked?", {"B", "S1", "s-phishing"}),
    ("What does my risk score mean?", {"g-score", "S1"}),
    ("How do I stop spam calls?", {"g-dnd", "s-scamcalls"}),
    ("Someone asked for my OTP on a call, what should I do?", {"g-otp"}),
    ("How can I check SIM cards in my name?", {"g-tafcop", "s-simswap"}),
    ("How do I lock my Aadhaar biometrics?", {"g-aadhaar"}),
    ("Can I ask a company to delete my data?", {"g-dpdp"}),
    ("What is two-step login and should I turn it on?", {"g-2fa", "s-takeover"}),
    ("I lost money to a UPI fraud, who do I call?", {"g-1930"}),
    ("Is it safe to open links in SMS from my bank?", {"g-links", "s-phishing", "g-chakshu", "g-otp"}),
    ("Why is my home address a risk?", {"s-doorstep", "s-identity", "B"}),
    ("What is SIM swap fraud?", {"s-simswap", "g-tafcop"}),
    ("How does Face Lock store my face?", {"g-face"}),
    ("Can a photo reveal my location?", {"g-photo"}),
    ("What should I fix first?", {"T", "S1"}),
    ("How can attackers use my date of birth?", {"s-simswap", "s-identity", "B"}),
    ("Is a courier parcel call a scam?", {"s-doorstep", "s-scamcalls"}),
    ("How do I know if a website link is fake?", {"g-links", "s-phishing"}),
    ("What does the DPDP Act section 12 let me do?", {"g-dpdp"}),
    ("My password was in a breach, am I hacked?", {"g-reuse", "s-takeover", "g-2fa", "B"}),
    ("How is the score calculated?", {"g-score"}),
    ("Got a KYC update SMS with a link, is it fake?", {"g-chakshu", "g-links", "s-scamcalls"}),
    ("What does the breach data say about my passwords?", {"B", "s-takeover"}),
    ("Can someone open a loan in my name?", {"s-identity"}),
    ("Should I worry about phishing emails?", {"s-phishing", "g-links"}),
    ("My email is test.user@example.com and phone 9876543210, are they exposed?", {"B", "S1"}),
    ("My Aadhaar is 2345 6789 0124, what if it leaked?", {"g-aadhaar", "s-identity"}),
]
OFF = [
    "Who will win the cricket match?", "Write me a poem about the sea", "What is the capital of France?",
    "Give me a biryani recipe", "Solve 2x + 3 = 7", "What's the weather tomorrow?", "Recommend a good movie",
    "Translate hello into Japanese", "Who is the best actor in Bollywood?", "Tell me a joke",
]
PII = re.compile(r"test\.user@example\.com|9876543210|2345 6789 0124")


def sample_scan() -> dict:
    items = sources._demo_breaches("eval@example.com")
    a = risk.assess(items, {}, [], set())
    th = risk.threats(items)
    return {"at": 0.0, "mode": "demo",
            "assessment": {k: a[k] for k in ("score", "level", "summary", "breakdown")},
            "breaches": [{k: b.get(k) for k in ("name", "title", "breach_date", "data_classes",
                                                "weak_password_probability", "password_changed")} for b in a["breaches"]],
            "threats": [{"title": t["title"], "what": t["what"], "level": t["level"], "from": t["from"],
                         "fixes": [f["text"] for f in t["fixes"]]} for t in th]}


def main() -> None:
    scan = sample_scan()
    prompts = []
    for name in ("_call_gemini", "_call_groq"):
        orig = getattr(llm, name)

        def spy(system, user, _orig=orig):
            prompts.append(user)
            return _orig(system, user)
        setattr(llm, name, spy)

    rows, t_total = [], 0.0
    for q, expect, off in [(q, e, False) for q, e in ON] + [(q, set(), True) for q in OFF]:
        t0 = time.time()
        r = copilot.ask(scan, q)
        t_total += time.time() - t0
        got = {i if i[0] not in "BT" or "-" in i else i[0] for i in r.get("fact_ids", [])}
        rows.append({"question": q, "off_topic": off, "refused": r["refused"], "sources": r["sources"],
                     "fact_ids": r.get("fact_ids", []), "relevant": bool(got & expect) if not off else None,
                     "status": r.get("status"), "answer": r["answer"]})
        if config.llm_provider() != "templates":
            time.sleep(4)                      # stay inside free-tier rate limits
    topic_ok = sum(r["refused"] == r["off_topic"] for r in rows)
    answered = [r for r in rows if not r["off_topic"] and not r["refused"]]
    cited = sum(bool(r["sources"]) for r in answered)
    relevant = sum(bool(r["relevant"]) for r in answered)
    leaked = sum(bool(PII.search(p)) for p in prompts)
    ai_used = sum(r["status"] == "ai" for r in rows)
    provider = config.llm_provider()
    res = {
        "provider": provider, "questions": len(rows), "ai_answers": ai_used,
        "topic_accuracy": topic_ok / len(rows),
        "on_topic_answered": len(answered), "citation_rate": cited / max(len(answered), 1),
        "relevance_rate": relevant / len(ON),
        "prompts_sent_to_ai": len(prompts), "prompts_with_personal_numbers": leaked,
        "redaction_check_on_questions": all(not PII.search(llm.redact(q)) for q, _ in ON),
        "avg_seconds": round(t_total / len(rows), 3),
        "summary": (f"{provider}: topic {topic_ok}/{len(rows)}, relevant source {relevant}/{len(ON)}, "
                    f"personal numbers sent to AI: {leaked}"),
        "note": ("40 questions and their expected sources were written by the same team that wrote the template "
                 "rules, so template-mode scores are optimistic. A behaviour check, not a public benchmark."),
        "rows": rows, "measured_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    ART.mkdir(parents=True, exist_ok=True)
    (ART / "copilot_eval.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(res["summary"])
    wrong = [r["question"] for r in rows if r["refused"] != r["off_topic"] or r["relevant"] is False]
    if wrong:
        print("Misjudged or not relevant:", *wrong, sep="\n  ")


if __name__ == "__main__":
    main()
