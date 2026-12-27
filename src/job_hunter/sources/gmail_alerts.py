from __future__ import annotations

import asyncio
import email
import imaplib
import logging
import re
from datetime import UTC, datetime, timedelta
from email.header import decode_header
from email.message import Message

import httpx
from bs4 import BeautifulSoup

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource

logger = logging.getLogger(__name__)

ALERT_SENDER_KEYWORDS = (
    "linkedin",
    "indeed",
    "rozee",
    "mustakbil",
    "glassdoor",
    "wellfound",
    "googlealerts",
    "bayt",
)

JOB_LINK_HINTS = (
    "linkedin.com/comm/jobs/view",
    "linkedin.com/jobs/view",
    "indeed.com/rc/clk",
    "indeed.com/viewjob",
    "rozee.pk/",
    "mustakbil.com/jobs/",
    "glassdoor.com/job-listing",
    "wellfound.com/jobs",
    "greenhouse.io",
    "lever.co",
)

IGNORED_LINK_TEXT = (
    "unsubscribe",
    "manage alerts",
    "job alert settings",
    "privacy",
    "help",
    "view all jobs",
    "see all jobs",
    "sign in",
)


def _decode_mime_header(raw: str) -> str:
    parts = decode_header(raw or "")
    decoded: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            decoded.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(str(chunk))
    return "".join(decoded).strip()


def _extract_html_and_text(msg: Message) -> tuple[str, str]:
    html_parts: list[str] = []
    text_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if ctype == "text/html":
                html_parts.append(decoded)
            elif ctype == "text/plain":
                text_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                text_parts.append(decoded)
    return "\n".join(html_parts), "\n".join(text_parts)


def parse_alert_email(subject: str, sender: str, html_body: str, text_body: str) -> list[JobPosting]:
    """Extract job postings from a LinkedIn/Indeed/Rozee.pk alert email."""
    sender_l = sender.lower()
    if not any(kw in sender_l for kw in ALERT_SENDER_KEYWORDS):
        return []

    soup = BeautifulSoup(html_body or "", "html.parser")
    postings: list[JobPosting] = []
    seen_urls: set[str] = set()
    body_context = re.sub(r"\s+", " ", (text_body or soup.get_text(" "))).strip()[:3000]

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        title = re.sub(r"\s+", " ", anchor.get_text(" ")).strip()
        if not href.startswith("http") or len(title) < 4 or len(title) > 140:
            continue
        title_l = title.lower()
        if any(bad in title_l for bad in IGNORED_LINK_TEXT):
            continue
        if not any(hint in href.lower() for hint in JOB_LINK_HINTS):
            continue
        if href in seen_urls:
            continue
        seen_urls.add(href)

        parent_text = re.sub(r"\s+", " ", anchor.parent.get_text(" ") if anchor.parent else "").strip()
        location = "Islamabad / Remote (from email alert)"
        if "islamabad" in parent_text.lower() or "islamabad" in subject.lower():
            location = "Islamabad, Pakistan"
        elif "remote" in parent_text.lower() or "remote" in subject.lower():
            location = "Remote"

        postings.append(
            JobPosting(
                source="gmail_alerts",
                external_id=href,
                title=title,
                company=f"Via {sender.split('<')[0].strip() or 'Email Alert'}",
                location=location,
                url=href,
                description=f"Email Alert Subject: {subject}\nSnippet: {parent_text}\n\n{body_context}",
                tags=["email-alert"],
                is_remote="remote" in location.lower(),
            )
        )

    return postings


class GmailAlertSource(JobSource):
    """Reads LinkedIn, Indeed, and Rozee.pk job alert emails via Gmail IMAP (zero scraping)."""

    name = "gmail_alerts"

    def __init__(
        self,
        imap_user: str,
        app_password: str,
        folder: str = "INBOX",
        lookback_days: int = 2,
    ) -> None:
        self.imap_user = imap_user
        self.app_password = app_password
        self.folder = folder
        self.lookback_days = lookback_days

    def _fetch_sync(self) -> list[JobPosting]:
        since_date = (datetime.now(UTC) - timedelta(days=self.lookback_days)).strftime("%d-%b-%Y")
        postings: list[JobPosting] = []

        with imaplib.IMAP4_SSL("imap.gmail.com") as mail:
            mail.login(self.imap_user, self.app_password)
            mail.select(self.folder, readonly=True)
            status, data = mail.search(None, f'(SINCE "{since_date}")')
            if status != "OK" or not data or not data[0]:
                return []

            msg_ids = data[0].split()[-50:]
            for msg_id in msg_ids:
                fetch_status, msg_data = mail.fetch(msg_id, "(RFC822)")
                if fetch_status != "OK" or not msg_data:
                    continue
                raw_bytes = msg_data[0][1]
                if not isinstance(raw_bytes, bytes):
                    continue
                msg = email.message_from_bytes(raw_bytes)
                subject = _decode_mime_header(msg.get("Subject", ""))
                sender = _decode_mime_header(msg.get("From", ""))
                html_body, text_body = _extract_html_and_text(msg)
                postings.extend(parse_alert_email(subject, sender, html_body, text_body))

        return postings

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.imap_user or not self.app_password:
            return []
        return await asyncio.to_thread(self._fetch_sync)
