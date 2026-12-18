# Installing the advanced upgrade (Windows, PowerShell)

Run one command at a time. Your project folder is assumed to be:
`K:\SKILL LAB\capstone project\project needfulls\Exposure_Lab_Source\exposure-lab`
and the zip is in your Downloads folder.

## 1. Back up and copy the new files in

```powershell
Copy-Item -Recurse "K:\SKILL LAB\capstone project\project needfulls\Exposure_Lab_Source\exposure-lab" "K:\SKILL LAB\capstone project\project needfulls\Exposure_Lab_Source\exposure-lab-backup"
```
```powershell
Expand-Archive -Path "$HOME\Downloads\Exposure_Lab_Advanced_Upgrade.zip" -DestinationPath "$HOME\Downloads\exposure_upgrade" -Force
```
```powershell
Copy-Item -Recurse -Force "$HOME\Downloads\exposure_upgrade\exposure-lab\*" "K:\SKILL LAB\capstone project\project needfulls\Exposure_Lab_Source\exposure-lab"
```

## 2. Install the new Python packages (about 60 MB)

```powershell
cd "K:\SKILL LAB\capstone project\project needfulls\Exposure_Lab_Source\exposure-lab\backend"
```
```powershell
.venv\Scripts\activate
```
```powershell
python -m pip install -r requirements-train.txt
```

## 3. Run the tests

```powershell
python -m pytest -q
```
Expected: `29 passed`, or `27 passed, 2 skipped` if Tesseract (step 8) isn't installed yet.

## 4. Measure Face Lock on LFW (needed for the report: downloads about 180 MB once, 5 to 10 minutes)

```powershell
python -m ml.eval_face_lfw
```
It prints the 10-fold accuracy and the false-accept / false-reject rates, and saves
`ml\artifacts\face_lfw_metrics.json`. Send me that output: these numbers go into the documentation.
To free the space afterwards, delete the folder `backend\data\lfw` (it's git-ignored either way).

## 5. Get a free AI key (optional, no card)

Open https://aistudio.google.com/apikey, sign in with Google, click **Create API key**, copy it.
For this PowerShell window only:
```powershell
$env:GEMINI_API_KEY = "paste-your-key-here"
```
Then measure the Copilot with the AI switched on:
```powershell
python -m ml.eval_copilot
```

## 6. Run it on your laptop

```powershell
python -m uvicorn app.main:app --reload
```
In a **second** PowerShell window:
```powershell
cd "K:\SKILL LAB\capstone project\project needfulls\Exposure_Lab_Source\exposure-lab\frontend"
```
```powershell
npm install
```
```powershell
npm run dev
```
Open http://localhost:5173. Sign in with the demo code, then on the left panel click **Set up Face Lock**
(allow the camera). Sign out and choose **Face Lock** on the front page to sign in with your face.

## 7. Publish to your live site

Stop the dev servers (Ctrl + C), then:
```powershell
cd "K:\SKILL LAB\capstone project\project needfulls\Exposure_Lab_Source\exposure-lab"
```
```powershell
git add .
```
```powershell
git commit -m "Advanced upgrade: AI Copilot, Face Lock, Photo check, live alerts, admin, encryption"
```
```powershell
git push
```
Render rebuilds automatically (about 5 minutes; the first build is longer because it installs Tesseract).
On Render, open the service → **Environment** → add `GEMINI_API_KEY` with your key → **Save**.
Admin page: Render creates a secret `ADMIN_KEY` automatically (Environment page, click the eye icon to see it). Open `https://exposure-lab.onrender.com/#admin`, sign in, and type that key.

## 8. Optional: Tesseract on Windows (screenshot and photo text reading on your laptop)

The live site already has it. For your laptop: install the Windows build from
https://github.com/UB-Mannheim/tesseract/wiki (about 50 MB), then before starting the server:
```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
```

## 9. Optional: train the ID-card detector

Only if you have time and disk space. See the top of `backend\ml\prepare_idcard_data.py` and
`backend\ml\train_idcard.py`. Photo check works without it.

## If something goes wrong

* Render shows "out of memory": add `FACE_LOCK_ENABLED` = `false` on Render's Environment page.
* Copy the backup folder back to undo everything.
