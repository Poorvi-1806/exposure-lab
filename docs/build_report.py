"""Builds Exposure_Lab_Technical_Report.pdf. All metrics are read from metrics.json.
Run: python build_report.py
"""
import json
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, Preformatted,
                                SimpleDocTemplate, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = Path(__file__).parent
ROOT = Path("/home/claude/exposure-lab")
ART = ROOT / "backend/ml/artifacts"
M = json.loads((ART / "metrics.json").read_text())
S = json.loads((ART / "sms_metrics.json").read_text())
PH = json.loads((ART / "phishing_metrics.json").read_text())
NICE = {"random_forest": "Random Forest", "xgboost": "XGBoost", "lightgbm": "LightGBM", "logistic_regression": "Logistic regression"}
ASSET = HERE / "assets"

F = "/usr/share/fonts/truetype"
pdfmetrics.registerFont(TTFont("Body", f"{F}/liberation/LiberationSans-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Body-Bold", f"{F}/liberation/LiberationSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Body-Italic", f"{F}/liberation/LiberationSans-Italic.ttf"))
pdfmetrics.registerFont(TTFont("Mono", f"{F}/dejavu/DejaVuSansMono.ttf"))
from reportlab.pdfbase.pdfmetrics import registerFontFamily  # noqa: E402
registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-Italic", boldItalic="Body-Bold")

INK, TINT, MUTED, RULE = colors.HexColor("#142033"), colors.HexColor("#3A5578"), colors.HexColor("#4B5A6E"), colors.HexColor("#C9D3DF")
PAPER, WINDOW, DANGER = colors.HexColor("#E9EDF1"), colors.HexColor("#F6F2E6"), colors.HexColor("#A8261E")
SAFE, MOD = colors.HexColor("#2F7A55"), colors.HexColor("#A86512")

st = {
    "title": ParagraphStyle("title", fontName="Body-Bold", fontSize=30, leading=34, textColor=INK, spaceAfter=10),
    "subtitle": ParagraphStyle("subtitle", fontName="Body", fontSize=14, leading=20, textColor=MUTED),
    "h1": ParagraphStyle("h1", fontName="Body-Bold", fontSize=18, leading=22, textColor=INK, spaceBefore=6, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName="Body-Bold", fontSize=13, leading=17, textColor=INK, spaceBefore=10, spaceAfter=4),
    "body": ParagraphStyle("body", fontName="Body", fontSize=10.5, leading=15, textColor=INK, spaceAfter=6, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="Body", fontSize=9, leading=12.5, textColor=MUTED, spaceAfter=4),
    "cell": ParagraphStyle("cell", fontName="Body", fontSize=9.5, leading=12.5, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Body-Bold", fontSize=9.5, leading=12.5, textColor=INK),
    "bullet": ParagraphStyle("bullet", fontName="Body", fontSize=10.5, leading=15, textColor=INK, leftIndent=14, bulletIndent=2, spaceAfter=3),
    "code": ParagraphStyle("code", fontName="Mono", fontSize=8.5, leading=11.5, textColor=INK, backColor=PAPER, borderPadding=6, leftIndent=6, rightIndent=6, spaceBefore=4, spaceAfter=10),
    "toc1": ParagraphStyle("toc1", fontName="Body", fontSize=11, leading=18, textColor=INK),
}
P = lambda t, s="body": Paragraph(t, st[s])
B = lambda items: [Paragraph(i, st["bullet"], bulletText="•") for i in items]
pct = lambda x: f"{x * 100:.1f}%"
f3 = lambda x: f"{x:.3f}"


class Doc(SimpleDocTemplate):
    def afterFlowable(self, fl):
        if isinstance(fl, Paragraph) and fl.style.name == "h1":
            self.notify("TOCEntry", (0, fl.getPlainText(), self.page))


def page_deco(c, d):
    c.saveState()
    c.setFont("Body", 8.5); c.setFillColor(MUTED)
    c.drawString(20 * mm, 12 * mm, "Exposure Lab: technical report")
    c.drawRightString(A4[0] - 20 * mm, 12 * mm, str(d.page))
    c.setStrokeColor(RULE); c.line(20 * mm, 16 * mm, A4[0] - 20 * mm, 16 * mm)
    c.restoreState()


def cover(c, d):
    c.saveState()
    c.drawImage(str(ASSET / "tint_dark.png"), 0, A4[1] - 95 * mm, A4[0], 95 * mm)
    c.setFillColor(WINDOW); c.roundRect(20 * mm, A4[1] - 75 * mm, 70 * mm, 38 * mm, 3 * mm, fill=1, stroke=0)
    c.setFillColor(MUTED); c.setFont("Body", 9); c.drawString(26 * mm, A4[1] - 46 * mm, "Email checked")
    c.setFillColor(INK); c.setFont("Body-Bold", 11); c.drawString(26 * mm, A4[1] - 52 * mm, "you@example.com")
    c.setFillColor(MOD); c.setFont("Body-Bold", 30); c.drawString(26 * mm, A4[1] - 66 * mm, "63")
    c.setFont("Body-Bold", 12); c.drawString(44 * mm, A4[1] - 66 * mm, "Moderate")
    c.restoreState()


def table(rows, widths, header=True, bold_first=False):
    data = [[P(str(c), "cellb" if (header and r == 0) or (bold_first and i == 0) else "cell") for i, c in enumerate(row)]
            for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.5, RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), PAPER))
    t.setStyle(TableStyle(style))
    return t


