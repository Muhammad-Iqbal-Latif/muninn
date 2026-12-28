#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INTERVAL="${1:-15}"
UNIT_DIR="${HOME}/.config/systemd/user"
UNIT_FILE="${UNIT_DIR}/muninn.service"

mkdir -p "${UNIT_DIR}"

cat > "${UNIT_FILE}" <<EOF
[Unit]
Description=Muninn 24/7 AI Cybersecurity Job Scout
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${PROJECT_DIR}
ExecStart=${PROJECT_DIR}/.venv/bin/muninn watch --interval ${INTERVAL}
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now muninn.service

echo "Installed and started muninn.service (interval: ${INTERVAL} min)."
echo "Check logs: journalctl --user -u muninn.service -f"
echo "Stop anytime: systemctl --user disable --now muninn.service"
