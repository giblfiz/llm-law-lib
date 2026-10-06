#!/usr/bin/env python3
"""Caselaw RAG API server — serves semantic search over US case law.

Runs on fauna-box, proxies queries to Mac summer home via SSH.
Includes an LRU embedding cache for repeat queries.

Endpoints:
  POST /api/search            — semantic search (accepts text query or pre-computed embedding)
  POST /api/caselaw/verify    — verify a single citation via eyecite + Mac lookup
  POST /api/caselaw/verify-brief — extract and verify all citations in a legal brief
  GET  /api/stats             — index statistics
  GET  /api/health            — health check
"""

import hashlib
import json
import subprocess
import threading
import time
from collections import OrderedDict
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlparse

from eyecite import get_citations
from eyecite.models import FullCaseCitation

MAC_QUERY_URL = "http://summerhome:8031"
PORT = 8030

# Embedding cache — LRU, keyed on (query_text, top_k, source)
CACHE_MAX = 10000
_cache = OrderedDict()
_cache_lock = threading.Lock()
_cache_hits = 0
_cache_misses = 0


def cache_key(query: str, top_k: int, source: str | None, mode: str = "hybrid") -> str:
    raw = f"{query.strip().lower()}|{top_k}|{source or ''}|{mode}"
    return hashlib.sha256(raw.encode()).hexdigest()


def cache_get(key: str) -> dict | None:
    global _cache_hits
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            _cache_hits += 1
            return _cache[key]
    return None


def cache_put(key: str, value: dict):
    global _cache_misses
    with _cache_lock:
        _cache_misses += 1
        _cache[key] = value
        _cache.move_to_end(key)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)


# Rate limiting — per-IP, 100 req/min for verify endpoints
RATE_LIMIT = 100
RATE_WINDOW = 60  # seconds
_rate_tracker = {}  # ip -> [timestamps]
_rate_lock = threading.Lock()

TREATMENT_DISCLAIMER = (
    "Treatment data is an automated, unreviewed research signal. Counts and the "
    "'worst' label can be noisy or misattributed and are not a good-law verdict. "
    "Inspect the later opinions and use an authoritative citator where the stakes "
    "require it. The data may also miss implicit overruling, superseding statutes, "
    "and circuit splits. Not legal advice."
)

GET_HELP = """LLM LAW LIBRARY — URL-ONLY ACCESS

This interface is for capable language models that can open ordinary web URLs
but cannot install an MCP server, send POST bodies, or use a workspace.

Start here (complete instructions and research recipes):
https://implausible.enterprises/projects/law-library/for-llms.txt

GET examples:
  /api/caselaw/search?query=qualified%20immunity&mode=hybrid&top_k=5
  /api/caselaw/case?opinion_id=9423233
  /api/caselaw/caselaw/verify?citation=384%20U.S.%20436
  /api/caselaw/statute/search?query=negligence&jurisdiction=state%3ACA&top_k=5
  /api/caselaw/statute/section?citation=42%20U.S.C.%20%C2%A7%201983
  /api/caselaw/term/search?term=fiduciary&include_red_flags=true
  /api/caselaw/court_rule/search?query=initial%20disclosures&rule_set=us-frcp
  /api/caselaw/court_rule/section?rule_set=us-frcp&rule_number=26

Add format=text for indented plain text instead of application/json. GET URLs
can be retained in browser, proxy, and CDN logs; use the POST API for sensitive
queries. Treatment data is an automated research signal, not a good-law verdict.
"""


def _check_rate_limit(ip: str) -> float | None:
    """Returns None if OK, or seconds to wait if rate-limited."""
    now = time.time()
    cutoff = now - RATE_WINDOW
    with _rate_lock:
        timestamps = _rate_tracker.get(ip, [])
        # Prune old entries
        timestamps = [t for t in timestamps if t > cutoff]
        if len(timestamps) >= RATE_LIMIT:
            wait = timestamps[0] - cutoff
            _rate_tracker[ip] = timestamps
            return max(wait, 1.0)
        timestamps.append(now)
        _rate_tracker[ip] = timestamps
    return None


def _normalize_citation(text: str) -> str:
    """Normalize a citation string for cache keying."""
    return " ".join(text.strip().lower().split())


def _verify_cache_key(volume: str, reporter: str, page: str) -> str:
    raw = f"verify|{volume}|{reporter.lower()}|{page}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _parse_citation(text: str) -> list[dict]:
    """Parse citation text with eyecite, return list of parsed components."""
    cites = get_citations(text)
    results = []
    for c in cites:
        if isinstance(c, FullCaseCitation):
            results.append({
                "volume": c.groups.get("volume"),
                "reporter": c.groups.get("reporter"),
                "page": c.groups.get("page"),
                "year": c.metadata.year if c.metadata else None,
                "plaintiff": c.metadata.plaintiff if c.metadata else None,
                "defendant": c.metadata.defendant if c.metadata else None,
                "court": c.metadata.court if c.metadata else None,
                "raw": str(c),
            })
    return results


