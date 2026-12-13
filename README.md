# Exposure Lab

Check where your email or phone number has leaked, see how risky it is in plain English, and fix it, all on one screen.

* **Verify first.** A 6-digit code or a magic link proves the address is yours before anything is scanned.
* **Three sources.** Data breaches (Have I Been Pwned), the public web (paste sites, a guided people-search check, self-search links), and connected apps (a timeline of who got your data).
* **Risk score.** 0–100, with four levels (Safe, Low, Moderate, High Danger), a breakdown of what's exposed (passwords, phone numbers, home addresses, card, bank and ID numbers), and a short explanation for every finding.
* **Actions.** Change password, turn on two-step login, check a password safely (k-anonymity), and an auto-drafted data deletion request (India DPDP Act, GDPR, CCPA).
* **Monitoring.** A background re-check on a schedule, with alerts in the app.
* **Three real ML models, reported honestly (see `AUDIT.md`):**
  * **Scam message checker:** SMS Spam Collection, ~99% test accuracy.
  * **Phishing link checker:** PhiUSIIL, ~86.5%, judging website names only.
  * **Breach password-storage estimator:** HIBP catalogue, ~76%.

```
frontend/   React 19 + Vite single-page app
backend/
  app/      FastAPI: auth, sources, risk engine, monitor, deletion drafts
  ml/       train.py + artifacts/ (model.joblib, metrics.json, plots)
  data/     hibp_breaches.json (CC BY 4.0 snapshot of the HIBP catalogue)
  tests/    end-to-end API tests
Dockerfile, docker-compose.yml, render.yaml, .env.example
```

## Run locally

```bash
# API (from backend/)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-train.txt
uvicorn app.main:app --reload                           # http://localhost:8000

# UI (from frontend/, in a second terminal)
npm install
npm run dev                                             # http://localhost:5173
```

With no settings at all, the app runs in **demo mode**. Codes appear on screen, and breach results are clearly labelled samples from the public catalogue.

### With Docker

```bash
cp .env.example .env        # optional: fill in keys
docker compose up --build   # http://localhost:8000
```

## Free public link (Render)

1. Push this folder to a GitHub repository.
2. On https://render.com, go to **New → Blueprint** and pick the repo. `render.yaml` creates one free Docker web service.
3. Set `PUBLIC_BASE_URL` to the URL Render gives you (e.g. `https://exposure-lab.onrender.com`). Optionally add the SMTP and HIBP settings.
4. Open the link. The first build takes a few minutes.

Free-tier limits to know about:

* The service sleeps after 15 minutes without visitors, and the next visit takes about a minute to wake it.
* Background monitoring only runs while it's awake.
* The SQLite database resets on every restart.

That's fine for a portfolio demo. Use a paid instance and a managed database for real users.

## Turning on live features

| Feature | Setting | Notes |
|---|---|---|
| Emailed codes | `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Gmail: turn on 2-Step Verification, then create an App Password. Email stays in demo mode until all three of host, user and password are set. |
| Live breach + phone lookups | `HIBP_API_KEY` | Paid key from https://haveibeenpwned.com/API/Key. Paste search may need a higher tier. |
| SMS codes | not built in | Phone codes stay in on-screen demo mode; a Twilio sender would plug into `auth.request_otp`. |

## Train the two checkers

```bash
cd backend
# scam message checker: put SMSSpamCollection (https://archive.ics.uci.edu/dataset/228) in data/
python -m ml.train_sms          # ~15 seconds
# phishing link checker: put PhiUSIIL_Phishing_URL_Dataset.csv (https://archive.ics.uci.edu/dataset/967) in data/
python -m ml.train_phishing     # ~3-5 minutes
```

Trained models are written to `ml/artifacts/`. Without them, the two check boxes in the app show a "not trained yet" message.

## Proof of accuracy

```bash
cd backend
python -m ml.evaluate
```

This loads each saved model, rebuilds its exact test set from the raw data (same cleaning, same seed), re-scores every test example, and checks the result against the number recorded at training time. The phishing check needs `PhiUSIIL_Phishing_URL_Dataset.csv` in `backend/data/`.

## Retrain the breach model

```bash
cd backend
# optional: refresh the dataset (free, no key)
curl -A "ExposureLab" https://haveibeenpwned.com/api/v3/breaches -o data/hibp_breaches.json
python -m ml.train          # writes ml/artifacts/{model.joblib,metrics.json,*.png}
python -m pytest -q
```

## Attribution

Breach data from [Have I Been Pwned](https://haveibeenpwned.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Password checks use the Pwned Passwords range API.
