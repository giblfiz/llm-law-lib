# Public access change ledger

## LL-PUB-001 — URL-only access and readable research skills

- Date/request: 2026-10-06, Harry in interactive session.
- Wanted outcome: a capable model with only a chat window and ordinary web access can use the Law Library and inherit Law Tools' research methods without MCP, POST tooling, a filesystem, or a skill loader.
- Scope correction: this is not an accommodation for weak or 16K-context models; it is an access/harness problem.
- Accepted contract: GET aliases share the existing API handlers; `for-llms.txt` is self-contained; formal skills are also ordinary readable plans; claims distinguish real-record retrieval from legal verification.
- Status: verified working and published in implementation commit `b84dda7`.
- Evidence: public GET searches passed for caselaw, statutes, definition pointers, court rules, full citation resolution, health, help, and `format=text`; existing POST search passed after the change.
- Discovery: `/llms.txt`, `for-llms.txt`, the skills index, and individual `SKILL.md` files return HTTP 200 with useful MIME types.
- Rendered path: Playwright found the chat-window doorway and both guide links visible on the live landing page, with no browser console errors. Screenshot: `/tmp/law-library-live.png` on the deployment host.
- Skills: all five skill directories passed `quick_validate.py`.