def _extract_mac_match(mac_result: dict | None) -> dict | None:
    """Extract the first matched result from Mac /lookup_by_citation response.
    Mac returns {"results": [...], "count": N} where each result has "matched": bool.
    Also handles a single result dict (from batch iteration in verify-brief)."""
    if not mac_result or mac_result.get("error"):
        return None
    # If this IS a single result dict (has "matched" key directly), use it
    if "matched" in mac_result:
        return mac_result if mac_result["matched"] else None
    # Otherwise unwrap from results array
    results = mac_result.get("results", [])
    for r in results:
        if r.get("matched"):
            return r
    return None


def _build_verify_result(parsed: dict, mac_result: dict | None) -> dict:
    """Build a verify response from parsed citation + Mac lookup result."""
    mr = _extract_mac_match(mac_result)
    if mr:
        # Assemble canonical citation
        case_name = mr.get("case_name", "")
        year = mr.get("date_filed", "")[:4] if mr.get("date_filed") else (str(parsed["year"]) if parsed["year"] else "")
        vol = parsed["volume"]
        rep = parsed["reporter"]
        pg = parsed["page"]
        canonical = f"{case_name}, {vol} {rep} {pg}"
        if year:
            canonical += f" ({year})"

        # Treatment analysis from Mac's treatments dict
        treatments = mr.get("treatments") or {}
        treatment_detail = mr.get("treatment_detail") or {}
        neg_treatments = treatments.get("negative", 0)
        cautionary = treatments.get("cautionary", 0)
        has_negative = neg_treatments > 0

        # Worst treatment — granular severity hierarchy from design doc
        # overruled > superseded > reversed > vacated > abrogated >
        # questioned > criticized > limited > distinguished > modified
        SEVERITY_ORDER = [
            "overruled", "superseded", "reversed", "vacated", "abrogated",
            "questioned", "criticized", "limited", "distinguished", "modified",
        ]
        worst = None
        for sev in SEVERITY_ORDER:
            if treatment_detail.get(sev, 0) > 0:
                worst = sev
                break
        # If no granular match but bucket counts exist, fall back to bucket
        if worst is None:
            if neg_treatments > 0:
                worst = "negative"
            elif cautionary > 0:
                worst = "cautionary"
            elif treatments.get("positive", 0) > 0:
                worst = "positive"

        return {
            "valid": True,
            "opinion_id": mr.get("opinion_id"),
            "canonical_citation": canonical,
            "has_negative_treatment": has_negative,
            "negative_treatments": neg_treatments,
            "worst_treatment": worst,
            "treatments": treatments,
            "treatment_detail": treatment_detail,
            "confidence": 1.0,
            "closest_match": None,
            "disclaimer": TREATMENT_DISCLAIMER,
        }
    else:
        # Not found or Mac error
        return {
            "valid": False,
            "opinion_id": None,
            "canonical_citation": None,
            "has_negative_treatment": False,
            "negative_treatments": 0,
            "worst_treatment": None,
            "confidence": 0.0,
            "closest_match": None,
            "disclaimer": TREATMENT_DISCLAIMER,
        }


def query_mac(endpoint: str, data: dict = None, timeout: int = 30) -> dict:
    """Query the persistent caselaw server on the Mac via HTTP."""
    import urllib.request
    url = MAC_QUERY_URL + endpoint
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


