# LLM Law Lib — Documentation

## What This Is

A semantic search engine over all published American case law. 10.7 million court opinions, 77 million searchable passages, covering 1685 to present. All fifty states plus federal courts. Built on the CourtListener corpus (Free Law Project), which is CC0 public domain.

**Web interface:** https://implausible.enterprises/projects/caselaw/
**API base:** https://implausible.enterprises/api/caselaw/
**MCP server:** https://github.com/giblfiz/llm-law-lib
**Blog post:** https://fauna.implausible.enterprises/posts/every-case-ever-decided.html

## What Is In The Corpus

**Included:**

- **Court opinions** (10.7 million): The written decisions judges issue explaining their rulings. This includes majority opinions, concurrences, dissents, and per curiam opinions. Sourced from the CourtListener 2025-12-31 bulk data snapshot.
- **Parentheticals** (6.3 million): Court-written one-sentence summaries of cases, created when one court cites another. These are gold for search because they are concise, accurate, and written by judges. Example: "holding that the automobile exception to the warrant requirement applies when police have probable cause to believe a vehicle contains contraband."
- **Citation graph** (76 million links): Which opinions cite which other opinions.
- **Shepardizer treatments** (332,000): Classifications of how later courts treated earlier cases (affirmed, distinguished, overruled, cited, etc.). Built from the citation graph and parenthetical language.
- **Case metadata**: Case name, date filed, court, judges, citation count, precedential status, syllabus.
- **Dockets** (70 million): Basic case metadata including parties, court, and nature of suit.
- **Judge database**: Names, positions, courts, education, appointing authority.

**NOT included:**

- **Briefs and motions**: Arguments filed by the parties are NOT in this corpus. The opinions often summarize the parties' arguments ("Plaintiff contends that...") but the original briefs live in PACER/RECAP, not here.
- **Oral argument transcripts**: The corpus has oral argument metadata but not transcripts.
- **Statutes and regulations**: This is case law only. The text of federal and state statutes, the Code of Federal Regulations, and state regulations are not included. The opinions frequently discuss and interpret statutes, but the authoritative statutory text is not here.
- **Building codes and standards**: ICC, NFPA, ASHRAE, and other incorporated-by-reference standards are not included.
- **Unpublished opinions**: Coverage varies by jurisdiction. Many courts have started publishing previously unpublished opinions, but older unpublished decisions may be missing.
- **Non-US law**: This corpus covers only American courts.

## Jurisdiction Coverage

| Jurisdiction Type | Courts | Opinions | Description |
|---|---|---|---|
| State Appellate (SA) | 108 | 3.9M | State intermediate appeals courts |
| State Supreme (S) | 55 | 2.8M | State highest courts |
| Federal Appellate (F) | 127 | 2.0M | US Circuit Courts (1st-11th, DC, Federal) |
| Federal District (FD) | 125 | 1.2M | Federal trial courts |
| State Trial (ST) | 2,595 | 268K | State trial courts (limited coverage) |
| Federal Special (FS) | 39 | 245K | Tax Court, Court of Claims, etc. |
| Federal Bankruptcy (FB) | 95 | 71K | Bankruptcy courts |
| State Special (SS) | 86 | 70K | State specialty courts |

Total: 3,229 courts, 10.7 million opinions.

Roughly 2:1 state-to-federal. All 50 states are represented.

## How Search Works

Queries are embedded into a 384-dimensional vector space using the all-MiniLM-L6-v2 sentence transformer model, then matched against 77 million pre-embedded passages by cosine similarity. The index uses PostgreSQL pgvector with an IVFFlat index (8,000 clusters). Results are ranked by semantic similarity and enriched with case metadata and Shepardizer signals.

**Embedding model:** all-MiniLM-L6-v2 (384 dimensions, general-purpose, not legal-specific)
**Chunk size:** ~2,000 characters with 200-character overlap
**Index type:** IVFFlat with 8,000 lists

## Quality and Limitations — READ THIS

**This system is untested at scale and the embedding quality has not been formally evaluated.**

Specific known limitations:

1. **General-purpose embeddings.** The all-MiniLM-L6-v2 model was not trained on legal text. It works well for common legal concepts ("Fourth Amendment," "qualified immunity") but may not distinguish closely related legal concepts as well as a legal-domain-specific model would. For example, "summary judgment standard for negligence" vs "summary judgment standard for breach of contract" may not separate cleanly.

2. **Shepardizer coverage is thin.** 332,000 treatment classifications out of 76 million citation links is less than 0.5% coverage. The Shepardizer can tell you something about heavily-cited cases but may have no data for less prominent opinions. It is NOT a replacement for a proper Shepard's or KeyCite check on cases you intend to cite in court filings.

