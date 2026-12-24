"""Ask the job market: search the postings by meaning and see the sources."""
import os
from pathlib import Path

import streamlit as st

from jobmarket import dashboard_data as dd
from jobmarket.rag import answer as answer_module
from jobmarket.rag import index
from jobmarket.rag.__main__ import MODEL, load_embedder

DB = Path(os.environ.get("JOBMARKET_DB", Path(__file__).resolve().parents[2] / "data" / "jobs.duckdb"))

st.set_page_config(page_title="Ask the job market", layout="wide")
st.title("Ask the job market")
st.write("Describe a role in your own words. The search compares your text with passages of real postings and shows "
         "which postings match, with the matching passage, so you can check every result.")

if not DB.exists():
    st.error(f"No database at {DB}. Run the pipeline first.")
    st.stop()


@st.cache_resource(max_entries=1)
def connect(path: str, stamp: float):
    # a private copy, so this page never blocks the pipeline from writing the real file
    return dd.open_snapshot(Path(path))


con = connect(str(DB), dd.db_stamp(DB))
has_index = con.execute("select count(*) from information_schema.tables where table_schema = 'rag'").fetchone()[0]
if not has_index:
    st.info("There is no search index yet. Build it once with: `python -m jobmarket.rag build`")
    st.stop()


@st.cache_resource(max_entries=1)
def searcher_for(path: str, stamp: float, model_file: str):
    connection = connect(path, stamp)
    return index.Searcher(connection, load_embedder(connection, Path(model_file)))


try:
    searcher = searcher_for(str(DB), dd.db_stamp(DB), str(MODEL))
except SystemExit as problem:
    st.error(str(problem))
    st.stop()

with st.sidebar:
    st.header("Search settings")
    city = st.selectbox("City", ["All Germany", *dd.city_options(con)])
    level = st.selectbox("Level", ["All", "student", "junior", "experienced", "senior", "unspecified"])
    mode = st.radio("Search type", ["hybrid", "keyword", "vector"],
                    help="keyword = exact words (BM25); vector = related meaning; hybrid = both merged")
    count = st.slider("Results", 3, 15, 5)
    use_llm = st.checkbox("Write an answer with a local model (needs Ollama)")
    llm_model = None
    if use_llm:
        models = answer_module.installed_models()
        if models:
            llm_model = st.selectbox("Ollama model", models)
        else:
            st.warning("No model found. Start Ollama and run: `ollama pull llama3.2`")

question = st.text_input("Your question or role description",
                         placeholder="junior data engineer with Python and SQL, remote")
if question:
    filters = dd.Filters(city=None if city == "All Germany" else city,
                         seniority=None if level == "All" else level)
    hits = searcher.search(question, k=count, mode=mode, filters=filters)
    generator = answer_module.OllamaGenerator(llm_model) if llm_model else None
    try:
        result = answer_module.answer(question, hits, generator)
    except (OSError, ValueError, KeyError) as problem:  # Ollama not running, model missing, and so on
        st.error(f"The local model could not answer ({problem}). Showing the matching postings instead.")
        result = answer_module.answer(question, hits, None)
    if result.mode == "generated":
        st.subheader("Answer")
        st.write(result.text)
        if result.bad_citations:
            st.warning(f"The answer cites sources that do not exist: {result.bad_citations}. Do not trust it.")
        st.caption("Written by a small local model from the sources below. Check the sources.")
    st.subheader(f"Top {len(result.sources)} postings")
    if not result.sources:
        st.warning("No matching postings. Try fewer filters or other words.")
    for number, hit in enumerate(result.sources, start=1):
        place = f" ({hit.city})" if hit.city else ""
        st.markdown(f"**[{number}] {hit.title}**, {hit.company}{place}  \n[open posting]({hit.url})")
        st.caption(hit.passage[:500] + ("..." if len(hit.passage) > 500 else ""))
