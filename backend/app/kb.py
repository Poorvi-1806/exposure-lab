"""Knowledge base for the AI Copilot + a small BM25 retriever (no extra packages).

The Copilot may only answer from (1) the user's own scan and (2) these passages.
Each passage names where its advice comes from, so every answer can cite it."""
from __future__ import annotations

import math
import re
from collections import Counter

from . import risk

# Hand-written, short, India-focused guidance. Every fact here is a stable, public one.
_GUIDES = [
    ("g-1930", "Report cyber fraud: 1930",
     "If you lost money to an online fraud, call the National Cyber Crime Helpline 1930 at once, "
     "or report it at cybercrime.gov.in. Reporting quickly gives the best chance of the money being held.",
     "National Cyber Crime Reporting Portal", "https://cybercrime.gov.in/"),
    ("g-chakshu", "Report scam calls and SMS (Chakshu)",
     "Suspected fraud calls, SMS and WhatsApp messages (fake KYC, fake bank, fake courier) can be reported "
     "on Sanchar Saathi using the Chakshu facility.",
     "Sanchar Saathi", "https://www.sancharsaathi.gov.in/"),
    ("g-tafcop", "Check SIMs issued in your name",
     "Sanchar Saathi lets you see every mobile connection (SIM) issued in your name and report the ones that "
     "are not yours. This protects against SIM swap fraud after your phone number and ID leak.",
     "Sanchar Saathi", "https://www.sancharsaathi.gov.in/"),
    ("g-dnd", "Cut spam calls: 1909",
     "Register your phone number on the Do Not Disturb list by calling or sending an SMS to 1909. It reduces "
     "promotional calls; scam callers ignore it, so still never share an OTP.",
     "TRAI", "https://trai.gov.in/"),
    ("g-aadhaar", "Lock Aadhaar biometrics",
     "On myAadhaar you can lock your Aadhaar biometrics so they cannot be used without you unlocking them first.",
     "UIDAI myAadhaar", "https://myaadhaar.uidai.gov.in/"),
    ("g-dpdp", "Ask a company to delete your data (DPDP Act 2023, section 12)",
     "Section 12 of India's Digital Personal Data Protection Act 2023 gives you the right to ask a company "
     "to correct or erase your personal data. Exposure Lab's Fix it tab drafts this request for you.",
     "DPDP Act 2023, s.12", "https://www.meity.gov.in/"),
    ("g-otp", "Never share an OTP",
     "Banks, couriers and government offices never ask for an OTP, PIN, CVV or card number on a call or SMS. "
     "Anyone who asks is a scammer.",
     "General safety advice", ""),
    ("g-reuse", "Change reused passwords",
     "A leaked password gets tried on your other accounts. Change it everywhere you reused it, starting "
     "with your email, and use a different password for each account.",
     "General safety advice", ""),
    ("g-2fa", "Turn on two-step login",
     "Two-step login (a code from an app or SMS after your password) stops most account takeovers even "
     "when a password leaks. Exposure Lab's Fix it tab has steps for Gmail, WhatsApp, Instagram/Facebook and Amazon.",
     "Exposure Lab two-step guide", ""),
    ("g-links", "Check links before opening",
     "Type bank and shopping addresses yourself instead of tapping links. Look-alike names such as a bank "
     "name on an unknown site ending are a common trick. Use Scam check to test a link or message.",
     "Exposure Lab Scam check", ""),
    ("g-photo", "Photos can leak where you live",
     "Phone photos can hide your exact GPS location inside the file, and an ID card or number in the "
     "background can be read. Use Photo check to remove the location and blur numbers before posting.",
     "Exposure Lab Photo check", ""),
    ("g-face", "How Face Lock stores your face",
     "Face Lock saves only an encrypted list of 128 numbers that describe your face, never a photo. "
     "You can delete it any time, and an email code always works instead.",
     "Exposure Lab Face Lock", ""),
    ("g-score", "How the risk score works",
     "The 0 to 100 score adds points for each breach: passwords (more if the model thinks they were stored "
     "weakly), card or ID numbers, home address, phone number and date of birth, reduced for older breaches "
     "and for fixes you mark as done.",
     "Exposure Lab risk model", ""),
]


def _docs() -> list[dict]:
    docs = [{"id": i, "title": t, "text": x, "source": s, "url": u} for i, t, x, s, u in _GUIDES]
    for sc in risk._SCENARIOS:
        fixes = " ".join(risk._FIX[f]["text"] for f in sc["fixes"])
        docs.append({"id": f"s-{sc['id']}", "title": sc["title"], "text": f"{sc['what']} What to do: {fixes}",
                     "source": f"Attacks › {sc['title']}", "url": ""})
    return docs


DOCS = _docs()
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = set("a an the is are was were be to of in on for and or my me i you your it this that with can do does "
            "what how should would could will about from by at as if so any have has did am who whom whose "
            "when where why which much many get got there here please tell know".split())

# Template mode answers only questions that touch these topics (the AI decides for itself).
TOPIC_WORDS = set("""scam scams scammer fraud fake phishing spam call calls sms message messages whatsapp link links
url website password passwords breach breaches breached leak leaked leaks hack hacked hacker account accounts
email emails phone number numbers mobile sim otp pin cvv aadhaar pan kyc bank banking upi card loan credit
privacy private data personal delete deletion erase dpdp report complaint cybercrime 1930 1909 dnd chakshu
sanchar saathi safe safety secure security risk score exposed exposure identity login two step 2fa
face lock photo photos picture location gps address courier parcel attack attacker attackers fix
first priority start birth date dob""".split())



def stem(t: str) -> str:
    """Tiny suffix stripper so 'loans'/'loan', 'calls'/'call', 'leaked'/'leak' match."""
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    for suf, min_len in (("ing", 6), ("ed", 5), ("es", 5), ("s", 4)):
        if t.endswith(suf) and len(t) >= min_len and not t.endswith("ss"):
            return t[: -len(suf)]
    return t


def tokens(text: str) -> list[str]:
    return [stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class BM25:
    def __init__(self, docs: list[dict], k1: float = 1.4, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.toks = [tokens(d["title"] + " " + d["text"]) for d in docs]
        self.avg = sum(map(len, self.toks)) / max(len(self.toks), 1)
        df = Counter(t for ts in self.toks for t in set(ts))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def search(self, query: str, k: int = 3) -> list[tuple[float, dict]]:
        q = tokens(query)
        out = []
        for d, ts in zip(self.docs, self.toks):
            tf = Counter(ts)
            s = sum(self.idf.get(t, 0) * tf[t] * (self.k1 + 1) /
                    (tf[t] + self.k1 * (1 - self.b + self.b * len(ts) / self.avg)) for t in q if t in tf)
            if s > 0:
                out.append((s, d))
        return sorted(out, key=lambda x: -x[0])[:k]


INDEX = BM25(DOCS)
TOPIC_WORDS = {stem(w) for w in TOPIC_WORDS}
