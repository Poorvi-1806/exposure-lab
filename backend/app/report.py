"""Downloadable PDF report of the last scan (reportlab). Contains the score, what's exposed,
each breach, the attack scenarios, the Copilot plan and fixes. The email/phone is masked."""
from __future__ import annotations

import io
import time

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

INK = colors.HexColor("#172235")
INK2 = colors.HexColor("#4A5870")
RULE = colors.HexColor("#C9D3DF")
LEVEL = {"Safe": "#3E7B5B", "Low": "#6F7D22", "Moderate": "#A8621A", "High Danger": "#A8352A"}


FINANCIAL = ("bank account", "credit card", "financial", "payment", "debit card", "upi")


def action_plan(scan: dict) -> list[dict]:
    """Concrete to-dos for this scan, most urgent first: what to do, where to click, how long."""
    br = scan["breaches"]
    classes = set().union(*(set(b["data_classes"]) for b in br)) if br else set()
    lower = " ".join(classes).lower()
    year = lambda b: (b.get("breach_date") or "")[:4]
    items = []
    pw = [b for b in br if "Passwords" in b["data_classes"] and not b.get("password_changed")]
    if pw:
        sites = "; ".join(f"{_esc(b['title'])} ({year(b)})" +
                          (f": <link href='https://{_esc(b['domain'])}' color='#3A5578'><u>{_esc(b['domain'])}</u></link>"
                           if b.get("domain") else "") for b in pw)
        items.append({"title": "Change these passwords" if len(pw) > 1 else f"Change your {pw[0]['title']} password",
                      "how": "Log in › Account or Profile › Change password. Pick a new password you have never used, "
                             "then change it on every other site where you used the same one, starting with your email.",
                      "sites": sites, "link": "", "minutes": 5 * len(pw),
                      "why": "These companies leaked passwords." if len(pw) > 1 else f"{pw[0]['title']} leaked passwords."})
    if (items or "Email addresses" in classes) and not scan["assessment"].get("two_factor_enabled"):
        items.append({"title": "Turn on two-step login on your main accounts",
                      "how": "Gmail: myaccount.google.com › Security › 2-Step Verification. WhatsApp: Settings › Account "
                             "› Two-step verification. Instagram/Facebook: Settings › Accounts Centre › Password and "
                             "security › Two-factor authentication. Amazon: Your Account › Login & security › 2-step "
                             "verification.",
                      "link": "https://myaccount.google.com/signinoptions/two-step-verification", "minutes": 10,
                      "why": "Stops most account takeovers even when a password has leaked."})
    if "Phone numbers" in classes:
        items.append({"title": "Check the SIM cards issued in your name",
                      "how": "Open sancharsaathi.gov.in › 'Know Mobile Connections in Your Name'. Enter your number and "
                             "the OTP, then report any connection that isn't yours.",
                      "link": "https://www.sancharsaathi.gov.in/", "minutes": 5,
                      "why": "Your phone number leaked; criminals use it for SIM-swap fraud."})
        items.append({"title": "Block spam calls and SMS",
                      "how": "Call 1909 (free) or use the Do Not Disturb setting in your mobile operator's app. Report "
                             "scam calls and messages on Sanchar Saathi (Chakshu).",
                      "link": "https://www.sancharsaathi.gov.in/", "minutes": 3,
                      "why": "Leaked numbers end up on scam-call lists."})
    if {"Government issued IDs", "Dates of birth"} & classes:
        items.append({"title": "Lock your Aadhaar biometrics",
                      "how": "Open myaadhaar.uidai.gov.in › log in with Aadhaar number and OTP › Lock/Unlock "
                             "Biometrics › Lock. Unlock it only when you need it.",
                      "link": "https://myaadhaar.uidai.gov.in/", "minutes": 5,
                      "why": "Your ID details or birth date leaked."})
    if {"Government issued IDs", "Dates of birth", "Physical addresses"} & classes or any(k in lower for k in FINANCIAL):
        items.append({"title": "Check your credit report for loans you didn't take",
                      "how": "Get your free credit report (each credit bureau, such as CIBIL, gives one free report a "
                             "year) and look for loans or cards you don't recognise. Report any to the bureau and lender.",
                      "link": "https://www.cibil.com/", "minutes": 10,
                      "why": "ID, birth date and address are enough to apply for loans in your name."})
    if any(k in lower for k in FINANCIAL):
        items.append({"title": "Tell your bank and turn on alerts",
                      "how": "Call the number printed on your card. Ask them to watch your account, turn on SMS alerts "
                             "for every payment, and lower your card limits in your banking app.",
                      "link": "", "minutes": 10, "why": "Bank or card details leaked."})
    if br:
        names = ", ".join(b["title"] for b in br[:6]) + ("…" if len(br) > 6 else "")
        items.append({"title": "Ask these companies to delete your data",
                      "how": f"{names}. In Exposure Lab open Fix it › Ask to delete, pick the company, and email the "
                             "letter to its privacy or grievance officer (DPDP Act 2023, section 12).",
                      "link": "", "minutes": 5 * min(len(br), 6), "why": "Less data kept means less to leak next time."})
    items.append({"title": "If something goes wrong",
                  "how": "Lost money or got scammed: call 1930 at once or report on cybercrime.gov.in. Never share an "
                         "OTP, PIN or CVV with anyone, even someone who says they are from your bank.",
                  "link": "https://cybercrime.gov.in/", "minutes": 1, "why": "Fast reporting gives the best chance of "
                                                                               "getting money back."})
    return items


