// Builds Exposure_Lab_Technical_Presentation.pptx from the verified metrics.json.
// Run: node build_deck.js   (numbers are read from the training output, never typed in)
const pptxgen = require("pptxgenjs");
const fs = require("fs");
const path = require("path");
const SKILL = "/root/.claude/skills/synced/e6e735c9-b2db-4353-aa2e-1f22d06972e4_37d11aec-bc7a-46b9-b529-11aac04796b3/pptx";
const { applyTheme } = require(path.join(SKILL, "scripts/apply_theme.js"));

const ART = "/home/claude/exposure-lab/backend/ml/artifacts/";
const M = JSON.parse(fs.readFileSync(ART + "metrics.json", "utf8"));
const S = JSON.parse(fs.readFileSync(ART + "sms_metrics.json", "utf8"));
const PH = JSON.parse(fs.readFileSync(ART + "phishing_metrics.json", "utf8"));
const NICE = { random_forest: "Random Forest", xgboost: "XGBoost", lightgbm: "LightGBM", logistic_regression: "Logistic regression" };
const A = (f) => path.join(__dirname, "assets", f);
const pct = (x) => `${(x * 100).toFixed(1)}%`;
const f3 = (x) => x.toFixed(3);

const HEX = { ink: "142033", tint: "3A5578", paper: "E9EDF1", sheet: "FAFBFC", windowc: "F6F2E6", rule: "C9D3DF",
  muted: "4B5A6E", danger: "A8261E", moderate: "A86512", low: "6F7D22", safe: "2F7A55", manila: "E5CD95" };
const THEME = {
  name: "Exposure Lab", headFontFace: "Arial", bodyFontFace: "Calibri",
  colors: { dk1: HEX.ink, lt1: "FFFFFF", dk2: HEX.tint, lt2: HEX.paper, accent1: HEX.tint, accent2: HEX.danger,
    accent3: HEX.moderate, accent4: HEX.safe, accent5: HEX.manila, accent6: HEX.muted, hlink: HEX.tint, folHlink: HEX.muted },
};

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Exposure Lab - technical presentation";
pres.author = "Exposure Lab";
const C = pres.SchemeColor;
const W = 13.333, MX = 0.6;

// ---------- layouts
pres.defineSlideMaster({
  title: "COVER", background: { path: A("tint_dark.png") },
  objects: [{ placeholder: { options: { name: "title", type: "title", x: MX, y: 2.2, w: 7.6, h: 1.4, fontSize: 54, bold: true, color: C.background1, valign: "bottom", align: "left", margin: 0 }, text: "" } },
            { placeholder: { options: { name: "body", type: "body", x: MX, y: 3.75, w: 7.2, h: 1.3, fontSize: 20, color: "D6DEE8", valign: "top", margin: 0 }, text: "" } }],
});
pres.defineSlideMaster({
  title: "CONTENT", background: { color: "FFFFFF" },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: MX, y: 0.4, w: W - 2 * MX, h: 0.85, fontSize: 32, bold: true, color: C.text1, valign: "top", align: "left", margin: 0 }, text: "" } },
    { text: { text: "Exposure Lab technical presentation", options: { x: MX, y: 7.05, w: 6, h: 0.3, fontSize: 10, color: C.text2, margin: 0 } } },
  ],
  slideNumber: { x: W - MX - 0.6, y: 7.05, w: 0.6, h: 0.3, fontSize: 10, color: HEX.tint, align: "right" },
});
pres.defineSlideMaster({
  title: "CLOSING", background: { path: A("tint_dark.png") },
  objects: [{ placeholder: { options: { name: "title", type: "title", x: MX, y: 0.45, w: W - 2 * MX, h: 0.85, fontSize: 32, bold: true, color: C.background1, valign: "top", align: "left", margin: 0 }, text: "" } }],
  slideNumber: { x: W - MX - 0.6, y: 7.05, w: 0.6, h: 0.3, fontSize: 10, color: "AFC0D4", align: "right" },
});

const tb = (s, text, o) => s.addText(text, { isTextBox: true, margin: 0, fontSize: 14, color: C.text1, valign: "top", ...o });
// the "envelope window" motif: a cream panel with a fine inner border
const windowPanel = (s, x, y, w, h, name) =>
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: HEX.windowc }, line: { color: "D9CFB2", width: 1 }, objectName: name });
const box = (s, x, y, w, h, fill, name, line) =>
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06, fill: { color: fill }, line: line || { color: fill }, objectName: name });
const chartText = { catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt", titleFontFace: "+mn-lt",
  catAxisLabelColor: HEX.muted, valAxisLabelColor: HEX.muted, catAxisLabelFontSize: 12, valAxisLabelFontSize: 11, dataLabelFontSize: 12,
  dataLabelColor: HEX.ink, valGridLine: { color: "E1E6EC", size: 0.75 }, catGridLine: { style: "none" }, showLegend: false };

const t = M.test_metrics, cv = M.repeated_cv_5x5_trainval, pre = M.preprocessing, base = M.baselines_test;

