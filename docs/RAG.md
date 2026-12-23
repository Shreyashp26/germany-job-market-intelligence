# Ask the job market (search over posting text)

Local and free: no account, no API key, no cost.

```bash
pip install -e ".[pipeline,dashboard,rag]"
python -m jobmarket.rag build                       # chunk, embed, store in DuckDB (about 15 s)
python -m jobmarket.rag ask "junior data engineer, Python and SQL" --level junior
python -m jobmarket.rag evals                       # measure search quality
streamlit run dashboard/app.py                      # then open the "Ask the job market" page
```

## How it works

1. Each German posting is cut into passages of about 150 words (25 words overlap, at most 8 per posting).
   The title, company and city are added in front of each passage when searching.
2. Each passage becomes a 128-number vector (TF-IDF followed by SVD, trained on the postings themselves).
   Optional: `--embedder ollama` uses the `nomic-embed-text` model from a local Ollama instead.
3. Passages and vectors are stored in DuckDB (`rag.chunks`). Vector search is one SQL query with
   `list_cosine_similarity`, compared with every passage. At about 8,600 passages this takes milliseconds.
4. Three search modes: keyword (BM25), vector, and hybrid (both rankings merged by reciprocal rank fusion).
   Results show the best passage per posting, so every result can be checked against the source text.
5. Optional answer writing: `ask ... --llm llama3.2` sends the sources to a local Ollama model with the rule
   "answer only from the sources and cite them". Citations that do not exist are flagged.

## Measured on the real data (4,447 postings, 8,614 passages, 10 questions)

| Search | precision@5 | hit@5 | MRR |
|---|---|---|---|
| keyword (BM25) | 0.80 | 1.00 | 0.87 |
| vector (TF-IDF+SVD) | 0.52 | 0.90 | 0.78 |
| hybrid | 0.76 | 1.00 | 1.00 |

## Limits, stated plainly

* The "right answers" are decided by rules over job titles, and the search also reads titles, so keyword search
  has a built-in advantage. 10 questions is small. Use the numbers to catch regressions, not as a benchmark.
* The vectors come from word statistics, not a neural model. They find related wording within these postings,
  but they do not understand meaning the way a neural embedding does. Try `--embedder ollama` and compare
  with `evals` (not measured yet).
* Hybrid has the best first result, but not better precision@5 than keyword here.
* No language model is needed for search. The answer-writing path was tested with a fake model only, never with a
  real Ollama model.
* Brute-force vector search is fine at this size. A vector database (Chroma, pgvector, Qdrant) adds approximate
  indexes for millions of passages. This project does not use one.
* Posting texts belong to their publishers: the index lives in the git-ignored database and is never committed.
