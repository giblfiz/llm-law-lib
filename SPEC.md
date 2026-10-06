# LLM Law Library public access contract

The public repository documents three adapters over one legal-research corpus: MCP tools, JSON POST endpoints, and URL-only GET endpoints. The GET surface exists for capable models confined to a chat window that can open links but cannot install tools, send request bodies, or maintain a workspace.

`for-llms.txt` is the canonical no-installation entry point. It must contain enough endpoint syntax, research discipline, workflow recipes, and limitations to be useful without formally loading a skill. Files under `skills/` are optional deeper plans that remain readable as ordinary documents.

The project claims retrieval of real corpus records, not guaranteed relevance, accurate characterization, currentness, or good-law status. Automated treatment data is a research signal. GET query strings are non-confidential because infrastructure may log them; long or sensitive brief verification remains POST-only.
