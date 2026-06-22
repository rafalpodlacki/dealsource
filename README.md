# DealSource — Doncaster Property Deal Finder

Scans Rightmove & Zoopla for below-market-value properties in DN1–DN6,
stores deals in Firestore, and alerts you on Telegram.
Runs entirely free via GitHub Actions + Firebase Spark plan + GitHub Pages.

---

## Stack

| Layer | Tool | Cost |
|---|---|---|
| Scraper runner | GitHub Actions (cron) | Free |
| Database | Firebase Firestore | Free (Spark plan) |
| Dashboard | GitHub Pages | Free |
| Alerts | Telegram Bot | Free |
| Market data | HM Land Registry API | Free |

---

## Setup — step by step

### 1. Create a Telegram bot

1. Open Telegram, search for **@BotFather**
2. Send `/newbot`, follow prompts, copy the **token**
3. Start a conversation with your new bot
4. Visit `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`
5. Send a message to the bot, refresh the URL, find your **chat_id** in the JSON

---

### 2. Set up Firebase

1. Go to [firebase.google.com](https://firebase.google.com) → **Create a project** (free Spark plan)
2. Add a **Firestore Database** → start in **test mode** (then apply the rules below)
3. Go to **Project Settings → Service Accounts → Generate new private key**
   — this downloads a JSON file. You'll need this for GitHub secrets.
4. Go to **Project Settings → General** → copy the **firebaseConfig** object
   — paste it into `dashboard/index.html` where indicated

**Apply Firestore rules** (Project → Firestore → Rules tab):
```
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /deals/{dealId}  { allow read: if true; allow write: if false; }
    match /meta/{docId}    { allow read: if true; allow write: if false; }
  }
}
```

---

### 3. Add GitHub Secrets

In your GitHub repo → **Settings → Secrets and variables → Actions → New secret**:

| Secret name | Value |
|---|---|
| `TELEGRAM_TOKEN` | Your bot token from step 1 |
| `TELEGRAM_CHAT_ID` | Your chat ID from step 1 |
| `FIREBASE_SERVICE_ACCOUNT` | Entire contents of the JSON file from Firebase step 3 |

---

### 4. Enable GitHub Pages

1. Repo → **Settings → Pages**
2. Source: **Deploy from a branch**
3. Branch: **gh-pages** / root
4. Save — your dashboard will be at `https://yourusername.github.io/dealsource`

---

### 5. Run your first scan

- Go to **Actions tab** in GitHub
- Click **DealSource Scan** → **Run workflow**
- Watch the logs — deals will appear in Firestore and your dashboard

---

## Configuration

Edit these in `.github/workflows/scan.yml` under the `env:` block:

```yaml
BMV_THRESHOLD: "15"     # alert at 15%+ below market value
MAX_PRICE:     "200000" # max property price to consider
MIN_BEDS:      "2"      # minimum bedrooms
```

Change cron schedule (default every 6 hours):
```yaml
- cron: "0 */6 * * *"   # every 6 hours
- cron: "0 * * * *"     # every hour (uses more GitHub Actions minutes)
```

---

## Adding more postcodes

Edit `POSTCODES` in `scraper/scraper.py`:
```python
POSTCODES = ["DN1", "DN2", "DN3", "DN4", "DN5", "DN6"]
# Add: "DN7", "DN8", "DN9", "DN10", "DN11", "DN12" for wider Doncaster
```

---

## Project structure

```
dealsource/
├── .github/
│   └── workflows/
│       └── scan.yml          ← GitHub Actions cron job
├── scraper/
│   ├── scraper.py            ← Main scraper + BMV engine
│   └── requirements.txt
├── dashboard/
│   ├── index.html            ← Dashboard (deployed to GitHub Pages)
│   ├── css/style.css
│   └── js/app.js
├── firestore.rules
└── README.md
```

---

## Limitations & legal notes

- Rightmove and Zoopla **prohibit scraping** in their ToS.
  This tool is for **personal research only** — do not run at high frequency
  or redistribute data commercially.
- Land Registry data is Crown copyright, free for personal use.
- BMV estimates are based on historical sold prices — always verify with a RICS survey.
- This is not financial advice.
