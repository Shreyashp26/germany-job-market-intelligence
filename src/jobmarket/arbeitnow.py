"""Download job postings from the Arbeitnow public API into raw JSONL files.

Run it:

    python -m jobmarket.arbeitnow                  # all pages, polite pace
    python -m jobmarket.arbeitnow --max-pages 2    # a quick try

Design rules (each one is a lesson, see README):

* Raw means raw. We store every posting exactly as the API sent it, plus two
  extra fields (`_source`, `_fetched_at`). Nothing is filtered or cleaned
  here; that happens later, in SQL, where it can be changed and re-run.
* Safe to re-run. One file per day (`dt=YYYY-MM-DD/jobs.jsonl`). Running again
  the same day replaces that day's file in one atomic step, so you never get
  a half-written file or duplicated rows.
* Polite. Identifies itself, pauses between pages, retries only on server
  trouble, and only follows "next page" links that stay on Arbeitnow.
* Dedupe inside one run. The feed moves while we read it (new postings push
  old ones to the next page), so the same posting can show up twice.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API_URL = "https://www.arbeitnow.com/api/job-board-api"
API_HOST = urlparse(API_URL).netloc
USER_AGENT = "jobmarket-portfolio-project (learning project, polite crawler)"
SOURCE = "arbeitnow"


class IngestError(Exception):
    """Something about the API answer is wrong; the run stops without writing."""


def make_session() -> requests.Session:
    """A session that identifies itself and retries server errors with a growing pause."""
    retry = Retry(
        total=4,
        backoff_factor=1.0,  # waits 1s, 2s, 4s, 8s
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_pages(
    session: requests.Session,
    url: str = API_URL,
    max_pages: int = 100,
    pause: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[list[dict]]:
    """Yield the list of postings on each page, following `links.next` until it is empty."""
    for page_number in range(1, max_pages + 1):
        response = session.get(url, timeout=30)
        response.raise_for_status()
        body = response.json()

        postings = body.get("data") if isinstance(body, dict) else None
        if not isinstance(postings, list):
            raise IngestError(f"Page {page_number} has no 'data' list; the API may have changed.")
        yield postings

        url = (body.get("links") or {}).get("next")
        if not url:
            return
        if urlparse(url).netloc != API_HOST:
            raise IngestError(f"Refusing to follow a next link to another host: {url}")
        if page_number < max_pages:
            sleep(pause)


def unique_by_slug(pages: Iterator[list[dict]]) -> tuple[list[dict], int]:
    """Flatten the pages, keeping the first copy of each posting. Returns (postings, dropped)."""
    seen: set[str] = set()
    postings: list[dict] = []
    dropped = 0
    for page in pages:
        for posting in page:
            slug = posting.get("slug")
            if not slug:
                raise IngestError("A posting has no 'slug', so it cannot be told apart from others.")
            if slug in seen:
                dropped += 1
                continue
            seen.add(slug)
            postings.append(posting)
    return postings, dropped


def write_partition(postings: list[dict], out_dir: Path, fetched_at: datetime) -> Path:
    """Write today's file atomically: write a temp file, then rename it over the target."""
    if not postings:
        raise IngestError("The API returned no postings; keeping the existing file untouched.")

    folder = Path(out_dir) / SOURCE / f"dt={fetched_at:%Y-%m-%d}"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "jobs.jsonl"

    stamp = fetched_at.isoformat(timespec="seconds")
    handle, temp_name = tempfile.mkstemp(dir=folder, prefix=".jobs-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            for posting in postings:
                row = {**posting, "_source": SOURCE, "_fetched_at": stamp}
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
        os.replace(temp_name, target)  # atomic on the same disk
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    return target


def ingest(
    out_dir: Path,
    max_pages: int = 100,
    pause: float = 1.0,
    session: requests.Session | None = None,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict:
    """Fetch everything and write one file. Returns a small summary."""
    session = session or make_session()
    page_count = 0

    def counted() -> Iterator[list[dict]]:
        nonlocal page_count
        for page in fetch_pages(session, max_pages=max_pages, pause=pause, sleep=sleep):
            page_count += 1
            yield page

    postings, dropped = unique_by_slug(counted())
    path = write_partition(postings, out_dir, now())
    return {"pages": page_count, "postings": len(postings), "duplicates_dropped": dropped,
            "file": str(path)}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Download Arbeitnow postings into data/raw.")
    parser.add_argument("--out", default="data/raw", type=Path, help="raw data folder")
    parser.add_argument("--max-pages", type=int, default=100, help="safety limit")
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between pages")
    args = parser.parse_args(argv)

    summary = ingest(args.out, max_pages=args.max_pages, pause=args.pause)
    print(
        f"{summary['postings']} postings from {summary['pages']} pages "
        f"({summary['duplicates_dropped']} duplicates dropped) -> {summary['file']}"
    )


if __name__ == "__main__":
    main()