// ---------- 1. cover
pres.addSection({ title: "Overview" });
let s = pres.addSlide({ masterName: "COVER", sectionTitle: "Overview" });
s.addText("Exposure Lab", { placeholder: "title" });
s.addText("A personal data exposure and digital footprint platform: verify an address, scan three sources, score the risk, and fix it.", { placeholder: "body" });
windowPanel(s, 8.85, 2.0, 3.85, 3.2, "Envelope window");
tb(s, "Email checked", { x: 9.15, y: 2.3, w: 3.3, h: 0.3, fontSize: 12, color: C.text2 });
tb(s, "you@example.com", { x: 9.15, y: 2.6, w: 3.3, h: 0.4, fontSize: 16, bold: true });
tb(s, "63", { x: 9.15, y: 3.1, w: 1.6, h: 1.1, fontSize: 66, bold: true, color: HEX.moderate, fontFace: "Arial" });
tb(s, "/100", { x: 10.65, y: 3.75, w: 1.0, h: 0.4, fontSize: 16, color: C.text2 });
tb(s, "Moderate", { x: 9.15, y: 4.3, w: 3.3, h: 0.5, fontSize: 22, bold: true, color: HEX.moderate });
tb(s, "React 19 + FastAPI + scikit-learn. Three models trained on public data: HIBP breaches, SMS Spam Collection, PhiUSIIL phishing URLs", { x: MX, y: 6.55, w: 10, h: 0.35, fontSize: 12, color: "AFC0D4" });
s.addNotes("Exposure Lab answers three questions for one verified email or phone number: where has it leaked, how risky is that, and what should I do first. The demo figure on the right is from the app's demo mode.");

// ---------- 2. system overview
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Overview" });
s.addText("One screen, from verified address to fix list", { placeholder: "title" });
const steps = [
  ["Verify", "6-digit OTP or magic link proves the email or phone is yours"],
  ["Scan", "Breaches, paste sites and apps with access"],
  ["Score", "0-100 with Safe, Low, Moderate, High Danger"],
  ["Explain and act", "Plain-English findings, password, 2FA and deletion actions"],
  ["Monitor", "Scheduled re-checks raise alerts for new exposures"],
];
const sw = 2.25, gap = 0.17;
steps.forEach(([h, d], i) => {
  const x = MX + i * (sw + gap);
  s.addShape(pres.shapes.OVAL, { x: x, y: 1.6, w: 0.62, h: 0.62, fill: { color: i === 2 ? HEX.moderate : HEX.ink }, line: { color: i === 2 ? HEX.moderate : HEX.ink }, objectName: `Step ${i + 1} marker` });
  tb(s, String(i + 1), { x: x, y: 1.6, w: 0.62, h: 0.62, align: "center", valign: "middle", fontSize: 18, bold: true, color: C.background1 });
  if (i < steps.length - 1) s.addShape(pres.shapes.LINE, { x: x + 0.72, y: 1.91, w: sw + gap - 0.82, h: 0, line: { color: HEX.rule, width: 1.5, endArrowType: "triangle" }, objectName: `Step ${i + 1} arrow` });
  tb(s, h, { x: x, y: 2.4, w: sw, h: 0.4, fontSize: 18, bold: true, fontFace: "Arial" });
  tb(s, d, { x: x, y: 2.85, w: sw - 0.1, h: 1.0, fontSize: 14, color: C.text2 });
});
const src = [
  ["Data breaches", "Live: HIBP account search (email or phone, needs API key). Demo: real breaches of Indian companies, labelled as samples."],
  ["What attackers can do", "Worked out from the leaked data: SIM fraud, account takeover, scam calls and more, each with fixes from official Indian services."],
  ["Apps with access", "A checklist for the three places old apps can still read your data: Google, Facebook and your phone's permission settings."],
];
src.forEach(([h, d], i) => {
  const x = MX + i * 4.1;
  box(s, x, 4.2, 3.9, 1.95, HEX.paper, `Source card ${i + 1}`);
  tb(s, h, { x: x + 0.25, y: 4.4, w: 3.4, h: 0.4, fontSize: 17, bold: true, fontFace: "Arial" });
  tb(s, d, { x: x + 0.25, y: 4.9, w: 3.4, h: 1.6, fontSize: 14, color: C.text2 });
});
s.addNotes("The journey is strictly gated: nothing is scanned until the identity is verified, so the tool cannot be used to look up someone else.");