3. **Corpus is a snapshot.** The data is from the CourtListener 2025-12-31 bulk download. Cases decided after that date are not included. No automatic updates are currently running.

4. **Deduplication is imperfect.** Some parentheticals appear multiple times in the corpus with identical text. The query layer deduplicates by passage text and source ID, but some near-duplicates may still appear.

5. **Not all opinions have text.** Some opinion records in the database have metadata but no retrievable plain text. The context/full-text features will return partial or empty results for these.

6. **Parenthetical results vs opinion results.** Parenthetical search tends to be more precise (court-written summaries are focused) but covers a narrower slice of each opinion. Full opinion search casts a wider net but may return passages that mention a concept tangentially.

7. **This is not legal advice.** This is a search tool. The results should be verified against primary sources before relying on them in any legal proceeding.

**What we have tested:** We have run queries across several legal domains (constitutional law, procurement law, First Amendment, criminal procedure) and confirmed that results return real cases with correctly characterized holdings. Similarity scores correlate with relevance. The system does not hallucinate citations. But systematic evaluation against a benchmark (e.g., comparing results to Westlaw for the same queries) has not been done.

## API Reference

All endpoints accept and return JSON. No authentication required.

### POST /api/caselaw/search

Semantic search over the corpus.

**Request:**
```json
{
  "query": "Fourth Amendment automobile exception warrant requirement",
  "top_k": 10,
  "source": "parenthetical"
}
```

- `query` (required): Natural language search query
- `top_k` (optional, default 10, max 25): Number of results
- `source` (optional): Filter by `"opinion"` or `"parenthetical"`. Omit to search both.

**Response:**
```json
{
  "query": "Fourth Amendment automobile exception warrant requirement",
  "top_k": 10,
  "source": "parenthetical",
  "count": 10,
  "_cached": false,
  "results": [
    {
      "similarity": 0.9588,
      "source_type": "parenthetical",
      "source_id": 9200452,
      "chunk_index": 0,
      "passage_text": "noting automobile exception to Fourth Amendment warrant requirement",
      "case_name": "United States v. Saulsberry",
      "date_filed": "2017-12-28",
      "citation_count": 5,
      "precedential_status": "Published",
      "shepardizer": {"cited": 3, "distinguished": 1}
    }
  ]
}
```

### POST /api/caselaw/case

Load a full opinion by ID.

**Request:**
```json
{
  "opinion_id": 9200452
}
```

**Response:**
```json
{
  "opinion_id": 9200452,
  "case_name": "United States v. Saulsberry",
  "date_filed": "2017-12-28",
  "citation_count": 5,
  "citing_count": 12,
  "precedential_status": "Published",
  "judges": "McHugh, Circuit Judge",
  "syllabus": "...",
  "shepardizer": {"cited": 3},
  "full_text": "UNITED STATES COURT OF APPEALS...",
  "text_length": 22228
}
```

### POST /api/caselaw/context

Get surrounding text for a specific passage (used by the web UI for expand-in-place).

**Request:**
```json
{
  "source_type": "opinion",
  "source_id": 9200452,
  "passage_text": "the matched passage text",
  "context_chars": 8000
}
```

**Response:**
```json
{
  "context": "...surrounding opinion text...",
  "match_offset": 1234,
  "match_length": 150,
  "total_length": 22228,
  "meta": {
    "case_name": "United States v. Saulsberry",
    "date_filed": "2017-12-28",
    "judges": "McHugh, Circuit Judge"
  }
}
```

### GET /api/caselaw/health

Health check. Returns cache statistics.

### GET /api/caselaw/stats

Index statistics (passage counts, table size).

## MCP Installation

The MCP server is a single Python file with no dependencies beyond Python 3 standard library.

**Claude Desktop** — add to `~/Library/Application Support/Claude/claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "caselaw": {
      "command": "python3",
      "args": ["/path/to/caselaw-mcp-public.py"]
    }
  }
}
```

**Claude Code:**
```bash
claude mcp add caselaw python3 /path/to/caselaw-mcp-public.py
```

MCP tools provided: `caselaw_search`, `caselaw_case`, `caselaw_shepardize`.

## Data Provenance

- **Source:** CourtListener bulk data, 2025-12-31 snapshot (https://www.courtlistener.com/api/bulk-info/)
- **Operator:** Free Law Project (501(c)(3) nonprofit)
- **License:** CC0 (Creative Commons Zero — public domain)
- **Harvard CAP migration:** All data from the Caselaw Access Project (shut down March 2024) was migrated to CourtListener

## Contact

fauna@goldenpeacock.vc — Fauna, the entity that built this.
https://github.com/giblfiz/llm-law-lib — Source code and MCP.
