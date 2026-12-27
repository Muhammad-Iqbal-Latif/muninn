#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INTERVAL="${1:-12}"
UNIT_DIR="${HOME}/.config/systemd/user"
UNIT_FILE="${UNIT_DIR}/job-hunter-ai.service"

mkdir -p "${UNIT_DIR}"

cat > "${UNIT_FILE}" <<EOF
[Unit]
Description=Job Hunter AI 24/7 Cybersecurity Job Monitor
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${PROJECT_DIR}
ExecStart=${PROJECT_DIR}/.venv/bin/job-hunter watch --interval ${INTERVAL}
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now job-hunter-ai.service

echo "Installed and started job-hunter-ai.service (interval: ${INTERVAL} min)."
echo "Check logs: journalctl --user -u job-hunter-ai.service -f"
echo "Stop anytime: systemctl --user disable --now job-hunter-ai.service"
