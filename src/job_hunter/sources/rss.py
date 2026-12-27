from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_rss_or_atom(xml_text: str, feed_url: str) -> list[JobPosting]:
    root = ET.fromstring(xml_text)
    postings: list[JobPosting] = []

    items = [el for el in root.iter() if _strip_ns(el.tag) in ("item", "entry")]
    for item in items:
        fields: dict[str, str] = {}
        categories: list[str] = []

        for child in item:
            tag = _strip_ns(child.tag)
            if tag == "link":
                href = child.attrib.get("href") or (child.text or "")
                if href.strip():
                    fields["link"] = href.strip()
            elif tag == "category":
                cat = child.attrib.get("term") or (child.text or "")
                if cat.strip():
                    categories.append(cat.strip())
            elif tag in ("title", "description", "summary", "content", "encoded", "pubDate", "updated", "guid", "id", "region"):
                if child.text and tag not in fields:
                    fields[tag] = child.text.strip()

        raw_title = fields.get("title", "").strip()
        url = fields.get("link", "").strip()
        if not raw_title or not url:
            continue

        # We Work Remotely formats titles as "Company: Role Title"
        if ": " in raw_title:
            company, title = raw_title.split(": ", 1)
        else:
            company, title = "Unknown", raw_title

        description = html_to_text(
            fields.get("encoded")
            or fields.get("content")
            or fields.get("description")
            or fields.get("summary")
            or ""
        )
        location = fields.get("region") or "Remote"
        ext_id = fields.get("guid") or fields.get("id") or url

        postings.append(
            JobPosting(
                source=f"rss:{feed_url}",
                external_id=ext_id,
                title=title.strip(),
                company=company.strip(),
                location=location.strip(),
                url=url,
                description=description,
                tags=categories,
                is_remote=True,
                published_at=fields.get("pubDate") or fields.get("updated"),
            )
        )

    return postings


class RSSSource(JobSource):
    """Generic RSS 2.0 / Atom job feed adapter."""

    name = "rss"

    def __init__(self, feed_urls: list[str]) -> None:
        self.feed_urls = feed_urls

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        postings: list[JobPosting] = []
        for url in self.feed_urls:
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                postings.extend(_parse_rss_or_atom(resp.text, url))
            except Exception as exc:
                logger.warning("Failed to fetch RSS feed %s: %s", url, exc)
        return postings
