from __future__ import annotations

import re
from abc import ABC, abstractmethod

import httpx
from bs4 import BeautifulSoup

from job_hunter.models import JobPosting

BLOCK_TAGS = ("p", "br", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section")


def html_to_text(raw: str, max_chars: int = 16000) -> str:
    """Convert HTML job descriptions to clean, compact plaintext."""
    if not raw:
        return ""
    if "<" in raw and ">" in raw:
        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup.find_all(BLOCK_TAGS):
            tag.insert_before("\n")
            tag.insert_after("\n")
        text = soup.get_text(separator="")
    else:
        text = raw
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned[:max_chars]


class JobSource(ABC):
    """Protocol for pluggable async job source adapters."""

    name: str

    @abstractmethod
    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        """Fetch raw job postings from this source."""