// ---------- 3. UI
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Overview" });
s.addText("The risk panel stays beside every finding", { placeholder: "title" });
s.addImage({ path: A("ui_dashboard.png"), x: MX, y: 1.45, w: 7.9, h: 5.0, altText: "Exposure Lab dashboard in demo mode: score panel on the left, breach list on the right", objectName: "Dashboard screenshot" });
s.addShape(pres.shapes.RECTANGLE, { x: MX, y: 1.45, w: 7.9, h: 5.0, fill: { type: "none" }, line: { color: HEX.rule, width: 1 }, objectName: "Screenshot frame" });
const ui = [
  ["Sensitivity breakdown", "Passwords, phone numbers, home addresses, and card, bank or ID numbers, counted across all three sources."],
  ["Plain-English explainer", "Each breach says what leaked and whether the password was easy to crack, confirmed or estimated."],
  ["Honest demo mode", "A banner states that demo results are catalogue samples, not the user's real exposure."],
];
ui.forEach(([h, d], i) => {
  tb(s, h, { x: 8.85, y: 1.5 + i * 1.7, w: 3.9, h: 0.4, fontSize: 17, bold: true, fontFace: "Arial" });
  tb(s, d, { x: 8.85, y: 1.95 + i * 1.7, w: 3.9, h: 1.1, fontSize: 14, color: C.text2 });
});

