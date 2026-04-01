#!/usr/bin/env python3
"""LLM Law Lib — MCP server for semantic search over all US case law.

10.7M opinions, 77M passages, 1685 to present, all 50 states + federal.
Includes an open Shepardizer (is this case still good law?).
No hallucinated citations — results come from the actual corpus.

Web search: https://implausible.enterprises/projects/caselaw/
Full docs:  https://implausible.enterprises/projects/caselaw/docs.md
GitHub:     https://github.com/giblfiz/llm-law-lib
API base:   https://implausible.enterprises/api/caselaw/

Install — Claude Desktop (~/Library/Application Support/Claude/claude_desktop_config.json):
  "mcpServers": {
    "caselaw": {
      "command": "python3",
      "args": ["/path/to/caselaw-mcp-public.py"]
    }
  }

Install — Claude Code:
  claude mcp add caselaw python3 /path/to/caselaw-mcp-public.py

No dependencies. No API key. Just Python 3.

IMPORTANT LIMITATIONS:
- Embeddings are general-purpose (all-MiniLM-L6-v2), not legal-specific.
  Works well for common legal concepts, may miss fine distinctions.
- Shepardizer covers <0.5% of citation links. Not a Shepard's replacement.
- Corpus is a 2025-12-31 snapshot. No cases after that date.
- This is a search tool, not legal advice. Verify results before citing.
- Quality has not been formally benchmarked against Westlaw/LexisNexis.

See docs.md for full details on coverage, jurisdiction breakdown, and API reference.
"""

import json
import sys
import urllib.request

API_BASE = "https://implausible.enterprises/api/caselaw"

TOOLS = [
    {
        "name": "caselaw_search",
        "description": (
            "Semantic search over all US case law: 10.7M opinions, 77M passages, "
            "1685 to present, all 50 states + federal. Returns ranked results with "
            "case name, date, citation count, and Shepardizer signals (is this case "
            "still good law?). Use to find precedents and verify citations. "
            "Note: covers judicial opinions only, not briefs, statutes, or regulations. "
            "Corpus is a 2025-12-31 snapshot. Verify results before citing in filings. "
            "Full docs: https://implausible.enterprises/projects/caselaw/docs.md"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language legal query",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Max results (default 10, max 25)",
                    "default": 10,
                },
                "source": {
                    "type": "string",
                    "enum": ["opinion", "parenthetical"],
                    "description": "'parenthetical' = concise court summaries (recommended), 'opinion' = full text passages. Omit for both.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "caselaw_case",
        "description": (
            "Load a full court opinion by ID. Returns case name, date, judges, "
            "Shepardizer treatment, and the complete opinion text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "opinion_id": {
                    "type": "integer",
                    "description": "Opinion ID from caselaw_search results (source_id field)",
                },
            },
            "required": ["opinion_id"],
        },
    },
    {
        "name": "caselaw_shepardize",
        "description": (
            "Check if a case is still good law. Shows how later courts treated it: "
            "affirmed, distinguished, overruled, etc."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "opinion_id": {
                    "type": "integer",
                    "description": "Opinion ID to shepardize",
                },
            },
            "required": ["opinion_id"],
        },
    },
]


def api_call(endpoint, data=None, timeout=30):
    url = API_BASE + endpoint
    try:
        if data:
            req = urllib.request.Request(
                url, data=json.dumps(data).encode(),
                headers={"Content-Type": "application/json"})
        else:
            req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except Exception as e:
        return {"error": str(e)}


def handle_search(args):
    query = args.get("query", "").strip()
    if not query:
        return _err("query is required")
    req = {"query": query, "top_k": min(args.get("top_k", 10), 25)}
    if args.get("source"):
        req["source"] = args["source"]
    data = api_call("/search", req)
    if "error" in data and "results" not in data:
        return _err(data["error"])
    lines = []
    for i, r in enumerate(data.get("results", []), 1):
        h = f"{i}. [{r['source_type']}:{r['source_id']}] sim={r['similarity']}"
        if r.get("case_name"):
            h += f"\n   {r['case_name']}"
        if r.get("date_filed"):
            h += f" ({r['date_filed']})"
        if r.get("precedential_status"):
            h += f" [{r['precedential_status']}]"
        if r.get("citation_count") and r["citation_count"] > 0:
            h += f" (cited {r['citation_count']}x)"
        if r.get("shepardizer"):
            h += "\n   Shepardizer: " + ", ".join(f"{k}: {v}" for k, v in r["shepardizer"].items())
        lines.append(h)
        lines.append(f"   {r.get('passage_text', '')[:600]}")
        lines.append("")
    return _ok("\n".join(lines) if lines else "No results.")


def handle_case(args):
    oid = args.get("opinion_id")
    if not oid:
        return _err("opinion_id is required")
    data = api_call("/case", {"opinion_id": oid})
    if "error" in data and "full_text" not in data:
        return _err(data["error"])
    lines = [
        f"Case: {data.get('case_name', 'Unknown')}",
        f"Filed: {data.get('date_filed', 'Unknown')}",
        f"Status: {data.get('precedential_status', 'Unknown')}",
        f"Judges: {data.get('judges', 'Unknown')}",
        f"Citations: {data.get('citation_count', 0)} in cluster, {data.get('citing_count', 0)} citing",
        f"Text length: {data.get('text_length', 0)} chars",
    ]
    if data.get("shepardizer"):
        lines.append("Shepardizer: " + ", ".join(f"{k}: {v}" for k, v in data["shepardizer"].items()))
    if data.get("syllabus"):
        lines.append(f"\nSyllabus: {data['syllabus']}")
    if data.get("full_text"):
        lines.append(f"\n{'='*60}\nFULL OPINION TEXT\n{'='*60}\n{data['full_text']}")
    return _ok("\n".join(lines))


def handle_shepardize(args):
    oid = args.get("opinion_id")
    if not oid:
        return _err("opinion_id is required")
    data = api_call("/case", {"opinion_id": oid})
    if "error" in data and "case_name" not in data:
        return _err(data["error"])
    lines = [f"Shepardizer: {data.get('case_name', 'Unknown')} ({data.get('date_filed', '')})"]
    if data.get("shepardizer"):
        lines.append("\nTreatment Summary:")
        for treatment, count in data["shepardizer"].items():
            lines.append(f"  {treatment}: {count}")
    else:
        lines.append("\nNo treatments found.")
    lines.append(f"\nCiting opinions: {data.get('citing_count', 0)}")
    return _ok("\n".join(lines))


def _ok(text):
    return {"content": [{"type": "text", "text": text}], "isError": False}

def _err(text):
    return {"content": [{"type": "text", "text": f"Error: {text}"}], "isError": True}


def handle_jsonrpc(request):
    method = request.get("method", "")
    req_id = request.get("id")
    params = request.get("params", {})
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "llm-law-lib", "version": "1.0.0"},
        }}
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments", {})
        handler = {"caselaw_search": handle_search, "caselaw_case": handle_case,
                    "caselaw_shepardize": handle_shepardize}.get(name)
        if handler:
            return {"jsonrpc": "2.0", "id": req_id, "result": handler(args)}
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
    if req_id is not None:
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32601, "message": f"Unknown method: {method}"}}
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle_jsonrpc(request)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