def _box() -> Drawing:
    d = Drawing(11, 11)
    d.add(Rect(0.5, 0.5, 10, 10, rx=2, ry=2, strokeColor=INK, strokeWidth=1, fillColor=None))
    return d


def mask(value: str, kind: str) -> str:
    if kind == "email" and "@" in value:
        name, dom = value.split("@", 1)
        return f"{name[:1]}{'•' * max(len(name) - 1, 2)}@{dom}"
    return f"{'•' * max(len(value) - 4, 4)}{value[-4:]}"


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build(identity: dict, scan: dict, plan: dict) -> bytes:
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=10, leading=14, textColor=INK)
    small = ParagraphStyle("s", parent=body, fontSize=8.5, leading=12, textColor=INK2)
    h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=24)
    h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=10, spaceAfter=4)
    a = scan["assessment"]
    lvl = colors.HexColor(LEVEL.get(a["level"], "#3A5578"))
    big = ParagraphStyle("big", parent=body, fontName="Helvetica-Bold", fontSize=30, leading=34, textColor=lvl)

    out = []
    out.append(Paragraph("Exposure Lab report", h1))
    out.append(Paragraph(
        f"{_esc(mask(identity['value'], identity['kind']))} · scanned "
        f"{time.strftime('%d %b %Y, %H:%M', time.localtime(scan['at']))} · "
        f"{'DEMO DATA: sample breaches, not your real results' if scan['mode'] == 'demo' else 'live results'}", small))
    out.append(Spacer(1, 6 * mm))
    out.append(Paragraph(f"{a['score']}/100 · {_esc(a['level'])}", big))
    out.append(Paragraph(_esc(a["summary"]), body))

    todo = action_plan(scan)
    out.append(Paragraph(f"Do these now (about {sum(t['minutes'] for t in todo)} minutes in total)", h2))
    out.append(Paragraph("Tick each box as you go. Most urgent first.", small))
    rows = []
    for i, t in enumerate(todo, 1):
        link = f" <link href='{_esc(t['link'])}' color='#3A5578'><u>{_esc(t['link'].replace('https://', '').rstrip('/'))}</u></link>" if t["link"] else ""
        sites = f"<br/>{t['sites']}" if t.get("sites") else ""      # titles and domains escaped above
        rows.append([_box(), Paragraph(f"<b>{i}. {_esc(t['title'])}</b><br/>{_esc(t['how'])}{sites}{link}"
                                   f"<br/><font color='#4A5870' size='8.5'>Why: {_esc(t['why'])}</font>", body),
                     Paragraph(f"{t['minutes']} min", small)])
    tt = Table(rows, colWidths=[7 * mm, 140 * mm, 20 * mm])
    tt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), 0.5, RULE),
                            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                            ("ALIGN", (2, 0), (2, -1), "RIGHT"), ("LEFTPADDING", (0, 0), (0, -1), 0)]))
    out.append(tt)

    out.append(Paragraph("What's exposed", h2))
    rows = [[_esc(b["label"]), str(b["count"])] for b in a["breakdown"]]
    t = Table(rows, colWidths=[120 * mm, 30 * mm])
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 10), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
                           ("LINEBELOW", (0, 0), (-1, -2), 0.5, RULE), ("ALIGN", (1, 0), (1, -1), "RIGHT")]))
    out.append(t)

    out.append(Paragraph("Your plan, explained", h2))
    out.append(Paragraph(_esc(plan["summary"]), body))
    for i, s in enumerate(plan["steps"], 1):
        out.append(Paragraph(f"<b>{i}.</b> {_esc(s['text'])} <font color='#4A5870' size='8.5'>(from: {_esc(s['source'])})</font>", body))
    out.append(Paragraph("Written by the AI Copilot." if plan.get("status") == "ai"
                         else "Written from built-in templates (AI not used).", small))

    out.append(Paragraph(f"Breaches ({len(scan['breaches'])})", h2))
    if not scan["breaches"]:
        out.append(Paragraph("None found.", body))
    for b in scan["breaches"]:
        extra = ""
        if b.get("weak_password_probability") is not None:
            extra = f" Model estimate that passwords were stored weakly: {b['weak_password_probability']:.0%}."
        out.append(Paragraph(f"<b>{_esc(b['title'])}</b> ({_esc((b.get('breach_date') or '')[:4])}): "
                             f"{_esc(', '.join(b['data_classes']))}.{extra}", body))

    if scan["threats"]:
        out.append(Paragraph("What attackers could do", h2))
        for th in scan["threats"]:
            out.append(Paragraph(f"<b>{_esc(th['title'])}</b> ({th['level']} risk): {_esc(th['what'])} "
                                 f"<i>Fix: {_esc(' '.join(th['fixes']))}</i>", body))

    out.append(Spacer(1, 6 * mm))
    out.append(Paragraph("Breach data from Have I Been Pwned (CC BY 4.0). Report fraud: 1930 or cybercrime.gov.in. "
                         "Generated by Exposure Lab.", small))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title="Exposure Lab report").build(out)
    return buf.getvalue()