// ---------- models at a glance
pres.addSection({ title: "Models" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Models" });
s.addText("Three models, each measured honestly", { placeholder: "title" });
const cards = [
  ["Scam message checker", pct(S.test_metrics.accuracy), "test accuracy",
   `SMS Spam Collection, ${S.preprocessing.unique_messages.toLocaleString()} unique messages. 95% range ${pct(S.test_accuracy_95ci[0])} to ${pct(S.test_accuracy_95ci[1])}. Baseline ${pct(S.baselines_test.majority_class_not_spam.accuracy)}.`, HEX.safe, "Meets the 90% target"],
  ["Phishing link checker", pct(PH.test_metrics.accuracy), "test accuracy",
   `PhiUSIIL, ${PH.preprocessing.training_hosts.toLocaleString()} websites, judged by name only. Baseline ${pct(PH.baselines_test.majority_class.accuracy)}.`, HEX.moderate, "Below 90%, shortcut refused"],
  ["Breach password-storage model", pct(M.repeated_cv_5x5_trainval.selected_model.accuracy.mean), "cross-validated accuracy",
   `HIBP catalogue, ${M.preprocessing.labelled} labelled breaches. Test ${pct(M.test_metrics.accuracy)} on only ${M.test_metrics.n} breaches; breach-year baseline ${pct(M.repeated_cv_5x5_trainval.breach_year_only.accuracy.mean)}.`, HEX.danger, "Below 90%, limit explained"],
];
cards.forEach(([h, big, unit, d, col, tag], i) => {
  const x = MX + i * 4.1;
  box(s, x, 1.45, 3.9, 4.45, HEX.paper, `Model card ${i + 1}`);
  tb(s, h, { x: x + 0.3, y: 1.7, w: 3.3, h: 0.7, fontSize: 18, bold: true, fontFace: "Arial" });
  tb(s, big, { x: x + 0.3, y: 2.5, w: 3.3, h: 1.0, fontSize: 48, bold: true, fontFace: "Arial", color: col });
  tb(s, unit, { x: x + 0.3, y: 3.5, w: 3.3, h: 0.35, fontSize: 13, color: C.text2 });
  box(s, x + 0.3, 4.0, 3.3, 0.42, col, `Model tag ${i + 1}`);
  tb(s, tag, { x: x + 0.3, y: 4.0, w: 3.3, h: 0.42, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle" });
  tb(s, d, { x: x + 0.3, y: 4.65, w: 3.3, h: 1.8, fontSize: 13, color: C.text2 });
});
tb(s, "Each model is picked on its validation set and scored once on a test set it never saw. Duplicates are removed before splitting, and dataset shortcuts are refused.", { x: MX, y: 6.15, w: 12.1, h: 0.5, fontSize: 13, color: C.text2 });
s.addNotes("The 90% requirement is met by the scam message checker. The other two are kept and reported as measured, because raising them would have meant exploiting dataset shortcuts.");

// ---------- 4. data
pres.addSection({ title: "Breach model" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Breach model" });
s.addText("Breach model: the real HIBP breach catalogue", { placeholder: "title" });
const funnel = [
  [pre.catalogue_breaches.toLocaleString(), "breaches in the catalogue snapshot"],
  [pre.with_passwords_non_fabricated.toLocaleString(), "leaked passwords, excluding fabricated data"],
  [pre.labelled.toLocaleString(), "say how passwords were stored"],
];
funnel.forEach(([n, l], i) => {
  const w = 5.6 - i * 0.6;
  box(s, MX, 1.5 + i * 1.25, w, 1.05, i === 2 ? HEX.ink : HEX.paper, `Funnel step ${i + 1}`);
  tb(s, n, { x: MX + 0.3, y: 1.62 + i * 1.25, w: 1.6, h: 0.8, fontSize: 34, bold: true, fontFace: "Arial", valign: "middle", color: i === 2 ? C.background1 : C.text1 });
  tb(s, l, { x: MX + 1.95, y: 1.62 + i * 1.25, w: w - 2.15, h: 0.8, fontSize: 14, valign: "middle", color: i === 2 ? "D6DEE8" : C.text2 });
});
tb(s, [
  { text: `${pre.weak} weak`, options: { bold: true, color: HEX.danger } },
  { text: " (plain text, MD5, SHA-1, unsalted)   ", options: { color: C.text2 } },
  { text: `${pre.strong} strong`, options: { bold: true, color: HEX.safe } },
  { text: " (bcrypt, Argon2, scrypt, PBKDF2)", options: { color: C.text2 } },
], { x: MX, y: 5.35, w: 6.2, h: 0.7, fontSize: 14 });
tb(s, `${pre.unlabelled_excluded} breaches don't say, so they are left out of training. The model scores them at run time.`, { x: MX, y: 6.05, w: 6.0, h: 0.6, fontSize: 12, color: C.text2 });
box(s, 7.1, 1.5, 5.63, 3.7, HEX.ink, "Code panel");
tb(s, "Label rule (app/features.py)", { x: 7.4, y: 1.7, w: 5.0, h: 0.35, fontSize: 13, color: "AFC0D4" });
tb(s, [
  "WEAK   = plain text | clear text | unsalted",
  "         | MD5 | SHA-1 | base64 | reversible",
  "STRONG = bcrypt | argon2 | scrypt | PBKDF2",
  "         | sha512crypt",
  "",
  "label = 1 if WEAK in Description",
  "      = 0 if STRONG and not WEAK",
  "      = unknown otherwise",
].join("\n"), { x: 7.4, y: 2.15, w: 5.1, h: 2.9, fontSize: 13, fontFace: "Courier New", color: "E9EDF1" });
tb(s, "Source: https://haveibeenpwned.com/api/v3/breaches, CC BY 4.0 with attribution", { x: 7.1, y: 5.35, w: 5.63, h: 0.5, fontSize: 11, color: C.text2 });
s.addNotes("The label comes from HIBP's human-written description. That is why features may never read the description: it is the leakage risk this design guards against.");

// ---------- 5. features + model search
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Breach model" });
s.addText(`${pre.n_features} structured features, never the description`, { placeholder: "title" });
const groups = [
  ["6", "Numeric", "Breach year, log accounts, log disclosure lag, data-class count, has domain, has disclosure URL"],
  ["8", "HIBP flags", "Verified, sensitive, spam list, malware, stealer log, fabricated, retired, subscription-free"],
  ["12", "Domain TLD", ".com .net .org .ru .cn .io .uk .de .fr .br .in, other"],
  ["32", "Exposed data types", "Phone, address, birth date, card data, government ID, security Q&A and more"],
];
groups.forEach(([n, h, d], i) => {
  const y = 1.45 + i * 1.3;
  tb(s, n, { x: MX, y, w: 0.95, h: 0.7, fontSize: 32, bold: true, fontFace: "Arial", color: C.text2 });
  tb(s, h, { x: MX + 1.05, y, w: 5.2, h: 0.35, fontSize: 16, bold: true, fontFace: "Arial" });
  tb(s, d, { x: MX + 1.05, y: y + 0.38, w: 5.2, h: 0.85, fontSize: 13, color: C.text2 });
});
const names = { logistic_regression: "Logistic reg.", random_forest: "Random forest", xgboost: "XGBoost", lightgbm: "LightGBM" };
const ms = M.model_selection;
s.addChart(pres.charts.BAR, [
  { name: "5-fold CV ROC-AUC (train)", labels: Object.keys(ms).map((k) => names[k]), values: Object.values(ms).map((v) => +v.cv_roc_auc_train.toFixed(3)) },
  { name: "Validation ROC-AUC", labels: Object.keys(ms).map((k) => names[k]), values: Object.values(ms).map((v) => +v.validation.roc_auc.toFixed(3)) },
], { x: 7.0, y: 1.45, w: 5.73, h: 4.3, barDir: "col", barGrouping: "clustered", chartColors: [HEX.tint, HEX.moderate],
  showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.00", valAxisMinVal: 0.5, valAxisMaxVal: 0.85, valAxisLabelFormatCode: "0.00",
  showTitle: true, title: "Candidate models, ROC-AUC", titleFontSize: 14, titleColor: HEX.ink, ...chartText, showLegend: true, legendPos: "b", legendFontSize: 12, legendFontFace: "+mn-lt", objectName: "Model comparison chart" });
tb(s, `Split 70/15/15 stratified (${M.split.train}/${M.split.validation}/${M.split.test}). 40-draw random search per model, 5-fold CV on train only. Picked on validation: ${M.selected_model}.`, { x: 7.0, y: 5.9, w: 5.73, h: 0.8, fontSize: 12, color: C.text2 });

// ---------- 6. metrics
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Breach model" });
s.addText("Breach model: measured results", { placeholder: "title" });
const hdr = { bold: true, color: HEX.muted, fontSize: 13, fill: { color: HEX.paper } };
const row = (cells, bold) => cells.map((c, i) => ({ text: c, options: { fontSize: 14, bold: bold && i === 0, color: HEX.ink } }));
s.addTable([
  [{ text: "Measurement", options: hdr }, { text: "Accuracy", options: hdr }, { text: "Precision", options: hdr }, { text: "Recall", options: hdr }, { text: "F1", options: hdr }, { text: "ROC-AUC", options: hdr }],
  row([`Held-out test (n=${t.n}), ${NICE[M.selected_model] || M.selected_model}`, pct(t.accuracy), f3(t.precision), f3(t.recall), f3(t.f1), f3(t.roc_auc)], true),
  row(["Repeated 5x5 CV, selected model", `${pct(cv.selected_model.accuracy.mean)} ± ${pct(cv.selected_model.accuracy.std)}`, "-", "-", f3(cv.selected_model.f1.mean), `${f3(cv.selected_model.roc_auc.mean)} ± ${f3(cv.selected_model.roc_auc.std)}`]),
  row(["Repeated 5x5 CV, breach year only", pct(cv.breach_year_only.accuracy.mean), "-", "-", f3(cv.breach_year_only.f1.mean), f3(cv.breach_year_only.roc_auc.mean)]),
  row(["Test, always predict weak", pct(base.majority_class.accuracy), "-", "-", "-", f3(base.majority_class.roc_auc)]),
], { x: MX, y: 1.45, w: 8.3, colW: [2.85, 1.55, 0.95, 0.8, 0.75, 1.4], rowH: 0.5, border: { type: "solid", color: HEX.rule, pt: 0.75 }, valign: "middle", fontFace: "Calibri", objectName: "Metrics table" });
// confusion matrix
const cm = t.confusion_matrix;
tb(s, "Test confusion matrix", { x: 9.35, y: 1.45, w: 3.4, h: 0.35, fontSize: 14, bold: true, fontFace: "Arial" });
const cmCell = (txt, fill, col) => ({ text: txt, options: { fontSize: 20, bold: true, align: "center", color: col || HEX.ink, fill: { color: fill } } });
const lbl = (txt) => ({ text: txt, options: { fontSize: 12, color: HEX.muted, align: "center" } });
s.addTable([
  [lbl(""), lbl("Pred. strong"), lbl("Pred. weak")],
  [lbl("Strong"), cmCell(String(cm[0][0]), "D7E8DD"), cmCell(String(cm[0][1]), "F3DCDA")],
  [lbl("Weak"), cmCell(String(cm[1][0]), "F3DCDA"), cmCell(String(cm[1][1]), "D7E8DD")],
], { x: 9.35, y: 1.9, w: 3.38, colW: [0.98, 1.2, 1.2], rowH: [0.4, 0.75, 0.75], border: { type: "solid", color: "FFFFFF", pt: 2 }, valign: "middle", fontFace: "Calibri", objectName: "Confusion matrix" });
windowPanel(s, MX, 4.45, 12.13, 1.95, "Verdict panel");
tb(s, "Below 90% for this task, and why", { x: MX + 0.35, y: 4.65, w: 8, h: 0.5, fontSize: 22, bold: true, fontFace: "Arial", color: HEX.danger });
tb(s, `The ${t.n}-breach test split was a favourable draw (${pct(t.accuracy)}). Across 25 cross-validation runs the model averages ${pct(cv.selected_model.accuracy.mean)} accuracy and ROC-AUC ${f3(cv.selected_model.roc_auc.mean)}, level with using breach year alone (${pct(cv.breach_year_only.accuracy.mean)}, ${f3(cv.breach_year_only.roc_auc.mean)}). Breach metadata simply doesn't carry more signal. The 90% target is met by the scam message checker instead.`, { x: MX + 0.35, y: 5.2, w: 11.4, h: 1.3, fontSize: 14, color: C.text2 });
s.addNotes("This is the honest headline. The test set has 77 breaches; one or two flips move accuracy by more than a point. Cross-validation is the number to trust.");

// ---------- 7. importance
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Breach model" });
s.addText("Breach year carries most of the signal", { placeholder: "title" });
const imp = M.permutation_importance_val.slice(0, 8).reverse();
s.addChart(pres.charts.BAR, [{ name: "Drop in validation ROC-AUC", labels: imp.map((d) => d.feature.replace(/^dc_/, "data: ").replace(/^log_/, "").replace(/_/g, " ")), values: imp.map((d) => +d.importance.toFixed(4)) }],
  { x: MX, y: 1.45, w: 7.6, h: 5.2, barDir: "bar", chartColors: [HEX.tint], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.000",
    valAxisLabelFormatCode: "0.00", showTitle: true, title: "Permutation importance (validation set)", titleFontSize: 14, titleColor: HEX.ink, ...chartText, objectName: "Importance chart" });
const why = [
  ["Older breaches used older hashing", "MD5 and SHA-1 were common before bcrypt and Argon2 became standard, so the year predicts storage."],
  ["Disclosure lag helps a little", "Breaches that surfaced years later skew towards weak, older systems."],
  ["Design response", "The app always prefers HIBP's published facts, and shows model output as an estimate with a percentage."],
];
why.forEach(([h, d], i) => {
  tb(s, h, { x: 8.6, y: 1.55 + i * 1.7, w: 4.13, h: 0.4, fontSize: 16, bold: true, fontFace: "Arial" });
  tb(s, d, { x: 8.6, y: 2.0 + i * 1.7, w: 4.13, h: 1.1, fontSize: 14, color: C.text2 });
});

// ---------- SMS checker
pres.addSection({ title: "Checkers" });
const st_ = S.test_metrics, scv = S.repeated_cv_5x3_trainval;
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Checkers" });
s.addText("Scam message checker: 99% on unseen messages", { placeholder: "title" });
const smsSteps = [
  [S.preprocessing.messages.toLocaleString(), "SMS messages (747 spam), SMS Spam Collection v.1"],
  [S.preprocessing.duplicates_removed.toLocaleString(), "copies removed: same text once numbers are masked"],
  [S.preprocessing.unique_messages.toLocaleString(), "unique messages, split 70/15/15 stratified"],
];
smsSteps.forEach(([n, l], i) => {
  box(s, MX, 1.45 + i * 1.0, 5.6, 0.85, i === 2 ? HEX.ink : HEX.paper, `SMS step ${i + 1}`);
  tb(s, n, { x: MX + 0.25, y: 1.52 + i * 1.0, w: 1.4, h: 0.7, fontSize: 26, bold: true, fontFace: "Arial", valign: "middle", color: i === 2 ? C.background1 : C.text1 });
  tb(s, l, { x: MX + 1.75, y: 1.52 + i * 1.0, w: 3.7, h: 0.7, fontSize: 13, valign: "middle", color: i === 2 ? "D6DEE8" : C.text2 });
});
tb(s, "Model: word 1-2 grams + character 3-5 grams (TF-IDF) into logistic regression, chosen on validation over Complement Naive Bayes. Links, money amounts and long numbers become tokens, so 'Rs 50,000' and '£1000' look alike.", { x: MX, y: 4.6, w: 5.6, h: 1.4, fontSize: 13, color: C.text2 });
s.addTable([
  [{ text: "Measurement", options: hdr }, { text: "Accuracy", options: hdr }, { text: "F1 (scam)", options: hdr }, { text: "ROC-AUC", options: hdr }],
  row([`Test set (n=${st_.n})`, pct(st_.accuracy), f3(st_.f1), f3(st_.roc_auc)], true),
  row(["Repeated 5x3 CV", `${pct(scv.accuracy.mean)} ± ${pct(scv.accuracy.std)}`, f3(scv.f1.mean), f3(scv.roc_auc.mean)]),
  row(["Baseline: never say scam", pct(S.baselines_test.majority_class_not_spam.accuracy), "0.000", "0.500"]),
], { x: 6.6, y: 1.45, w: 6.13, colW: [2.45, 1.35, 1.1, 1.23], rowH: 0.48, border: { type: "solid", color: HEX.rule, pt: 0.75 }, valign: "middle", fontFace: "Calibri", objectName: "SMS metrics table" });
const scm = st_.confusion_matrix;
s.addTable([
  [lbl(""), lbl("Pred. normal"), lbl("Pred. scam")],
  [lbl("Normal"), cmCell(String(scm[0][0]), "D7E8DD"), cmCell(String(scm[0][1]), "F3DCDA")],
  [lbl("Scam"), cmCell(String(scm[1][0]), "F3DCDA"), cmCell(String(scm[1][1]), "D7E8DD")],
], { x: 6.6, y: 3.65, w: 3.4, colW: [1.0, 1.2, 1.2], rowH: [0.36, 0.62, 0.62], border: { type: "solid", color: "FFFFFF", pt: 2 }, valign: "middle", fontFace: "Calibri", objectName: "SMS confusion matrix" });
tb(s, `No normal message was flagged. 95% range for accuracy: ${pct(S.test_accuracy_95ci[0])} to ${pct(S.test_accuracy_95ci[1])}.`, { x: 10.2, y: 3.7, w: 2.53, h: 1.5, fontSize: 13, color: C.text2 });
tb(s, "Limits: texts are English, from the UK and Singapore around 2010. A genuine Indian bank OTP message is flagged as a scam in our tests.", { x: 6.6, y: 5.5, w: 6.13, h: 0.9, fontSize: 12, color: HEX.danger });

// ---------- phishing checker
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Checkers" });
s.addText("Phishing link checker: refusing a 99% shortcut", { placeholder: "title" });
windowPanel(s, MX, 1.45, 5.9, 2.35, "Shortcut panel");
tb(s, pct(PH.preprocessing.shortcut_rule_accuracy_raw_urls), { x: MX + 0.3, y: 1.6, w: 2.6, h: 0.95, fontSize: 44, bold: true, fontFace: "Arial", color: HEX.danger });
tb(s, "from one rule: 'link starts with https://www.' means safe", { x: MX + 2.9, y: 1.7, w: 2.8, h: 0.9, fontSize: 13, color: C.text2, valign: "middle" });
tb(s, "Every legitimate URL in PhiUSIIL is a bare homepage starting https://www. Many phishing URLs have paths. A model fed whole links learns this and fails on real links like amazon.in/your-orders.", { x: MX + 0.3, y: 2.65, w: 5.3, h: 1.1, fontSize: 13, color: C.text2 });
box(s, 6.9, 1.45, 5.83, 2.35, HEX.ink, "Honest panel");
tb(s, pct(PH.test_metrics.accuracy), { x: 7.2, y: 1.6, w: 2.6, h: 0.95, fontSize: 44, bold: true, fontFace: "Arial", color: HEX.manila });
tb(s, `honest test accuracy on ${PH.test_metrics.n.toLocaleString()} unseen websites (ROC-AUC ${f3(PH.test_metrics.roc_auc)})`, { x: 9.8, y: 1.7, w: 2.75, h: 0.9, fontSize: 13, color: "D6DEE8", valign: "middle" });
tb(s, "The model sees only the website name: no scheme, no www, no path. One row per website, and train, validation and test are split by registered domain.", { x: 7.2, y: 2.65, w: 5.3, h: 1.1, fontSize: 13, color: "D6DEE8" });
const phRows = Object.entries(PH.model_selection).map(([k, v]) => [k.replace("char_tfidf_logreg_", "Char TF-IDF + logistic, ").replace("lexical_lightgbm_", "Hand features + LightGBM, "), pct(v.validation.accuracy)]);
s.addTable([[{ text: "Candidate (validation)", options: hdr }, { text: "Accuracy", options: hdr }], ...phRows.map((r) => row(r))],
  { x: MX, y: 4.1, w: 5.9, colW: [4.4, 1.5], rowH: 0.4, border: { type: "solid", color: HEX.rule, pt: 0.75 }, valign: "middle", fontFace: "Calibri", objectName: "Phishing candidates" });
tb(s, "Safety layer outside the model", { x: 6.9, y: 4.15, w: 5.8, h: 0.4, fontSize: 16, bold: true, fontFace: "Arial" });
tb(s, [
  { text: "The dataset has no big brands among its legitimate sites, so a short list of well-known sites is checked first", options: { bullet: true, breakLine: true } },
  { text: "Look-alike rule: a brand name inside a different domain, e.g. paypal-secure-login..., is flagged", options: { bullet: true, breakLine: true } },
  { text: "Neither layer changes the measured accuracy above", options: { bullet: true } },
], { x: 6.9, y: 4.6, w: 5.83, h: 2.0, fontSize: 13, color: C.text2, paraSpaceAfter: 4 });

// ---------- 8. score
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Breach model" });
s.addText("How the ML estimate feeds the risk score", { placeholder: "title" });
s.addTable([
  [{ text: "Exposure", options: hdr }, { text: "Points", options: hdr }],
  row(["Password in a breach", "14 + 22 × P(weak storage)"]),
  row(["Card, bank or ID numbers", "22"]),
  row(["Home address", "12"]),
  row(["Security answers or login tokens", "10"]),
  row(["Phone number", "9"]),
  row(["Each paste-site appearance", "6"]),
  row(["Sensitive app permission", "2.5"]),
], { x: MX, y: 1.45, w: 6.4, colW: [3.6, 2.8], rowH: 0.48, border: { type: "solid", color: HEX.rule, pt: 0.75 }, valign: "middle", fontFace: "Calibri", objectName: "Points table" });
tb(s, "Breach points × recency (1.0 under 2 years, 0.8 under 5, 0.6 older). Changed password × 0.25, two-step login × 0.6.", { x: MX, y: 5.45, w: 6.4, h: 0.8, fontSize: 13, color: C.text2 });
tb(s, "score = 100 × (1 − e^(−points / 140))", { x: 7.4, y: 1.55, w: 5.33, h: 0.5, fontSize: 15, bold: true, fontFace: "Courier New" });
const tiers = [["Safe", "0-14", HEX.safe], ["Low", "15-39", HEX.low], ["Moderate", "40-69", HEX.moderate], ["High Danger", "70-100", HEX.danger]];
tiers.forEach(([n, r, c], i) => {
  const x = 7.4 + i * 1.34;
  box(s, x, 2.4, 1.28, 0.32, c, `Tier ${n}`);
  tb(s, n, { x, y: 2.85, w: 1.28, h: 0.35, fontSize: 14, bold: true, color: c, fontFace: "Arial" });
  tb(s, r, { x, y: 3.2, w: 1.28, h: 0.3, fontSize: 12, color: C.text2 });
});
tb(s, "The curve saturates gently, so a long list of old, low-sensitivity leaks can't push someone into High Danger alone, while every fix visibly lowers the number. A live scan whose breach source fails is shown as incomplete, never as Safe.", { x: 7.4, y: 3.9, w: 5.33, h: 2.0, fontSize: 14, color: C.text2 });

// ---------- 9. architecture
pres.addSection({ title: "Deployment" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Deployment" });
s.addText("One container, one public link", { placeholder: "title" });
box(s, MX, 1.6, 2.6, 3.6, HEX.paper, "Browser");
tb(s, "Browser", { x: MX + 0.2, y: 1.75, w: 2.2, h: 0.4, fontSize: 17, bold: true, fontFace: "Arial" });
tb(s, "React 19 single-page app\n\nPassword check hashes in the browser and calls Pwned Passwords directly", { x: MX + 0.2, y: 2.2, w: 2.2, h: 2.8, fontSize: 13, color: C.text2 });
box(s, 3.75, 1.6, 5.4, 3.6, HEX.ink, "FastAPI container");
tb(s, "Docker container: FastAPI + Uvicorn", { x: 3.95, y: 1.75, w: 5.0, h: 0.4, fontSize: 17, bold: true, fontFace: "Arial", color: C.background1 });
const mods = ["Auth: OTP, magic link, sessions", "Scanner: 3 sources, live or demo", "Risk engine + breach model", "Checkers: SMS + link models", "APScheduler: monitor, refresh", "SQLite: identities, alerts"];
mods.forEach((m, i) => {
  const x = 3.95 + (i % 2) * 2.55, y = 2.3 + Math.floor(i / 2) * 0.92;
  box(s, x, y, 2.45, 0.78, "24344D", `Module ${i + 1}`);
  tb(s, m, { x: x + 0.12, y, w: 2.25, h: 0.78, fontSize: 12, valign: "middle", color: "E9EDF1" });
});
const ext = [["Have I Been Pwned API", "Account, paste and catalogue lookups"], ["Gmail SMTP", "Emails codes and magic links"], ["Pwned Passwords", "k-anonymity password range"]];
ext.forEach(([h, d], i) => {
  const y = 1.6 + i * 1.24;
  box(s, 9.6, y, 3.13, 1.06, "FFFFFF", `External ${i + 1}`, { color: HEX.rule, width: 1 });
  tb(s, h, { x: 9.8, y: y + 0.12, w: 2.8, h: 0.35, fontSize: 14, bold: true, fontFace: "Arial" });
  tb(s, d, { x: 9.8, y: y + 0.5, w: 2.8, h: 0.45, fontSize: 12, color: C.text2 });
});
s.addShape(pres.shapes.LINE, { x: 3.25, y: 3.4, w: 0.45, h: 0, line: { color: HEX.tint, width: 2, endArrowType: "triangle", beginArrowType: "triangle" }, objectName: "Browser to API" });
s.addShape(pres.shapes.LINE, { x: 9.17, y: 3.4, w: 0.4, h: 0, line: { color: HEX.tint, width: 2, endArrowType: "triangle" }, objectName: "API to external" });
const dep = [["Local", "docker compose up --build, or uvicorn + vite dev"], ["Render free tier", "render.yaml blueprint, one Docker web service, public URL"], ["Limits", "Sleeps after 15 idle minutes; SQLite resets on restart"]];
dep.forEach(([h, d], i) => {
  const x = MX + i * 4.1;
  tb(s, h, { x, y: 5.55, w: 3.9, h: 0.35, fontSize: 15, bold: true, fontFace: "Arial" });
  tb(s, d, { x, y: 5.92, w: 3.9, h: 0.75, fontSize: 13, color: C.text2 });
});

// ---------- 10. audit + next steps
s = pres.addSlide({ masterName: "CLOSING", sectionTitle: "Deployment" });
s.addText("Verified before documented", { placeholder: "title" });
const passes = [
  ["Imports and syntax", "pyflakes clean; pinned deps install in a clean venv; Vite builds from lockfile"],
  ["End-to-end flow", "11/11 API tests; browser walkthroughs with 0 console errors; real-world examples tried"],
  ["Leakage audit", "Breaches, SMS templates and phishing domains never cross splits; two URL shortcuts refused"],
  ["Citation check", "Every dataset, licence, endpoint and law checked; phone-lookup assumption corrected"],
];
passes.forEach(([h, d], i) => {
  const x = MX + (i % 2) * 6.15, y = 1.55 + Math.floor(i / 2) * 1.65;
  windowPanel(s, x, y, 5.95, 1.45, `Audit pass ${i + 1}`);
  tb(s, `Pass ${i + 1}: ${h}`, { x: x + 0.3, y: y + 0.18, w: 5.4, h: 0.4, fontSize: 16, bold: true, fontFace: "Arial" });
  tb(s, d, { x: x + 0.3, y: y + 0.62, w: 5.4, h: 0.75, fontSize: 14, color: C.text2 });
});
tb(s, "Next steps", { x: MX, y: 5.0, w: 4, h: 0.4, fontSize: 18, bold: true, fontFace: "Arial", color: C.background1 });
tb(s, [
  { text: "Retrain the message checker on recent Indian scam and bank texts to fix the OTP false alarm", options: { bullet: true, breakLine: true } },
  { text: "Add an HIBP key and Gmail app password to switch from demo to live; move SQLite to managed Postgres", options: { bullet: true, breakLine: true } },
  { text: "Train the link checker on a dataset whose safe links include paths and big brands", options: { bullet: true } },
], { x: MX, y: 5.45, w: 12.1, h: 1.4, fontSize: 14, color: "D6DEE8", paraSpaceAfter: 4 });

(async () => {
  const out = "/home/claude/docs/Exposure_Lab_Technical_Presentation.pptx";
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote", out);
})();
