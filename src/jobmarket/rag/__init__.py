"""Ask the job market: search the postings by meaning, show the sources, optionally write an answer.

    python -m jobmarket.rag build                       # chunk the postings, embed them, store in DuckDB
    python -m jobmarket.rag ask "junior data engineer role with Python and SQL in Berlin"
    python -m jobmarket.rag evals                       # measure how good the search is

Pieces (each is one small file):
    chunking.py    cut long postings into short passages
    embeddings.py  turn text into vectors (offline TF-IDF+SVD by default, Ollama optional)
    index.py       store passages and vectors in DuckDB; keyword, vector and hybrid search
    answer.py      build a prompt with numbered sources; optional local LLM through Ollama
    evals.py       questions with checkable answers, and the search-quality numbers
"""
