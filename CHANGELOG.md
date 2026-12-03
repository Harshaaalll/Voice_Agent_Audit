# Changelog

## 0.1.0 - unreleased
- Synthetic Hinglish payment-reminder scenarios, `static`/`pruned`/`rag` prompt variants, mock/Ollama/Gemini backends.
- Rule checks (`checks.py`) that return a failure detail instead of raising on malformed output; lakh-grouped amounts (1,50,000) are caught.
- LLM judge with Cohen's kappa against human labels, plus position and verbosity bias probes.
- Translation metrics (BLEU, chrF, fact check), metamorphic tests, RAG retrieval evaluation, 13 policy-rule checks.
- FastAPI service with PostgreSQL/pgvector, Redis worker, Langfuse and LangSmith tracing, dashboard, optional TTS spike.
- Not yet measured: judge-vs-human agreement, translation metric-vs-human correlation, reviewed retrieval gold.