class CaselawHandler(BaseHTTPRequestHandler):
    _override_body = None
    _response_format = "json"

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        body = self._query_body(parsed.query)
        self._response_format = str(body.pop("format", "json")).lower()
        self._override_body = body
        try:
            if path == "/api/health":
                self._json_response({"status": "ok", "cache_size": len(_cache),
                                     "cache_hits": _cache_hits, "cache_misses": _cache_misses})
            elif path == "/api/stats":
                self._handle_stats()
            elif path in ("/api/help", "/api/for-llms"):
                self._text_response(GET_HELP)
            elif path == "/api/search":
                self._handle_search()
            elif path == "/api/context":
                self._handle_context()
            elif path == "/api/case":
                self._handle_case()
            elif path == "/api/caselaw/verify":
                self._handle_verify()
            elif path == "/api/statute/search":
                self._proxy_mac("/statute_search")
            elif path == "/api/statute/section":
                self._proxy_mac("/statute_section")
            elif path == "/api/term/search":
                self._proxy_mac("/term_search")
            elif path == "/api/term/jurisdiction":
                self._proxy_mac("/jurisdiction_definitions")
            elif path == "/api/court_rule/search":
                self._proxy_mac("/court_rule_search")
            elif path == "/api/court_rule/section":
                self._proxy_mac("/court_rule_section")
            elif path == "/api/court_rule/browse":
                self._proxy_mac("/court_rule_browse")
            else:
                self.send_error(404)
        finally:
            self._override_body = None
            self._response_format = "json"

    def do_POST(self):
        if self.path == "/api/search":
            self._handle_search()
        elif self.path == "/api/context":
            self._handle_context()
        elif self.path == "/api/case":
            self._handle_case()
        elif self.path == "/api/caselaw/verify":
            self._handle_verify()
        elif self.path == "/api/caselaw/verify-brief":
            self._handle_verify_brief()
        elif self.path == "/api/statute/search":
            self._proxy_mac("/statute_search")
        elif self.path == "/api/statute/section":
            self._proxy_mac("/statute_section")
        elif self.path == "/api/term/search":
            self._proxy_mac("/term_search")
        elif self.path == "/api/term/jurisdiction":
            self._proxy_mac("/jurisdiction_definitions")
        elif self.path == "/api/court_rule/search":
            self._proxy_mac("/court_rule_search")
        elif self.path == "/api/court_rule/section":
            self._proxy_mac("/court_rule_section")
        elif self.path == "/api/court_rule/browse":
            self._proxy_mac("/court_rule_browse")
        else:
            self.send_error(404)

    def _handle_search(self):
        body = self._read_body()
        if body is None:
            return

        query = body.get("query", "").strip()
        if not query:
            self._json_response({"error": "query is required"}, 400)
            return

        top_k = min(int(body.get("top_k", 10)), 25)
        source = body.get("source")
        if source and source not in ("opinion", "parenthetical"):
            source = None
        mode = body.get("mode", "hybrid").lower()
        if mode not in ("bm25", "vector", "hybrid"):
            mode = "hybrid"

        # Check cache
        ck = cache_key(query, top_k, source, mode)
        cached = cache_get(ck)
        if cached:
            cached["_cached"] = True
            self._json_response(cached)
            return

        # Query Mac via HTTP
        req_data = {"query": query, "top_k": top_k, "mode": mode}
        if source:
            req_data["source"] = source
        if body.get("court_id"):
            req_data["court_id"] = body["court_id"]

        result = query_mac("/search", req_data)
        if "error" in result:
            self._json_response({"error": result["error"]}, 502)
            return

        results = result.get("results", [])
        for item in results:
            if isinstance(item.get("shepardizer"), dict):
                item["shepardizer"]["warning"] = TREATMENT_DISCLAIMER
        response = {"query": query, "top_k": top_k, "source": source, "mode": mode,
                    "results": results,
                    "count": result.get("count", 0), "_cached": False}
        cache_put(ck, response)
        self._json_response(response)

    def _handle_context(self):
        body = self._read_body()
        if body is None:
            return
        result = query_mac("/context", body, timeout=15)
        if "error" in result and "context" not in result:
            self._json_response(result, 502)
        else:
            self._json_response(result)

    def _handle_case(self):
        body = self._read_body()
        if body is None:
            return
        result = query_mac("/case", body, timeout=15)
        if "error" in result and "full_text" not in result:
            self._json_response(result, 502)
        else:
            if isinstance(result.get("shepardizer"), dict):
                result["shepardizer"]["warning"] = TREATMENT_DISCLAIMER
            self._json_response(result)

    def _handle_verify(self):
        # Rate limit check
        client_ip = self.client_address[0]
        wait = _check_rate_limit(client_ip)
        if wait is not None:
            self.send_response(429)
            self._cors_headers()
            self.send_header("Content-Type", "application/json")
            self.send_header("Retry-After", str(int(wait)))
            body = json.dumps({"error": "Rate limit exceeded", "retry_after": int(wait)}).encode()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        body = self._read_body()
        if body is None:
            return

        citation_text = body.get("citation", "").strip()
        if not citation_text:
            self._json_response({"error": "citation is required"}, 400)
            return

        # Parse with eyecite
        parsed_list = _parse_citation(citation_text)
        if not parsed_list:
            self._json_response({
                "valid": False, "opinion_id": None, "canonical_citation": None,
                "has_negative_treatment": False, "negative_treatments": 0,
                "worst_treatment": None, "confidence": 0.0,
                "closest_match": None,
                "error": "Could not parse citation",
                "disclaimer": TREATMENT_DISCLAIMER,
            })
            return

        parsed = parsed_list[0]

        # Check cache
        ck = _verify_cache_key(parsed["volume"], parsed["reporter"], parsed["page"])
        cached = cache_get(ck)
        if cached:
            cached["_cached"] = True
            self._json_response(cached)
            return

        # Call Mac endpoint
        mac_data = {
            "volume": parsed["volume"],
            "reporter": parsed["reporter"],
            "page": parsed["page"],
        }
        mac_result = query_mac("/lookup_by_citation", mac_data, timeout=15)

        result = _build_verify_result(parsed, mac_result)
        result["_cached"] = False
        cache_put(ck, result)
        self._json_response(result)

    def _handle_verify_brief(self):
        # Rate limit check
        client_ip = self.client_address[0]
        wait = _check_rate_limit(client_ip)
        if wait is not None:
            self.send_response(429)
            self._cors_headers()
            self.send_header("Content-Type", "application/json")
            self.send_header("Retry-After", str(int(wait)))
            body = json.dumps({"error": "Rate limit exceeded", "retry_after": int(wait)}).encode()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        body = self._read_body()
        if body is None:
            return

        text = body.get("text", "").strip()
        if not text:
            self._json_response({"error": "text is required"}, 400)
            return

        # Parse all citations with eyecite
        parsed_list = _parse_citation(text)
        if not parsed_list:
            self._json_response({"citations_found": 0, "results": []})
            return

        # Split into cached vs uncached
        results = []
        uncached = []  # (index, parsed, cache_key)
        for i, parsed in enumerate(parsed_list):
            ck = _verify_cache_key(parsed["volume"], parsed["reporter"], parsed["page"])
            cached = cache_get(ck)
            if cached:
                entry = dict(cached)
                entry["_cached"] = True
                results.append((i, entry))
            else:
                uncached.append((i, parsed, ck))
                results.append((i, None))  # placeholder

        # Batch lookup for uncached citations
        if uncached:
            batch = [
                {"volume": p["volume"], "reporter": p["reporter"], "page": p["page"]}
                for _, p, _ in uncached
            ]
            mac_result = query_mac("/lookup_by_citation", {"citations": batch}, timeout=30)

            # Mac returns {"results": [...]} for batch, or single result
            mac_results_list = mac_result.get("results", [])
            # If Mac returned a single result (non-batch fallback), wrap it
            if not mac_results_list and not mac_result.get("error"):
                mac_results_list = [mac_result]

            for idx, (orig_idx, parsed, ck) in enumerate(uncached):
                mr = mac_results_list[idx] if idx < len(mac_results_list) else None
                entry = _build_verify_result(parsed, mr)
                entry["_cached"] = False
                cache_put(ck, entry)
                # Replace placeholder
                results[orig_idx] = (orig_idx, entry)

        # Assemble final ordered list
        final_results = [entry for _, entry in sorted(results, key=lambda x: x[0])]

        self._json_response({
            "citations_found": len(parsed_list),
            "results": final_results,
        })

    def _proxy_mac(self, endpoint):
        """Generic proxy to Mac server — pass through request body and return response."""
        body = self._read_body()
        if body is None:
            return
        result = query_mac(endpoint, body, timeout=30)
        if "error" in result and len(result) == 1:
            self._json_response(result, 502)
        else:
            self._json_response(result)

    def _handle_stats(self):
        result = query_mac("/stats")
        if "error" in result and len(result) == 1:
            self._json_response({"error": result["error"]}, 502)
            return
        self._json_response(result)

    def _json_response(self, data: dict, code: int = 200):
        pretty = self._response_format in ("text", "plain", "pretty")
        body = json.dumps(data, ensure_ascii=False, indent=2 if pretty else None).encode()
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "text/plain; charset=utf-8" if pretty else "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _text_response(self, text: str, code: int = 200):
        body = text.encode()
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        if self._override_body is not None:
            return dict(self._override_body)
        try:
            length = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(length)) if length else {}
        except (json.JSONDecodeError, ValueError):
            self._json_response({"error": "Invalid JSON"}, 400)
            return None

    @staticmethod
    def _query_body(query: str) -> dict:
        raw = {key: values[-1] for key, values in parse_qs(query, keep_blank_values=True).items()}
        if "q" in raw and "query" not in raw:
            raw["query"] = raw.pop("q")
        for key in ("top_k", "opinion_id", "source_id", "context_chars",
                    "statute_version_id", "court_rule_version_id"):
            if key in raw:
                try:
                    raw[key] = int(raw[key])
                except ValueError:
                    pass
        for key in ("include_red_flags",):
            if key in raw:
                raw[key] = str(raw[key]).lower() in ("1", "true", "yes", "on")
        return raw

    def _cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, format, *args):
        # Quieter logging
        pass


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


def main():
    server = ThreadedHTTPServer(("0.0.0.0", PORT), CaselawHandler)
    print(f"Caselaw RAG API listening on port {PORT}")
    print(f"Cache: max {CACHE_MAX} entries")
    server.serve_forever()


if __name__ == "__main__":
    main()
