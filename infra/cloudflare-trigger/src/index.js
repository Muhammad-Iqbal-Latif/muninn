/**
 * Zero-cost 24/7 Cloudflare Worker Cron Trigger for Muninn.
 * Dispatches GitHub Actions `hunt.yml` on the exact 10-15 min schedule
 * without GitHub's free-tier `schedule:` throttling and with zero local processes.
 */
export default {
  async scheduled(event, env, ctx) {
    const url = `https://api.github.com/repos/${env.GITHUB_OWNER}/${env.GITHUB_REPO}/actions/workflows/${env.WORKFLOW_FILE}/dispatches`;
    const resp = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_PAT}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "muninn-cloudflare-cron/1.0",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: env.GIT_REF || "main" }),
    });

    if (!resp.ok) {
      const text = await resp.text();
      throw new Error(`GitHub dispatch failed (${resp.status}): ${text}`);
    }
    console.log(`Dispatched ${env.WORKFLOW_FILE} cleanly at ${new Date().toISOString()}`);
  },
};
