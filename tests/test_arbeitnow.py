"""Ingest tests. No internet: a fake session plays the part of the API."""
import json
from datetime import UTC, datetime

import pytest

from jobmarket import arbeitnow
from jobmarket.arbeitnow import IngestError

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)
NEXT = "https://www.arbeitnow.com/api/job-board-api?page={}"


def posting(slug, **extra):
    return {"slug": slug, "title": f"Job {slug}", "company_name": "ACME", "location": "Berlin",
            "url": f"https://www.arbeitnow.com/jobs/{slug}", "created_at": 1797969663, **extra}


class FakeResponse:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Serves the given pages in order and remembers which URLs were asked for."""

    def __init__(self, pages, next_override=None):
        self.pages, self.asked, self.next_override = pages, [], next_override

    def get(self, url, timeout):
        self.asked.append(url)
        index = len(self.asked) - 1
        last = index == len(self.pages) - 1
        link = None if last else (self.next_override or NEXT.format(index + 2))
        return FakeResponse({"data": self.pages[index], "links": {"next": link}})


def run(pages, tmp_path, **kwargs):
    sleeps = []
    summary = arbeitnow.ingest(tmp_path, session=FakeSession(pages), pause=0.5,
                               sleep=sleeps.append, now=lambda: NOW, **kwargs)
    return summary, sleeps


def read_rows(path):
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def test_follows_next_links_until_the_last_page(tmp_path):
    session = FakeSession([[posting("a")], [posting("b")], [posting("c")]])
    pages = list(arbeitnow.fetch_pages(session, pause=0, sleep=lambda s: None))
    assert [len(p) for p in pages] == [1, 1, 1]
    assert session.asked == [arbeitnow.API_URL, NEXT.format(2), NEXT.format(3)]


def test_pauses_between_pages_but_not_after_the_last(tmp_path):
    _, sleeps = run([[posting("a")], [posting("b")], [posting("c")]], tmp_path)
    assert sleeps == [0.5, 0.5]


def test_stops_at_max_pages(tmp_path):
    session = FakeSession([[posting("a")], [posting("b")], [posting("c")]])
    pages = list(arbeitnow.fetch_pages(session, max_pages=2, pause=0, sleep=lambda s: None))
    assert len(pages) == 2 and len(session.asked) == 2


def test_refuses_next_link_to_another_host():
    session = FakeSession([[posting("a")], [posting("b")]], next_override="https://evil.example/x")
    with pytest.raises(IngestError, match="another host"):
        list(arbeitnow.fetch_pages(session, pause=0, sleep=lambda s: None))


def test_rejects_an_answer_without_a_data_list():
    class Broken:
        def get(self, url, timeout):
            return FakeResponse({"oops": True})

    with pytest.raises(IngestError, match="no 'data' list"):
        list(arbeitnow.fetch_pages(Broken(), sleep=lambda s: None))


def test_duplicates_across_pages_are_dropped_first_copy_wins(tmp_path):
    first = posting("a", title="first copy")
    summary, _ = run([[first, posting("b")], [posting("a", title="second copy")]], tmp_path)
    rows = read_rows(summary["file"])
    assert [r["slug"] for r in rows] == ["a", "b"]
    assert rows[0]["title"] == "first copy"
    assert summary["duplicates_dropped"] == 1 and summary["postings"] == 2


def test_rows_are_stored_raw_plus_source_and_fetch_time(tmp_path):
    original = posting("a", location="London", tags=["x"], remote=False)
    summary, _ = run([[original]], tmp_path)
    (row,) = read_rows(summary["file"])
    assert row["location"] == "London"  # nothing filtered or cleaned
    assert {k: row[k] for k in original} == original
    assert row["_source"] == "arbeitnow" and row["_fetched_at"] == "2026-12-22T20:00:00+00:00"


def test_file_goes_into_a_dated_partition(tmp_path):
    summary, _ = run([[posting("a")]], tmp_path)
    assert summary["file"].endswith("arbeitnow/dt=2026-12-22/jobs.jsonl")


def test_running_twice_replaces_the_file_instead_of_doubling_it(tmp_path):
    run([[posting("a"), posting("b")]], tmp_path)
    summary, _ = run([[posting("a"), posting("b")]], tmp_path)
    assert len(read_rows(summary["file"])) == 2
    assert [p.name for p in (tmp_path / "arbeitnow" / "dt=2026-12-22").iterdir()] == ["jobs.jsonl"]


def test_empty_answer_never_overwrites_a_good_file(tmp_path):
    summary, _ = run([[posting("a")]], tmp_path)
    with pytest.raises(IngestError, match="no postings"):
        run([[]], tmp_path)
    assert len(read_rows(summary["file"])) == 1


def test_failure_halfway_leaves_the_old_file_and_no_temp_files(tmp_path):
    summary, _ = run([[posting("a")]], tmp_path)

    class DiesOnPageTwo(FakeSession):
        def get(self, url, timeout):
            if len(self.asked) == 1:
                raise ConnectionError("network died")
            return super().get(url, timeout)

    with pytest.raises(ConnectionError):
        arbeitnow.ingest(tmp_path, session=DiesOnPageTwo([[posting("x")], [posting("y")]]),
                         sleep=lambda s: None, now=lambda: NOW)
    assert [r["slug"] for r in read_rows(summary["file"])] == ["a"]
    assert [p.name for p in (tmp_path / "arbeitnow" / "dt=2026-12-22").iterdir()] == ["jobs.jsonl"]


def test_posting_without_slug_is_an_error(tmp_path):
    with pytest.raises(IngestError, match="slug"):
        run([[{"title": "no slug"}]], tmp_path)


def test_session_identifies_itself():
    assert "jobmarket" in arbeitnow.make_session().headers["User-Agent"]
