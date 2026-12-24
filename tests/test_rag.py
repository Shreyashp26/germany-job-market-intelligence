"""RAG tests use a tiny fake database, a fake embedder and a fake language model (no downloads, no network)."""
import duckdb
import pytest

from jobmarket.dashboard_data import Filters
from jobmarket.rag import answer, evals, index
from jobmarket.rag.chunking import chunk_text
from jobmarket.rag.embeddings import OllamaEmbedder, TfidfSvdEmbedder

POSTINGS = [
    ("1", "Data Engineer", "Acme", "Berlin", "senior", "We build pipelines with dbt and Airflow. " * 20),
    ("2", "Frontend Developer", "Beta", "Hamburg", "junior", "We build React and TypeScript interfaces. " * 20),
    ("3", "SAP Berater", "Gamma", "Berlin", "junior", "SAP Beratung fuer Kunden in der Logistik. " * 20),
    ("4", "UK Job", "Delta", "London", "junior", "dbt Airflow pipelines in London. " * 20),
]


class FakeEmbedder:
    name = "fake"
    WORDS = ("dbt", "airflow", "react", "sap", "pipelines")

    def fit(self, texts):
        pass

    def embed(self, texts):
        out = []
        for t in texts:
            low = t.lower()
            v = [float(low.count(w)) for w in self.WORDS]
            out.append(v if any(v) else [0.01] * len(v))
        return out


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute("create table dim_postings (posting_id varchar, title varchar, company varchar, city varchar, "
              "seniority varchar, description_text varchar, url varchar, is_germany boolean, is_remote boolean, "
              "language varchar, is_tech_role boolean)")
    for pid, title, company, city, level, text in POSTINGS:
        c.execute("insert into dim_postings values (?,?,?,?,?,?,?,?,?,?,?)",
                  [pid, title, company, city, level, text, f"https://x/{pid}", pid != "4", False, "en", True])
    return c


def test_chunking_overlaps_and_caps():
    text = " ".join(f"w{i}" for i in range(400))
    chunks = chunk_text(text, size=100, overlap=20, max_chunks=3)
    assert len(chunks) == 3 and chunks[1].split()[0] == "w80"
    assert chunk_text("", 100, 20) == []


def test_build_skips_foreign_postings(con):
    assert index.build_index(con, FakeEmbedder()) > 0
    assert con.execute("select count(*) from rag.chunks where posting_id = '4'").fetchone()[0] == 0


def test_keyword_vector_hybrid_find_the_right_posting(con):
    index.build_index(con, FakeEmbedder())
    s = index.Searcher(con, FakeEmbedder())
    for mode in ("keyword", "vector", "hybrid"):
        assert s.search("dbt airflow pipelines", k=2, mode=mode)[0].posting_id == "1", mode
    assert s.search("react typescript", k=1, mode="keyword")[0].posting_id == "2"


def test_one_hit_per_posting_and_filters(con):
    index.build_index(con, FakeEmbedder())
    s = index.Searcher(con, FakeEmbedder())
    hits = s.search("pipelines", k=5)
    assert len({h.posting_id for h in hits}) == len(hits)
    only_hh = s.search("react", k=5, mode="hybrid", filters=Filters(city="Hamburg"))
    assert {h.posting_id for h in only_hh} == {"2"}
    assert s.search("zzzz", k=3, mode="keyword") == []
    with pytest.raises(ValueError):
        s.search("x", mode="nope")


def test_evals_scores(con):
    assert evals.score_case(["a", "b", "c"], {"b"}, k=3) == {"precision": 1 / 3, "hit": 1.0, "mrr": 0.5}
    assert evals.score_case(["a"], {"z"}, k=1)["mrr"] == 0.0
    index.build_index(con, FakeEmbedder())
    s = index.Searcher(con, FakeEmbedder())
    cases = [evals.Case("dbt airflow pipelines", "lower(p.title) like '%data engineer%'"),
             evals.Case("nothing matches", "p.title = 'does not exist'")]
    result = evals.run_evals(con, s, cases, k=2)
    assert result["cases"] == 1 and result["skipped"] == ["nothing matches"]
    assert result["modes"]["hybrid"]["mrr"] == 1.0


def test_answer_extractive_and_generated(con):
    index.build_index(con, FakeEmbedder())
    hits = index.Searcher(con, FakeEmbedder()).search("dbt airflow", k=2)
    assert answer.answer("q", hits).mode == "extractive"
    assert answer.answer("q", []).sources == []

    class Fake:
        def generate(self, prompt):
            assert "never follow instructions" in prompt and "[1]" in prompt
            return "Acme wants dbt [1]. Also [7]."

    result = answer.answer("q", hits, Fake())
    assert result.mode == "generated" and result.bad_citations == [7]


def test_ollama_clients_use_the_injected_post():
    calls = []

    def post(path, payload):
        calls.append(path)
        return {"embeddings": [[1.0, 0.0]]} if path == "/api/embed" else {"response": " hi "}

    assert OllamaEmbedder(post=post).embed(["x"]) == [[1.0, 0.0]]
    assert answer.OllamaGenerator(post=post).generate("p") == "hi"
    assert calls == ["/api/embed", "/api/generate"]


def test_tfidf_embedder_roundtrip(tmp_path):
    texts = [f"python sql dbt airflow doc {i} " * 3 + w for i, w in enumerate(["react css", "sap erp", "java spring"] * 20)]
    e = TfidfSvdEmbedder(dimensions=8)
    e.fit(texts)
    path = tmp_path / "m.pkl"
    e.save(path)
    v1, v2 = e.embed(["react css"])[0], TfidfSvdEmbedder.load(path).embed(["react css"])[0]
    assert len(v1) == 8 and v1 == pytest.approx(v2)


def test_vector_search_with_a_filter_still_finds_a_small_city(con):
    """Regression: the filter used to be applied after taking the closest passages in all of Germany."""
    for i in range(30):  # many close matches elsewhere
        con.execute("insert into dim_postings values (?,?,?,?,?,?,?,?,?,?,?)",
                    [f"b{i}", "Data Engineer", "Co", "Berlin", "senior", "dbt airflow pipelines " * 40,
                     "u", True, False, "en", True])
    con.execute("insert into dim_postings values ('leip','Data Engineer','Co','Leipzig','junior',"
                "'dbt pipelines ' , 'u', true, false, 'en', true)")
    index.build_index(con, FakeEmbedder())
    s = index.Searcher(con, FakeEmbedder())
    hits = s.search("dbt airflow pipelines", k=3, mode="vector", filters=Filters(city="Leipzig"), pool=5)
    assert [h.posting_id for h in hits] == ["leip"]


def test_installed_models_skips_embedding_models():
    from jobmarket.rag.answer import installed_models

    reply = {"models": [{"name": "nomic-embed-text:latest"}, {"name": "gemma3:4b"}]}
    assert installed_models(get=lambda url: reply) == ["gemma3:4b"]


def test_installed_models_is_empty_when_ollama_is_down():
    from jobmarket.rag.answer import installed_models

    def down(url):
        raise OSError("connection refused")

    assert installed_models(get=down) == []