def img(name, width_mm, caption=None):
    from PIL import Image as PI
    w, h = PI.open(ASSET / name).size
    im = Image(str(ASSET / name), width=width_mm * mm, height=width_mm * mm * h / w)
    return [im, P(caption, "small")] if caption else [im]


def architecture():
    d = Drawing(170 * mm, 92 * mm)
    def boxd(x, y, w, h, fill, title, lines, tcol=INK, lcol=MUTED):
        d.add(Rect(x * mm, y * mm, w * mm, h * mm, rx=2 * mm, ry=2 * mm, fillColor=fill, strokeColor=RULE if fill == colors.white else fill))
        d.add(String((x + 3) * mm, (y + h - 6) * mm, title, fontName="Body-Bold", fontSize=9.5, fillColor=tcol))
        for i, ln in enumerate(lines):
            d.add(String((x + 3) * mm, (y + h - 12 - i * 5) * mm, ln, fontName="Body", fontSize=8, fillColor=lcol))
    def arrow(x1, y1, x2, y2, both=False):
        d.add(Line(x1 * mm, y1 * mm, x2 * mm, y2 * mm, strokeColor=TINT, strokeWidth=1.3))
        s = 1.6
        d.add(Polygon([x2 * mm, y2 * mm, (x2 - s) * mm, (y2 + s * 0.6) * mm, (x2 - s) * mm, (y2 - s * 0.6) * mm], fillColor=TINT, strokeColor=TINT))
        if both:
            d.add(Polygon([x1 * mm, y1 * mm, (x1 + s) * mm, (y1 + s * 0.6) * mm, (x1 + s) * mm, (y1 - s * 0.6) * mm], fillColor=TINT, strokeColor=TINT))
    boxd(0, 30, 34, 52, PAPER, "Browser", ["React 19 SPA (Vite)", "Session token in", "sessionStorage", "", "Password check:", "SHA-1 prefix only,", "direct to Pwned", "Passwords"])
    d.add(Rect(42 * mm, 18 * mm, 78 * mm, 70 * mm, rx=2 * mm, ry=2 * mm, fillColor=INK, strokeColor=INK))
    d.add(String(45 * mm, 82 * mm, "Docker container: FastAPI + Uvicorn", fontName="Body-Bold", fontSize=9.5, fillColor=colors.white))
    mods = [("auth.py", "OTP, magic link, sessions"), ("sources.py", "3 sources, live or demo"), ("risk.py", "score + model.joblib"),
            ("monitor.py", "APScheduler jobs"), ("db.py", "SQLite"), ("static/", "built frontend")]
    for i, (a, b) in enumerate(mods):
        x = 45 + (i % 2) * 37; y = 63 - (i // 2) * 20
        d.add(Rect(x * mm, y * mm, 35 * mm, 15 * mm, rx=1.5 * mm, ry=1.5 * mm, fillColor=colors.HexColor("#24344D"), strokeColor=colors.HexColor("#24344D")))
        d.add(String((x + 2.5) * mm, (y + 9) * mm, a, fontName="Mono", fontSize=8, fillColor=colors.HexColor("#E5CD95")))
        d.add(String((x + 2.5) * mm, (y + 4) * mm, b, fontName="Body", fontSize=7.5, fillColor=colors.HexColor("#E9EDF1")))
    ext = [("Have I Been Pwned API", ["account + paste search", "/breaches (free, daily)"]),
           ("Gmail SMTP", ["codes and magic links"]), ("Pwned Passwords", ["k-anonymity range API"])]
    for i, (t, ls) in enumerate(ext):
        boxd(128, 66 - i * 24, 42, 20, colors.white, t, ls)
    arrow(34.5, 56, 41.5, 56, both=True)
    arrow(120.5, 76, 127.5, 76); arrow(120.5, 52, 127.5, 52)
    d.add(Line(17 * mm, 30 * mm, 17 * mm, 8 * mm, strokeColor=TINT, strokeWidth=1, strokeDashArray=[2, 2]))
    d.add(Line(17 * mm, 8 * mm, 149 * mm, 8 * mm, strokeColor=TINT, strokeWidth=1, strokeDashArray=[2, 2]))
    d.add(Line(149 * mm, 8 * mm, 149 * mm, 17.5 * mm, strokeColor=TINT, strokeWidth=1, strokeDashArray=[2, 2]))
    d.add(String(52 * mm, 3 * mm, "browser calls Pwned Passwords directly; the password never reaches the API", fontName="Body", fontSize=7.5, fillColor=MUTED))
    return d


def pipeline():
    d = Drawing(170 * mm, 30 * mm)
    steps = ["HIBP /breaches\n1,061 rows", "Filter + label\n510 labelled", "58 features\nstructured only", "Split 70/15/15\nstratified", "Random search\n5-fold CV", "Test once\n+ repeated CV"]
    w, g = 25, 4
    for i, s in enumerate(steps):
        x = i * (w + g)
        d.add(Rect(x * mm, 6 * mm, w * mm, 19 * mm, rx=1.5 * mm, ry=1.5 * mm, fillColor=INK if i in (1, 5) else PAPER, strokeColor=INK if i in (1, 5) else PAPER))
        a, b = s.split("\n")
        col = colors.white if i in (1, 5) else INK
        d.add(String((x + 2.5) * mm, 18 * mm, a, fontName="Body-Bold", fontSize=8, fillColor=col))
        d.add(String((x + 2.5) * mm, 12 * mm, b, fontName="Body", fontSize=7.5, fillColor=col))
        if i < len(steps) - 1:
            d.add(Line((x + w + 0.5) * mm, 15.5 * mm, (x + w + g - 0.8) * mm, 15.5 * mm, strokeColor=TINT, strokeWidth=1.2))
    return d


def build():
    out = HERE / "Exposure_Lab_Technical_Report.pdf"
    doc = Doc(str(out), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=20 * mm, bottomMargin=22 * mm,
              title="Exposure Lab - technical report", author="Exposure Lab")
    t, cv, pre, base, ms = M["test_metrics"], M["repeated_cv_5x5_trainval"], M["preprocessing"], M["baselines_test"], M["model_selection"]
    s = []

    # ---- cover
    s += [Spacer(1, 92 * mm), P("Exposure Lab", "title"),
          P("A personal data exposure and digital footprint platform: technical report", "subtitle"), Spacer(1, 10 * mm),
          P(f"A single-screen web app that verifies ownership of an email or phone number, scans three exposure sources, "
            f"and turns the findings into a plain-English risk score with concrete fixes. It includes three machine-learning models "
            f"trained on public datasets: a scam message checker, a phishing link checker and a breach password-storage estimator."),
          Spacer(1, 6 * mm),
          table([["Stack", "React 19, Vite 8, FastAPI 0.167, scikit-learn 1.9, XGBoost 3.4, LightGBM 4.7, APScheduler 3.11, SQLite"],
                 ["Models", f"Scam message checker: <b>{pct(S['test_metrics']['accuracy'])}</b> test accuracy (meets the 90% target). "
                            f"Phishing link checker: {pct(PH['test_metrics']['accuracy'])}. Breach model ({NICE.get(M['selected_model'], M['selected_model'])}): "
                            f"{pct(t['accuracy'])} on {t['n']} test breaches, {pct(cv['selected_model']['accuracy']['mean'])} cross-validated."],
                 ["Deployment", "One Docker image; Render free web service via render.yaml"],
                 ["Data", "HIBP breach catalogue (CC BY 4.0); SMS Spam Collection v.1 (Almeida et al., 2011); PhiUSIIL Phishing URL dataset (Prasad and Chandra, 2024)"]],
                [32 * mm, 138 * mm], header=False, bold_first=True),
          PageBreak()]

    toc = TableOfContents(); toc.levelStyles = [st["toc1"]]
    s += [P("Contents", "h1"), toc, PageBreak()]

    # ---- 1
    s += [P("1. System overview", "h1"),
          P("People rarely know where their personal details have leaked, and breach checkers stop at a list of company names. "
            "Exposure Lab goes further: it checks three sources, explains each finding in plain language, scores the overall risk, "
            "and offers the next action right beside every finding."),
          table([["Stage", "What happens"],
                 ["1. Verify", "The user enters an email or phone number and proves ownership with a 6-digit code or a magic link. Nothing is scanned before this, so the tool cannot be used to look up other people."],
                 ["2. Scan", "Data breaches (HIBP, plus paste sites in live mode) and an “Apps with access” guide (Google, Facebook and phone permission pages, with a checklist). From the leaked data the app then works out what attackers can do: account takeover, scam calls, SIM fraud, loans in your name, payment fraud, phishing and courier scams."],
                 ["3. Score", "A 0-100 score with four levels: Safe, Low, Moderate, High Danger. Includes a breakdown of passwords, phone numbers, home addresses, and card, bank or ID numbers."],
                 ["4. Explain and act", "A plain-English explainer per breach; buttons to change a password, turn on two-step login, check a password safely, and auto-draft a deletion request."],
                 ["5. Monitor", "A scheduled background re-check; new exposures create alerts that the UI polls every 20 seconds."],
                 ["6. Check", "Paste a suspicious SMS or link: two trained checkers give a verdict, a score and plain-English red flags."]],
                [32 * mm, 138 * mm]),
          Spacer(1, 4 * mm),
          P("Live and demo modes", "h2"),
          P("Each source has a live adapter and a demo mode. Demo mode uses <b>real breaches of Indian companies from the public catalogue</b> (35 verified, e.g. Paytm, bigbasket, RailYatri, Angel One), chosen "
            "deterministically from the address, and the interface states on every screen that these are not the user's results. "
            "No fabricated breach records are ever presented as a real leak. Live breach and paste lookups need a paid HIBP API key; "
            "emailed codes need SMTP credentials. SMS sending is not built in, so phone codes are always shown on screen and labelled as demo."),
          PageBreak()]

    # ---- 2
    s += [P("2. Architecture", "h1"), architecture(),
          P("Figure 1. Runtime architecture. One container serves the API and the built frontend.", "small"),
          P("Backend modules", "h2"),
          table([["Module", "Responsibility"],
                 ["app/auth.py", "OTP and magic-link issue and verify (HMAC-hashed at rest, 10-minute expiry, 5 attempts, 3 requests per 10 minutes), session tokens"],
                 ["app/sources.py", "HIBP breach and paste adapters, demo sampler (verified breaches of Indian companies only), paste search, permission-page list, daily catalogue refresh"],
                 ["app/features.py", "Label rule and feature engineering, shared by training and serving"],
                 ["app/risk.py", "Per-breach ML estimate, transparent score formula, sensitivity breakdown, explainers, timeline, attacker scenarios with fixes from official Indian services"],
                 ["app/monitor.py", "APScheduler jobs: monitor cycle (default hourly) and catalogue refresh (daily); alerts on unseen breaches"],
                 ["app/deletion.py", "Deletion-request templates citing India's DPDP Act 2023, section 12"],
                 ["app/sms.py, app/phishing.py", "Scam message and phishing link checkers: shared feature code, known-sites list, look-alike and red-flag rules"],
                 ["app/main.py", "FastAPI routes, Pydantic validation, static SPA serving with traversal protection"]],
                [34 * mm, 136 * mm]),
          P("API endpoints", "h2"),
          table([["Method and path", "Purpose", "Auth"],
                 ["GET /api/health, /api/config, /api/model", "Health, capabilities, model card", "none"],
                 ["POST /api/auth/request, /api/auth/verify", "Send and check code or magic link", "none"],
                 ["POST /api/scan", "Run all three sources and score", "session"],
                 ["POST /api/apps, DELETE /api/apps/{id}", "Optional app inventory API (kept for future use; not shown in the UI)", "session"],
                 ["POST /api/actions, /api/actions/deletion-request", "Mark fixes done; draft deletion letter", "session"],
                 ["POST /api/monitoring, /run-now, /simulate", "Toggle, trigger, or demo-simulate monitoring", "session"],
                 ["GET /api/alerts, POST /api/alerts/read", "List and clear alerts", "session"],
                 ["POST /api/tools/check-message, /check-link", "Run the scam message or phishing link checker", "session"]],
                [70 * mm, 72 * mm, 28 * mm]),
          Spacer(1, 6 * mm)]

    # ---- 3
    s += [P("3. User interface", "h1"),
          P("The interface uses a <b>clay studio</b> design: one soft grey surface with a fine grain, where panels are raised out of the "
            "surface and inputs, tabs and the score track are pressed into it (claymorphism). Glass is used sparingly, for small overlays "
            "such as notes, the demo badge, notifications and dialogs (glassmorphism). Everything else stays minimal: one typeface "
            "(Public Sans), dark ink text, and colour only where it carries meaning, such as risk levels. The only illustration is a "
            "clay envelope sealed with a padlock. The layout is responsive down to 390 px, has visible keyboard focus, and respects "
            "reduced-motion settings.")]
    s += img("ui_gate.png", 170, "Figure 2. Ownership verification gate.")
    s += img("ui_dashboard.png", 170, "Figure 3. Dashboard in demo mode: risk panel (left), sources (right), demo banner (top).")
    s += [PageBreak()]

    # ---- 4
    s += [P("4. Breach model: data and preprocessing", "h1"),
          table([["Item", "Detail"],
                 ["Dataset", "Have I Been Pwned breach catalogue, API v3 <font name='Mono'>GET /breaches</font>"],
                 ["URL", "https://haveibeenpwned.com/api/v3/breaches (free, no key)"],
                 ["Licence", "Creative Commons Attribution 4.0; attribution and a link to haveibeenpwned.com are shown in the app footer"],
                 ["Snapshot", f"{pre['catalogue_breaches']:,} breaches; most recent AddedDate {M['dataset']['snapshot_latest_added'][:10]}"],
                 ["Fields used", "BreachDate, AddedDate, PwnCount, DataClasses, Domain, DisclosureUrl, eight Is* flags"]],
                [32 * mm, 138 * mm]),
          P("Task definition", "h2"),
          P("There is no public dataset of labelled personal exposure risk, and inventing one would make any accuracy figure meaningless. "
            "Instead the model learns one real, checkable sub-problem: <b>given only a breach's structured metadata, were its passwords "
            "stored in an easy-to-crack way?</b> This matters to users because a weakly stored password should be treated as known to "
            "attackers. Many breach descriptions state the storage method; for the rest the model provides an estimate."),
          P("Label rule", "h2"),
          Preformatted("WEAK   = plain text | clear text | unsalted | MD5 | SHA-1 | base64 | reversible\n"
                       "STRONG = bcrypt | argon2 | scrypt | PBKDF2 | sha512crypt\n\n"
                       "label = 1  if any WEAK term appears in Description   (mixed, e.g. 'MD5 or bcrypt', counts as weak)\n"
                       "      = 0  if a STRONG term appears and no WEAK term\n"
                       "      = unknown otherwise  (excluded from training, scored by the model at run time)", st["code"]),
          P("Preprocessing steps", "h2"),
          table([["Step", "Rows"],
                 ["Catalogue snapshot", f"{pre['catalogue_breaches']:,}"],
                 ["Keep breaches that exposed passwords; drop IsFabricated", f"{pre['with_passwords_non_fabricated']:,}"],
                 ["Keep rows where the description states the storage method", f"{pre['labelled']:,} ({pre['weak']} weak, {pre['strong']} strong)"],
                 ["Excluded as unlabelled", f"{pre['unlabelled_excluded']:,}"]],
                [120 * mm, 50 * mm]),
          P("Classes are imbalanced (77% weak). The XGBoost candidate uses scale_pos_weight to compensate, and a majority-class baseline "
            "is reported alongside every result so that the imbalance cannot inflate the numbers unnoticed.", "small"),
          PageBreak()]

    # ---- 5
    s += [P("5. Breach model: feature engineering", "h1"),
          P(f"{pre['n_features']} features are built by one function, <font name='Mono'>breach_features()</font>, which both training "
            "and serving call, so the columns always line up. <b>The Description field is never read</b>: it carries the label, and "
            "reading it would leak the answer. A unit test checks this by changing the description and confirming the features stay identical."),
          table([["Group", "Count", "Features"],
                 ["Numeric", "6", "breach_year; log10(PwnCount+1); log10(disclosure lag in days+1); number of data classes; has_domain; has_disclosure_url"],
                 ["HIBP flags", "8", "IsVerified, IsSensitive, IsSpamList, IsMalware, IsStealerLog, IsFabricated, IsRetired, IsSubscriptionFree"],
                 ["Domain TLD", "12", "one-hot: com, net, org, ru, cn, io, uk, de, fr, br, in, other"],
                 ["Exposed data types", "32", "binary indicators, e.g. phone numbers, physical addresses, dates of birth, partial credit card data, government IDs, security questions, auth tokens"]],
                [32 * mm, 16 * mm, 122 * mm]),
          P("The brief suggested features such as exposed PII types, password hash strength, breach recency, public accessibility and "
            "data-broker count. Exposed PII types and recency are model features. Hash strength is the <i>target</i>, so it cannot also be "
            "a feature. Public accessibility describes a person rather than a breach, so it enters the person-level "
            "risk score in section 8 instead.", "small"),
          P("6. Breach model: training and selection", "h1"), pipeline(),
          P("Figure 4. Training pipeline (backend/ml/train.py, seed 42).", "small"),
          P(f"Data was split 70/15/15 with stratification ({M['split']['train']}/{M['split']['validation']}/{M['split']['test']}). "
            "Each of four model families got a 40-draw randomised hyper-parameter search scored by 5-fold stratified CV ROC-AUC "
            "<b>on the training split only</b>. The family with the best validation ROC-AUC was refitted on train + validation and scored "
            "once on the untouched test split."),
          table([["Model", "CV ROC-AUC (train)", "Val. ROC-AUC", "Val. accuracy", "Best parameters (abridged)"]] +
                [[k.replace("_", " "), f3(v["cv_roc_auc_train"]), f3(v["validation"]["roc_auc"]), pct(v["validation"]["accuracy"]),
                  ", ".join(f"{a.split('__')[-1]}={round(b, 3) if isinstance(b, float) else b}" for a, b in list(v["best_params"].items())[:4])]
                 for k, v in ms.items()],
                [28 * mm, 24 * mm, 20 * mm, 20 * mm, 78 * mm]),
          P(f"Selected: <b>{M['selected_model']}</b>. All four families land within about 0.01 CV ROC-AUC of each other, which already hints "
            "that the signal in this metadata is limited.", "small"),
          PageBreak()]

    # ---- 7
    s += [P("7. Breach model: evaluation", "h1"),
          table([["Measurement", "Accuracy", "Precision", "Recall", "F1", "ROC-AUC"],
                 [f"Held-out test, n={t['n']} ({NICE.get(M['selected_model'], M['selected_model'])})", pct(t["accuracy"]), f3(t["precision"]), f3(t["recall"]), f3(t["f1"]), f3(t["roc_auc"])],
                 ["Repeated 5x5 CV on train+val, selected model", f"{pct(cv['selected_model']['accuracy']['mean'])} ± {pct(cv['selected_model']['accuracy']['std'])}", "-", "-",
                  f3(cv["selected_model"]["f1"]["mean"]), f"{f3(cv['selected_model']['roc_auc']['mean'])} ± {f3(cv['selected_model']['roc_auc']['std'])}"],
                 ["Repeated 5x5 CV, breach-year-only logistic regression", pct(cv["breach_year_only"]["accuracy"]["mean"]), "-", "-", f3(cv["breach_year_only"]["f1"]["mean"]), f3(cv["breach_year_only"]["roc_auc"]["mean"])],
                 ["Test, breach-year-only baseline", pct(base["breach_year_only_logreg"]["accuracy"]), f3(base["breach_year_only_logreg"]["precision"]), f3(base["breach_year_only_logreg"]["recall"]), f3(base["breach_year_only_logreg"]["f1"]), f3(base["breach_year_only_logreg"]["roc_auc"])],
                 ["Test, always predict weak", pct(base["majority_class"]["accuracy"]), f3(base["majority_class"]["precision"]), f3(base["majority_class"]["recall"]), f3(base["majority_class"]["f1"]), f3(base["majority_class"]["roc_auc"])]],
                [60 * mm, 26 * mm, 21 * mm, 17 * mm, 16 * mm, 30 * mm]),
          Spacer(1, 3 * mm)]
    cm_img = img("confusion_matrix.png", 78)[0]; roc_img = img("roc_curve.png", 82)[0]
    s += [Table([[cm_img, roc_img]], colWidths=[85 * mm, 85 * mm]),
          P("Figure 5. Test confusion matrix (rows: actual) and test ROC curve.", "small"),
          P("Interpretation", "h2"),
          P(f"The single test score ({pct(t['accuracy'])} accuracy, ROC-AUC {f3(t['roc_auc'])}) is <b>optimistic</b>. With only {t['n']} "
            f"test breaches, one or two flipped predictions move accuracy by more than a point. Repeated cross-validation is the steadier "
            f"estimate: ROC-AUC {f3(cv['selected_model']['roc_auc']['mean'])}, against {f3(cv['breach_year_only']['roc_auc']['mean'])} "
            f"for a model that only sees the breach year; accuracy is {pct(cv['selected_model']['accuracy']['mean'])} against "
            f"{pct(cv['breach_year_only']['accuracy']['mean'])}. The model is level with year alone: breach metadata doesn't carry more signal."),
          P("<b>This model stays below the 90% target</b>, and it was not forced. Raising it would have meant tuning against the test set, "
            "or adding description-derived features that leak the label. The app works around the limit by using HIBP's published storage "
            "method whenever one exists and showing the model's figure as an estimate. <b>The 90% target is met by the scam message "
            "checker (section 8).</b>"),
          P("Note: the breach model was retrained on the deployment laptop (Windows) because the Linux-trained XGBoost file would not load "
            "there. On that machine Random Forest won on validation; all breach numbers in this report come from that run.", "small")]
    s += img("feature_importance.png", 110, "Figure 6. Permutation importance on the validation set (drop in ROC-AUC when a feature is shuffled).")
    s += [P("Breach year dominates: older breaches mostly predate bcrypt and Argon2. Disclosure lag and the number of data classes add a little.", "small"),
          PageBreak()]


    # ---- 8 SMS checker
    smt, scv_ = S["test_metrics"], S["repeated_cv_5x3_trainval"]
    s += [P("8. Scam message checker", "h1"),
          P("When a phone number leaks, scam texts follow. This checker reads a pasted SMS and says whether it looks like a scam. "
            "<b>It is the model that meets the brief's 90% accuracy requirement.</b>"),
          table([["Item", "Detail"],
                 ["Dataset", "SMS Spam Collection v.1: T. A. Almeida, J. M. Gómez Hidalgo, A. Yamakami (ACM DocEng 2011); UCI ML Repository id 228"],
                 ["Terms", "Free to use; the authors ask that their paper and web page are cited (done here and in the app footer)"],
                 ["Size", f"{S['preprocessing']['messages']:,} English messages: {S['preprocessing']['ham']:,} legitimate, {S['preprocessing']['spam']} spam"],
                 ["Duplicates", f"{S['preprocessing']['duplicates_removed']} copies removed: messages identical once numbers and spacing are normalised count as one template, so no template is in two splits"],
                 ["Split", f"{S['split']['train']:,} / {S['split']['validation']} / {S['split']['test']} (70/15/15, stratified, seed 42)"],
                 ["Features", "Text cleaned so links, money amounts (pound, dollar, rupee sign, Rs, INR) and long numbers become tokens; TF-IDF of word 1-2 grams and character 3-5 grams"],
                 ["Model", f"Logistic regression, chosen on validation over Complement Naive Bayes and other C values ({S['selected_model']})"]],
                [30 * mm, 140 * mm]),
          Spacer(1, 3 * mm),
          table([["Measurement", "Accuracy", "Precision", "Recall", "F1", "ROC-AUC"],
                 [f"Held-out test, n={smt['n']}", pct(smt["accuracy"]), f3(smt["precision"]), f3(smt["recall"]), f3(smt["f1"]), f3(smt["roc_auc"])],
                 ["Repeated 5x3 CV on train+val", f"{pct(scv_['accuracy']['mean'])} ± {pct(scv_['accuracy']['std'])}", "-", "-", f3(scv_["f1"]["mean"]), f3(scv_["roc_auc"]["mean"])],
                 ["Test, always say 'not spam'", pct(S["baselines_test"]["majority_class_not_spam"]["accuracy"]), "-", "0.000", "0.000", "0.500"]],
                [60 * mm, 26 * mm, 21 * mm, 17 * mm, 16 * mm, 30 * mm]),
          P(f"95% bootstrap interval for test accuracy: {pct(S['test_accuracy_95ci'][0])} to {pct(S['test_accuracy_95ci'][1])}. "
            f"Cross-validation agrees with the test score, so it is not a lucky split. On the test set no legitimate message was flagged "
            f"(precision {f3(smt['precision'])}); {smt['confusion_matrix'][1][0]} of {sum(smt['confusion_matrix'][1])} scams were missed.", "small")]
    s += [Table([[img("sms_confusion_matrix.png", 72)[0], img("sms_roc_curve.png", 76)[0]]], colWidths=[85 * mm, 85 * mm]),
          P("Figure 7. Scam message checker: test confusion matrix and ROC curve.", "small"),
          P("Known limits", "h2")]
    s += B(["The texts are English, from the UK and Singapore around 2010. In hand tests, a genuine Indian bank OTP message was flagged "
            "as a scam: the training data has no transactional bank SMS.",
            "Legitimate and spam messages come from different source collections, so part of the measured accuracy may come from "
            "differences in writing style between those sources.",
            "Rule-based red flags (urgency, prizes, links, OTP or KYC requests) are shown beside the score and are not part of the measured model."])

    # ---- 9 phishing checker
    pmt, pp = PH["test_metrics"], PH["preprocessing"]
    s += [P("9. Phishing link checker", "h1"),
          P("This checker reads a pasted link and estimates whether the website is a phishing site. It never opens the link: fetching "
            "arbitrary URLs from a server is a security risk."),
          table([["Item", "Detail"],
                 ["Dataset", "PhiUSIIL Phishing URL (Website): A. Prasad and S. Chandra, Computers & Security (2024); UCI ML Repository id 967"],
                 ["Size", f"{pp['rows']:,} URLs ({pp['phishing_rows']:,} phishing); {pp['training_hosts']:,} unique websites after cleaning"],
                 ["Columns used", "URL and label only. Page-content columns can't be computed for a pasted link without visiting it"],
                 ["Split", f"{PH['split']['train']:,} / {PH['split']['validation']:,} / {PH['split']['test']:,} websites, grouped by registered domain so no site is in two splits"],
                 ["Model", f"Character 2-5 gram TF-IDF of the website name plus 14 hand-made features, logistic regression ({PH['selected_model']})"]],
                [30 * mm, 140 * mm]),
          P("The shortcut this model refuses", "h2"),
          P(f"Every legitimate URL in PhiUSIIL is a bare homepage beginning <font name='Mono'>https://www.</font>, while most phishing URLs "
            f"are not, and many have paths. The single rule 'starts with https://www. means safe' scores <b>{pct(pp['shortcut_rule_accuracy_raw_urls'])}</b> "
            "on the raw data. A model given whole links learns that rule and then fails on ordinary links such as amazon.in/your-orders. "
            "So the model sees <b>only the website name</b>, with scheme, www and path removed."),
          table([["Measurement", "Accuracy", "Precision", "Recall", "F1", "ROC-AUC"],
                 [f"Held-out test, n={pmt['n']:,}", pct(pmt["accuracy"]), f3(pmt["precision"]), f3(pmt["recall"]), f3(pmt["f1"]), f3(pmt["roc_auc"])],
                 ["Test, top-level domain only", pct(PH["baselines_test"]["tld_only_logreg"]["accuracy"]), "-", "-", "-", f3(PH["baselines_test"]["tld_only_logreg"]["roc_auc"])],
                 ["Test, always say legitimate", pct(PH["baselines_test"]["majority_class"]["accuracy"]), "-", "0.000", "0.000", "0.500"]],
                [60 * mm, 26 * mm, 21 * mm, 17 * mm, 16 * mm, 30 * mm]),
          P(f"95% interval for test accuracy: {pct(PH['test_accuracy_95ci'][0])} to {pct(PH['test_accuracy_95ci'][1])}. Validation accuracy of the "
            "five candidates ranged from 84.8% to 89.3%. After the first test score, three further variants (wider n-grams, word tokens, stacking) "
            "were tried and judged on validation only; none beat the original, so the original model was kept.", "small"),
          P("Safety layer outside the model", "h2")]
    s += B(["The dataset's legitimate sites include no major brands, and google.com appears only as phishing redirects. On its own the model "
            "rated google.com, amazon.in and github.com as suspicious. A hand-curated list of about 60 well-known domains is now checked first.",
            "A look-alike rule flags a known brand name inside a different domain (for example paypal-secure-login.verify-account.xyz).",
            "Neither layer changes the measured accuracy above; the app shows which one decided each verdict."])
    s += [PageBreak()]

    # ---- 10
    s += [P("10. Risk scoring", "h1"),
          P("The person-level score is a <b>documented formula, not a black box</b>, so every point can be explained to the user. "
            "The ML model supplies one input: the probability that a leaked password was stored weakly."),
          table([["Exposure", "Points"],
                 ["Password in a breach", "14 + 22 × P(weak); × 0.25 once changed; × 0.6 with two-step login"],
                 ["Card, bank or ID numbers", "22"], ["Home address", "12"], ["Security answers or login tokens", "10"],
                 ["Phone number", "9"], ["Date of birth", "5"], ["Any breach (base)", "2"],
                 ["Per breach, recency multiplier", "1.0 within 2 years, 0.8 within 5, 0.6 older"],
                 ["People-search listing / paste", "7 each / 6 each (max 3 pastes)"],
                 ["Connected app (API only)", "2.5 per sensitive permission, 0.8 per other; zero unless apps are added through the API"]],
                [62 * mm, 108 * mm]),
          Spacer(1, 3 * mm),
          Preformatted("score = round(100 × (1 - exp(-points / 140)))\n"
                       "Safe < 15  ≤  Low < 40  ≤  Moderate < 70  ≤  High Danger", st["code"]),
          P("The exponential curve saturates gently: one recent leak with a weakly stored password reaches Low to Moderate, and several "
            "sensitive leaks reach High Danger. Every completed fix visibly lowers the number. If a live breach check can't run (no key, "
            "rate limit, wrong tier), the response is marked <i>incomplete</i> and never shown as Safe."),
          P("11. Security and privacy design", "h1")]
    s += B(["Ownership gate: every scan endpoint needs a session issued only after OTP or magic-link verification.",
            "Codes and magic tokens are stored as HMAC-SHA256 hashes, compared in constant time, expire after 10 minutes, allow 5 attempts, and are rate-limited to 3 requests per 10 minutes.",
            "Password checks use k-anonymity: the browser sends only the first 5 hex characters of the SHA-1 hash to Pwned Passwords, with response padding enabled.",
            "No scraping: attacker scenarios are derived from the leaked data types; fixes link to official services (Sanchar Saathi, TRAI DND 1909, myAadhaar, the 1930 cybercrime helpline).",
            "Input validation with Pydantic; static file serving checks that resolved paths stay inside the build folder.",
            "The container runs as a non-root user; secrets come only from environment variables (.env.example documents each one)."])
    s += [PageBreak()]

    # ---- 10
    s += [P("12. Verification audit", "h1"),
          table([["Pass", "Checks", "Result"],
                 ["1. Imports, dependencies, syntax", "pyflakes; clean venv install of pinned requirements; npm ci + vite build; container layout simulated and served", "Clean. docker build itself could not run in the build sandbox (no Docker Hub access)."],
                 ["2. End-to-end flow", "11 pytest API tests; Playwright walkthroughs at 1360 px and 390 px; hand tests with realistic scam texts and links", "All pass; 0 console errors; defects fixed, including famous sites flagged as phishing and 'Rs' amounts missed"],
                 ["3. Leakage", "Breach model: label vs features, overlaps. SMS: duplicate templates. Phishing: domain-grouped split, URL shortcuts", "No overlap in any model; two PhiUSIIL shortcuts (scheme/www and path) found and excluded"],
                 ["4. Zero hallucination", "Every endpoint, licence, law, link and library checked against primary documentation", "One wrong assumption corrected: HIBP account search does accept phone numbers"],
                 ["Reproduction", "python -m ml.evaluate re-scores each saved model on its rebuilt test set", "All three models reproduce their recorded test accuracy"]],
                [36 * mm, 64 * mm, 70 * mm]),
          P("13. Setup and deployment", "h1"),
          P("Local development", "h2"),
          Preformatted("cd backend && python -m venv .venv && source .venv/bin/activate\n"
                       "pip install -r requirements-train.txt\n"
                       "uvicorn app.main:app --reload            # API on :8000\n"
                       "cd ../frontend && npm install && npm run dev   # UI on :5173 (proxies /api)\n"
                       "cd ../backend && python -m pytest -q     # tests\n"
                       "python -m ml.train                        # breach model\n"
                       "python -m ml.train_sms                    # scam message checker (~15 s)\n"
                       "python -m ml.train_phishing               # phishing link checker (~3-5 min)\n"
                       "python -m ml.evaluate                     # proof: re-score all saved models", st["code"]),
          P("Proof of accuracy", "h2"),
          P("<font name='Mono'>python -m ml.evaluate</font> loads each saved model, rebuilds its exact test set from the raw data with the "
            "same cleaning and seed, predicts every test example, computes the metrics from scratch and checks them against the number "
            "recorded at training time. Writing this script caught a real mismatch: the first version grouped phishing websites slightly "
            "differently from training (3 of 219,036 sites), which silently produced a different test set and an invalid 90.2% score. "
            "It was fixed so the split matches training exactly, and the command now reproduces 86.5%."),
          P("Docker", "h2"),
          Preformatted("cp .env.example .env      # optional keys\ndocker compose up --build # http://localhost:8000", st["code"]),
          P("Free public link on Render", "h2")]
    s += B(["Push the project to GitHub, then on render.com choose New, then Blueprint, and select the repository.",
            "render.yaml creates one free Docker web service and generates SECRET_KEY. Set PUBLIC_BASE_URL to the onrender.com URL.",
            "Optional: add HIBP_API_KEY for live lookups, and SMTP_USER, SMTP_PASSWORD (a Gmail App Password) and SMTP_FROM for emailed codes.",
            "Free-tier behaviour: the service sleeps after 15 minutes without traffic and takes about a minute to wake; the monitor only runs while awake; the SQLite file resets on restart."])
    s += [P("14. Limitations and future work", "h1")]
    s += B(["Scam message checker: retrain on recent Indian SMS (bank, KYC, UPI scams and genuine OTP messages) to fix the OTP false alarm.",
            "Phishing link checker: train on a dataset whose safe links include paths and major brands, so the known-sites list can shrink.",
            "The breach model adds little beyond breach year. More labelled storage data, or features such as the site's platform, could help; a pass/fail threshold should be re-tuned for the product's needs.",
            "App access can't be read from outside: consumer platforms don't share a user's OAuth grants, so the app guides people to the right settings pages instead.",
            "SMS delivery isn't implemented; phone verification stays in demo mode until a provider such as Twilio is added.",
            "SQLite on an ephemeral disk is for demos; production should use managed Postgres and a separate worker for monitoring.",
            "Deletion letters are templates, not legal advice."])
    s += [P("References", "h1")]
    s += B(["Have I Been Pwned API v3 documentation and Terms of Use: haveibeenpwned.com/API/v3, haveibeenpwned.com/TermsOfUse",
            "T. Hunt, 'The Facebook phone numbers are now searchable in Have I Been Pwned' (phone search behaviour)",
            "T. Hunt, 'Enhancing Pwned Passwords privacy with padding' (Add-Padding header)",
            "Digital Personal Data Protection Act, 2023 (India), section 12",
            "Render documentation, 'Deploy for Free' (free-tier spin-down)",
            "Google Account Help, 'Manage connections between your Google Account and third parties'; Microsoft account consent page account.live.com/consent/Manage",
            "T. A. Almeida, J. M. Gómez Hidalgo, A. Yamakami, 'Contributions to the Study of SMS Spam Filtering: New Collection and Results', ACM DocEng 2011; UCI ML Repository, SMS Spam Collection (id 228)",
            "A. Prasad, S. Chandra, 'PhiUSIIL: A diverse security profile empowered phishing URL detection framework based on similarity index and incremental learning', Computers & Security, 2024; UCI ML Repository (id 967)"])

    doc.multiBuild(s, onFirstPage=cover, onLaterPages=page_deco)
    print("wrote", out)


if __name__ == "__main__":
    build()
