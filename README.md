# Job Hunter AI

An automated, 24/7 async Python cybersecurity job-matching pipeline enforcing **strict location rules** (**Onsite/Hybrid/Remote inside Pakistan** and **strictly 100% Remote outside Pakistan** — zero foreign hybrid/onsite or clearance-locked roles). It reads full job descriptions across 30+ direct ATS boards and remote APIs, deduplicates into a persistent SQLite priority queue, scores matches against your CV using **structured LLM outputs (Pydantic + Gemini/Groq/OpenRouter)**, writes **casual, human-sounding tailored cover notes**, and pings **Discord** every 15 minutes with verified direct job-posting links.

## Architecture

```mermaid
flowchart LR
    A["30+ Async Sources<br/>Greenhouse (21), Ashby (8),<br/>Lever, SmartRecruiters, Jobicy UK/US,<br/>Working Nomads, Remotive, RemoteOK,<br/>Himalayas, Arbeitnow, WWR RSS,<br/>+ Optional Adzuna/Reed/JSearch/Gmail"] --> B["SQLite Deduplicator<br/>& Priority Queue"]
    B --> C["Stage-1 Prefilter<br/>(Cyber Domain, Seniority,<br/>Clearance Blocking)"]
    C --> D["Stage-2 LLM Consumer<br/>(Gemini 3.1 Flash Lite + Fallback<br/>+ Strict Pydantic Schema)"]
    D --> E["Drip Notification Queue<br/>(10–15 Min 24/7 Cadence)"]
    E --> F["Discord Webhook Alert<br/>(Clickable Title + Direct Apply Link<br/>+ @Ping + Tailored Cover Note)"]
```

## Built-In Niche Sources (Zero Keys Needed)
- **Direct US/UK/Global Cybersecurity ATS Boards (100% Direct Application URLs):**
  - **Greenhouse (21 firms):** Bishop Fox, Bugcrowd, Synack, Huntress, Tines (UK/IE/US), Recorded Future, Veracode, Bitwarden, Cloudflare, Datadog, Elastic, Okta, Tailscale, Zscaler, Fireblocks, Fastly, Monzo (UK), Canonical (UK/Remote), GitLab, Stripe, Coinbase
  - **Ashby (8 firms):** Socket (npm Supply Chain), HackerOne, Snyk (UK/US), Semgrep, 1Password, Vanta, Drata, Deliveroo (UK)
  - **Lever:** Palantir (US & UK London)
  - **SmartRecruiters:** Wise (UK London)
- **Global / UK / US Remote Tech Aggregators:**
  - **Jobicy** (Global Security + dedicated `geo=uk` and `geo=usa` feeds)
  - **Working Nomads** (US, UK, EMEA, APAC remote)
  - **We Work Remotely** (full RSS feed)
  - **Remotive**, **RemoteOK**, **Himalayas**, **Arbeitnow**
- **Optional Plug-and-Play Adapters (Free Keys):**
  - **Reed.co.uk** (Official UK IT/Cyber API)
  - **Adzuna** (Official UK `gb` + US `us` API)
  - **JSearch** (Google Jobs — great for Islamabad local roles)
  - **Gmail IMAP Alerts** (Parses LinkedIn / Indeed / Rozee.pk alert emails safely with zero scraping)

---

## Running 24/7 (Every 10–15 Minutes)

### Option A: Local 24/7 Daemon (Exact 10–15 Min Cadence)
```bash
# Run interactively every 12 minutes
.venv/bin/job-hunter watch --interval 12

# Or install as a background Linux systemd user service (auto-starts on login)
chmod +x scripts/install-systemd-service.sh
./scripts/install-systemd-service.sh 12
```

### Option B: Cloud 24/7 on GitHub Actions (Runs Even When Your PC Is Off)
[`.github/workflows/hunt.yml`](.github/workflows/hunt.yml) is scheduled at **`*/15 * * * *` (every 15 minutes, 24/7)** with `actions/cache` persisting `data/jobs.db` between runs.
> **Important:** Make the GitHub repository **public** (your `.env`, `data/cv.pdf`, and `data/jobs.db` are `.gitignore`d, and your CV & keys live in **GitHub Secrets**) so GitHub Actions gives you **unlimited free minutes** with no monthly cap.

Add these Secrets under **Settings → Secrets and variables → Actions**:
- `GEMINI_API_KEY`
- `DISCORD_WEBHOOK_URL`
- `DISCORD_USER_ID` *(optional — `@pings` your phone on 8–10/10 matches)*
- `CV_TEXT` *(plain text of your CV so your PDF never enters git)*
- *(Optional)* `DISCORD_LOGS_WEBHOOK_URL`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `REED_API_KEY`, `JSEARCH_API_KEY`, `GMAIL_IMAP_USER`, `GMAIL_IMAP_APP_PASSWORD`

---

## Useful CLI Commands
```bash
job-hunter show-cv                       # Verify CV extraction, geo mode & sources
job-hunter test-discord                  # Send a test embed card to Discord
job-hunter run --dry-run --limit 5       # Dry-run without DB writes or Discord posts
job-hunter run --limit 10 --notify-limit 3  # Run one live cycle
job-hunter watch --interval 12           # Run continuously every 12 minutes
job-hunter stats                         # View SQLite queue, run count & top matches
```

## Development
```bash
ruff check src tests
pytest -v
```
