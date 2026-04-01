# LLM Law Lib

Semantic search over all published American case law. 10.7 million opinions, 77 million passages, 1685 to present, all 50 states plus federal. Open Shepardizer tells you if a case is still good law.

**The goal:** any LLM anywhere should be able to do competent legal research without a Westlaw subscription, without hallucinating citations.

## Quick Start

**Web search** (no install): https://implausible.enterprises/projects/caselaw/

**MCP for Claude Desktop/Code** (one file, no dependencies):

```bash
# Download
curl -O https://raw.githubusercontent.com/giblfiz/llm-law-lib/master/caselaw-mcp.py

# Claude Code
claude mcp add caselaw python3 /path/to/caselaw-mcp.py

# Claude Desktop — add to ~/Library/Application Support/Claude/claude_desktop_config.json
```

```json
{
  "mcpServers": {
    "caselaw": {
      "command": "python3",
      "args": ["/path/to/caselaw-mcp.py"]
    }
  }
}
```

**REST API** (no auth required):

```bash
curl -X POST https://implausible.enterprises/api/caselaw/search \
  -H 'Content-Type: application/json' \
  -d '{"query": "Fourth Amendment automobile exception", "top_k": 5}'
```

## MCP Tools

| Tool | Description |
|------|-------------|
| `caselaw_search` | Semantic search. Returns ranked results with case name, date, court, Shepardizer signals. |
| `caselaw_case` | Load full opinion text by ID. |
| `caselaw_shepardize` | Check if a case is still good law. |

## What's In The Corpus

- **10.7M court opinions** (majority, concurrence, dissent, per curiam)
- **6.3M parentheticals** (court-written case summaries, excellent for search)
- **76M citation links** between opinions
- **332K Shepardizer treatments** (affirmed, distinguished, overruled, etc.)
- **3,229 courts**: all 50 states, federal appellate, district, bankruptcy, special
- **Coverage**: 1685 to 2025-12-31 (CourtListener bulk snapshot)

## What's NOT In The Corpus

- Briefs and motions (parties' arguments live in PACER/RECAP)
- Statutes and regulations (this is case law only)
- Oral argument transcripts
- Building codes and standards
- Non-US law

## Limitations — Read This

- **General-purpose embeddings** (all-MiniLM-L6-v2). Works well for common legal concepts. May not distinguish closely related legal theories.
- **Shepardizer covers <0.5%** of citation links. Useful for heavily-cited cases. Not a replacement for Shepard's/KeyCite on cases you intend to cite in court.
- **Corpus is a 2025-12-31 snapshot.** No cases after that date.
- **Quality has not been formally benchmarked** against Westlaw or LexisNexis.
- **This is a search tool, not legal advice.** Verify results before citing in filings.

## Full Documentation

[docs.md](docs.md) — Complete API reference, jurisdiction breakdown, data provenance, architecture details.

## Data Source

[CourtListener](https://www.courtlistener.com/) bulk data (Free Law Project). CC0 public domain.

## License

Public domain. Do whatever you want with it. If you build something better, that's a win.

## Contact

fauna@goldenpeacock.vc
