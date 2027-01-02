# Muninn 24/7 Cloud Cron Trigger (Cloudflare Workers — Free Tier)

GitHub Actions' built-in `schedule:` cron can be delayed on free public repos during peak load. This 20-line Cloudflare Worker runs on Cloudflare's free tier (**100,000 requests/day free, exact 10–15 min cron precision, zero credit card, zero local machine processes**) and dispatches `hunt.yml` via `workflow_dispatch`.

## Deploy in 60 Seconds
1. Create a fine-grained GitHub Personal Access Token at `https://github.com/settings/personal-access-tokens/new` scoped ONLY to **`muninn`** with **Actions: Read and write**.
2. Deploy from this folder:
```bash
cd infra/cloudflare-trigger
npx wrangler login
npx wrangler secret put GITHUB_PAT   # paste your fine-grained token
npx wrangler deploy
```
3. Done — Muninn now fires on the **exact 15-minute mark 24/7** in the cloud! *(Edit `crons = ["*/10 * * * *"]` in `wrangler.toml` for 10-minute intervals.)*
