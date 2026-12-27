from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from job_hunter.config import Settings


def load_cv_text(settings: Settings) -> str:
    """Load candidate CV text from CV_TEXT env var or a local PDF/Markdown/text file."""
    if settings.cv_text.strip():
        return settings.cv_text.strip()

    path = Path(settings.cv_path)
    if not path.exists():
        raise FileNotFoundError(
            f"CV file not found at '{path}'. Provide CV_PATH (PDF/MD/TXT) or set CV_TEXT."
        )

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        text = "\n\n".join(p for p in pages if p).strip()
    else:
        text = path.read_text(encoding="utf-8").strip()

    if not text:
        raise ValueError(f"CV loaded from '{path}' is empty.")
    return text
