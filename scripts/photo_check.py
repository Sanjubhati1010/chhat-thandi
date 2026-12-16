"""Batch-check local roof photos using llm.client.describe_roof_photo.

Reads .jpg/.jpeg/.png files from photos_test/, calls describe_roof_photo on each
with a 4-second pause between calls, stops cleanly on repeated 429/503 errors,
and prints a summary table. Never writes images or prints API keys.
"""

from __future__ import annotations

import logging
import re
import sys
import time
from pathlib import Path
from typing import Any

_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from llm.client import describe_roof_photo  # noqa: E402

_PHOTOS_DIR = _ROOT_DIR / "photos_test"
_ALLOWED_EXTS = {".jpg", ".jpeg", ".png"}
_DELAY_SECONDS = 4.0
_AI_UNAVAILABLE_BANNER = "AI की व्याख्या अभी उपलब्ध नहीं है"

_MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


class _RetrySignalHandler(logging.Handler):
    """Captures 429/503 log lines from llm.client without exposing any secrets."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.saw_rate_or_server_error = False

    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if "429" in msg or "503" in msg or "resource_exhausted" in msg.lower():
            self.saw_rate_or_server_error = True


def _sanitize_text(value: Any) -> str:
    """Flatten cell text to a single line and redact anything resembling an API key."""
    if value is None:
        return "-"
    if isinstance(value, (list, tuple)):
        items = [str(x).strip() for x in value if str(x).strip()]
        text = "; ".join(items) if items else "-"
    else:
        text = str(value).strip() or "-"
    text = " ".join(text.splitlines())
    return re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED]", text)


def _print_table(rows: list[dict[str, str]]) -> None:
    headers = [
        ("file_name", "file name"),
        ("is_roof", "is_roof"),
        ("roof_type", "roof_type"),
        ("visible_colour", "visible_colour"),
        ("visible_condition", "visible_condition"),
        ("uncertain", "uncertain"),
    ]
    widths = {
        key: max(len(label), *(len(r[key]) for r in rows))
        for key, label in headers
    }

    def _fmt_row(values: dict[str, str]) -> str:
        return " | ".join(values[key].ljust(widths[key]) for key, _ in headers)

    header_row = {key: label for key, label in headers}
    sep_row = "-+-".join("-" * widths[key] for key, _ in headers)
    print(_fmt_row(header_row))
    print(sep_row)
    for r in rows:
        print(_fmt_row(r))


def main() -> int:
    if not _PHOTOS_DIR.exists():
        print(f"Folder not found: {_PHOTOS_DIR}")
        return 0

    photo_files = sorted(
        p for p in _PHOTOS_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in _ALLOWED_EXTS
    )
    if not photo_files:
        print(f"No .jpg/.jpeg/.png files found in {_PHOTOS_DIR}.")
        return 0

    llm_logger = logging.getLogger("llm.client")
    signal_handler = _RetrySignalHandler()
    llm_logger.addHandler(signal_handler)

    rows: list[dict[str, str]] = []
    consecutive_rate_server_failures = 0

    try:
        for idx, photo_path in enumerate(photo_files):
            signal_handler.saw_rate_or_server_error = False
            mime_type = _MIME_BY_EXT[photo_path.suffix.lower()]
            image_bytes = photo_path.read_bytes()

            result = describe_roof_photo(image_bytes, mime_type)

            if result.get("error") == _AI_UNAVAILABLE_BANNER:
                consecutive_rate_server_failures += 1
                rows.append({
                    "file_name": photo_path.name,
                    "is_roof": "error",
                    "roof_type": "-",
                    "visible_colour": "-",
                    "visible_condition": "-",
                    "uncertain": "AI unavailable (429/503 retries exhausted)",
                })
                if signal_handler.saw_rate_or_server_error or consecutive_rate_server_failures >= 1:
                    print(
                        f"Stopped cleanly at '{photo_path.name}' due to repeated 429/503 or AI unavailability."
                    )
                    break
            elif result.get("error"):
                consecutive_rate_server_failures = 0
                rows.append({
                    "file_name": photo_path.name,
                    "is_roof": "error",
                    "roof_type": "-",
                    "visible_colour": "-",
                    "visible_condition": "-",
                    "uncertain": _sanitize_text(result.get("error")),
                })
            elif result.get("is_roof") is False:
                consecutive_rate_server_failures = 0
                rows.append({
                    "file_name": photo_path.name,
                    "is_roof": "False",
                    "roof_type": "-",
                    "visible_colour": "-",
                    "visible_condition": "-",
                    "uncertain": "-",
                })
            else:
                consecutive_rate_server_failures = 0
                rows.append({
                    "file_name": photo_path.name,
                    "is_roof": _sanitize_text(result.get("is_roof", True)),
                    "roof_type": _sanitize_text(result.get("roof_type")),
                    "visible_colour": _sanitize_text(result.get("visible_colour")),
                    "visible_condition": _sanitize_text(result.get("visible_condition")),
                    "uncertain": _sanitize_text(result.get("uncertain")),
                })

            if idx < len(photo_files) - 1:
                time.sleep(_DELAY_SECONDS)
    finally:
        llm_logger.removeHandler(signal_handler)

    if rows:
        print()
        _print_table(rows)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
