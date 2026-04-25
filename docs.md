# LLM Law Library

Open legal research infrastructure for AI. Any LLM, anywhere, can do competent legal research without a Westlaw subscription and without hallucinating citations.

**Free. Open. Court-admissible.**

## What's In The Box

| Component | Coverage | Details |
|-----------|----------|---------|
| **Caselaw** | 10.7M opinions, 77M passages | 1685-present, all 50 states + federal. Semantic vector + BM25 lexical + hybrid search. |
| **Statutes** | 1.9M sections, 52 jurisdictions | All 50 states + DC + federal (US Code). BM25 deterministic search. |
| **Definitions** | 876K pointers, 210K unique terms | Where each legal term is statutorily defined, across all jurisdictions. |
| **Shepardizer v2** | 3.7M treatments | How later courts treated each case: affirmed, overruled, reversed, etc. |
| **Red Flags** | 6,600+ signals | Terms used in statutes but not defined — the gaps a lawyer needs to know about. |

### Data Sources

- **Caselaw:** [CourtListener](https://www.courtlistener.com/) / [Free Law Project](https://free.law/). CC0 public domain.
- **Statutes:** Scraped from official state legislative websites + OLRC USLM XML for federal. Public law.
- **Embeddings:** [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) (384-dim), pgvector IVFFlat.
- **BM25:** [ParadeDB pg_search](https://www.paradedb.com/) (Tantivy/Rust).

## Access

### MCP Server (Claude Code / Claude Desktop)

The `llm-law-library` MCP server exposes 9 tools:

| Tool | Description |
|------|-------------|
| `caselaw_search` | Search court opinions — hybrid/bm25/vector modes |
| `caselaw_case` | Load full opinion text by ID |
| `caselaw_shepardize` | Check if a case is still good law |
| `statute_search` | Search statutory codes (all 52 jurisdictions) |
| `statute_section` | Load full statute section text + definitions + red flags |
| `term_search` | Look up where a legal term is defined across states |
| `jurisdiction_terms` | List all defined terms for a jurisdiction |
| `law_library_help` | Built-in documentation and usage guide |
| `law_library_stats` | Index statistics |

### REST API

Base URL: `https://implausible.enterprises/api/caselaw/`

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/search` | POST | Caselaw search (mode: bm25/vector/hybrid) |
| `/api/case` | POST | Full opinion text |
| `/api/caselaw/verify` | POST | Verify a single citation |
| `/api/caselaw/verify-brief` | POST | Extract and verify all citations in text |
| `/api/statute/search` | POST | Statute search |
| `/api/statute/section` | POST | Full statute section |
| `/api/term/search` | POST | Term/definition lookup |
| `/api/term/jurisdiction` | POST | Jurisdiction term list |
| `/api/stats` | GET | Index statistics |

### Web UI

`https://implausible.enterprises/projects/caselaw/`

## Key Concepts

### Shepardizer

Named after Shepard's Citations (1873). Tracks how later courts treated earlier decisions. Built from the CourtListener citation graph: 3.7M classified treatments across 16 granular types.

**Severity hierarchy:** overruled > abrogated > reversed > vacated > superseded > questioned > distinguished > limited > criticized > modified

If a case has been overruled or reversed, it may no longer be good law. The Shepardizer catches this automatically.

### Red Flags (Used-But-Undefined)

The most dangerous gap in legal research is a definition you don't know exists. A lawyer briefs the ordinary meaning of a term, but the statute defines it to include or exclude key categories.

Red flags detect this: a term is heavily used in a jurisdiction's statutes but has no statutory definition found there. Four possible causes:

1. **Cross-reference gap** — definition exists in a general definitions chapter we haven't linked
2. **Cross-reference we missed** — "fiduciary has the meaning given in 15 U.S.C. § 80a-2"
3. **Common-law reliance** — legislature intentionally uses common-law meaning (legitimate, worth flagging)
4. **Recall gap** — we missed something in extraction

All four are worth surfacing. Cases 1-2 are actionable; case 3 is informative; case 4 improves the system.

### Definition Pointers

We store *where* terms are defined, not the definitions themselves. "Person" might have 40 different statutory definitions across 30 jurisdictions, each with different scope ("as used in this chapter," "for purposes of this title," etc.). We point you to the right section; you read it in context.

**Signal types** (trust hierarchy, highest first):
- `xml_structured` — from authoritative XML source (federal USLM)
- `caselaw_cite` — found in court opinions citing the statute as defining this term
- `bm25_pattern` — found via BM25 phrase search (linking phrases: "means," "shall include," etc.)
- `flash_classification` — LLM-classified definition section
- `red_flag` — term used but not defined in this jurisdiction

### Search Modes (Caselaw)

| Mode | Best For | How It Works |
|------|----------|-------------|
| `hybrid` (default) | General legal research | Fuses BM25 + vector via Reciprocal Rank Fusion |
| `bm25` | Exact citations, party names | Deterministic lexical search — same query always returns same results |
| `vector` | Conceptual queries | Semantic similarity via 384-dim embeddings |

**Determinism matters for law.** If a lawyer cites "I searched for X and got Y," BM25 mode guarantees reproducibility. This is a malpractice defense requirement.

## Jurisdiction Codes

- **Federal:** `federal`
- **States:** `state:XX` where XX is the two-letter code (e.g., `state:CA`, `state:NY`, `state:TX`)
- **DC:** `state:DC`

All 50 states + DC + federal are loaded and searchable.

## Architecture

```
Client (MCP/API/Web)
  -> fauna-box API (port 8030, LRU cache, CORS)
  -> HTTP -> Mac server (port 8031, embedding model in memory)
  -> PostgreSQL 17 + pgvector + ParadeDB pg_search
```

Two-box architecture: fauna-box runs the API/proxy/MCP layer; Mac hosts the PostgreSQL corpus with pgvector and ParadeDB.

## Database Tables

### Caselaw
- `rag_passages` — 77M passages with 384-dim embeddings (117 GB index)
- `opinion_search` — 10.7M opinions, denormalized BM25 index
- `shepardizer_treatment_v2` — 3.7M citation treatments

### Statutes
- `statute_search` — 1.9M sections with BM25 index, all 52 jurisdictions

### Definitions
- `definition_pointers` — 876K rows, where terms are defined
- `term_registry` — 210K unique legal terms
- `extracted_definitions` — 715K extracted definition records
- `definition_embeddings` — 135K definition embeddings for alias discovery
- `statute_embeddings` — 1.79M statute section embeddings
- `term_aliases` — 160 LLM-confirmed cross-state term aliases

## Scripts

### Shepardizer v2
- `scripts/shepardizer-v2-pass1.py` — Citation graph + regex treatment classification
- `scripts/shepardizer-v2-pass2.py` — Haiku verification of treatments
- `scripts/shepardizer-v2-gemini-grinder.py` — Gemini Batch verification (50% cheaper)
- `scripts/shepardizer-driver.py` — Autonomous verification driver

### Definition Discovery
- `scripts/statutes/bm25_definition_seed.py` — BM25 phrase search across statute corpus
- `scripts/statutes/batch_classify_all.py` — Gemini Batch API classification
- `scripts/statutes/batch_extract_all.py` — Gemini Batch API extraction
- `scripts/statutes/batch_red_flags_all.py` — Used-but-undefined scan (SQL only, no LLM)
- `scripts/statutes/{xx}_full_cook/` — Per-state processing directories

### BM25
- `scripts/bm25/01_schema.sql` — opinion_search table + extraction function
- `scripts/bm25/03_index.sql` — BM25 index with field boosts
- `scripts/bm25/run_eval.py` — Evaluation harness (30 queries)

## License

Caselaw corpus: CC0 (CourtListener/Free Law Project).
Statutory text: Public law, not copyrightable.
Code: This project.
