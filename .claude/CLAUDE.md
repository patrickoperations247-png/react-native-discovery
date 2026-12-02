# react-native-discovery
What type of app are you building: Bot agent
Language and tech stack: Python
Who are the target users: Business users
Data storage: PostgreSQL (pgvector for agent memory/embeddings)
Any constraints: Must run offline; privacy-sensitive
Implication: no cloud APIs or telemetry at runtime; LLM and Postgres run locally/on-prem; data never leaves the host.
Deployment: shared on-prem company server, multi-user (self-hosted PostgreSQL + pgvector).
App: docs-bot/ (package docsbot) = RAG Q&A over company docs; FastAPI + psycopg3 + httpx to a local OpenAI-compatible server (llama.cpp or Ollama). Docs tagged with access groups; search filters by user groups before the LLM.
Ops: Windows via docs-bot/scripts/*.ps1 (setup, start-llm for GGUF e.g. huihui Q6_K_L, docsbot wrapper, register-startup); Linux via docker-compose. Config in docsbot.env.
Tests: cd docs-bot && .venv/bin/pytest (needs local Postgres+pgvector at docsbot:docsbot@localhost/docsbot_test; pwsh for script e2e).

# AI strategy
Use Haiku for simple tasks; Sonnet for main dev; Opus for complex arch or if Sonnet fails 2x.
Keep context low: Grep before Read, targeted reads only.

# Rules
Concise responses. No overengineering. No unrequested extras.