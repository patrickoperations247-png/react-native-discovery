# Docs Assistant (`docsbot`)

A private assistant that answers staff questions from your company's documents and
cites which document each answer came from. It runs entirely on your own server:
documents, questions, the AI model and the database never leave your network.

## Privacy by design

- **Offline model.** Answers come from a local model (llama.cpp or Ollama). The app
  refuses to connect to a model server with a public address, and never sends model
  traffic through a proxy.
- **Per-group access.** Every document is tagged with the groups allowed to see it.
  Search filters by the asking user's groups *before* anything reaches the model, so
  restricted text can't leak into an answer.
- **API keys, stored hashed.** Each user gets their own key, shown once. Removing a
  user revokes it immediately.
- **Audit log.** Who asked what, and which documents were used, is kept in the
  database on your server.
- **No external assets.** The chat page loads nothing from the internet.

## What you need

| | Minimum | Comfortable |
|---|---|---|
| Server | 16 GB RAM, 4+ CPU cores | 32–64 GB RAM |
| GPU (for fast answers) | 8 GB VRAM (8B model) | 16–24 GB VRAM (14B–32B model) |
| Software | Python 3.13 or 3.14, PostgreSQL 18 + pgvector 0.8 | |

Without a GPU it works on CPU, but expect answers to take tens of seconds.

## Windows server setup (PowerShell)

Run these in PowerShell from the `docs-bot` folder. The scripts are written for both
Windows PowerShell 5.1 and PowerShell 7 (tested on 7.4). If scripts are blocked, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

1. **Install the prerequisites** (needs internet once; afterwards everything runs offline):
   - Python 3.13 or 3.14 from python.org (tick "Add to PATH").
   - PostgreSQL 18 with **pgvector**. On Windows, pgvector is easiest via Docker Desktop
     (`docker run -d --name docsbot-db -e POSTGRES_USER=docsbot -e POSTGRES_PASSWORD=<pick one> -e POSTGRES_DB=docsbot -p 127.0.0.1:5432:5432 -v docsbot-pg:/var/lib/postgresql pgvector/pgvector:0.8.7-pg18`)
     or WSL. Building it natively is described in the pgvector README.
   - A model runner: **llama.cpp** (download the release zip for your GPU and unzip it,
     e.g. to `C:\llama.cpp`), or **Ollama**.
   - The model files (see [Choosing a model](#choosing-a-model)).

2. **Install docsbot:**
   ```powershell
   .\scripts\setup.ps1
   notepad docsbot.env   # set the database password in DOCSBOT_DATABASE_URL
   ```
   **No internet on the server?** On any connected PC run
   `.\scripts\build-wheelhouse.ps1` (add `-PythonVersion 3.14` if the server uses 3.14),
   copy the `wheels` folder over, then run `.\scripts\setup.ps1 -Wheelhouse D:\wheels`.
   Exact versions come from `constraints.txt`, so every install is identical.

3. **Start the models** (llama.cpp). This writes the right settings into `docsbot.env`:
   ```powershell
   .\scripts\start-llm.ps1 -LlamaServer C:\llama.cpp\llama-server.exe `
       -ChatModel D:\models\<your-model>-Q6_K_L.gguf `
       -EmbedModel D:\models\nomic-embed-text-v1.5.Q8_0.gguf -UpdateEnvFile
   ```
   With Ollama instead, run `ollama pull llama3.1:8b` and `ollama pull nomic-embed-text`.
   The defaults in `docsbot.env` already point at Ollama.

4. **Create the tables, users and index:**
   ```powershell
   .\scripts\docsbot.ps1 init-db
   .\scripts\docsbot.ps1 add-user maria --groups hr,everyone     # prints Maria's API key
   .\scripts\docsbot.ps1 ingest '\\fileserver\Policies' --groups everyone
   .\scripts\docsbot.ps1 ingest '\\fileserver\HR' --groups hr
   .\scripts\docsbot.ps1 ask --as maria 'How many holiday days do I get?'
   ```

5. **Serve it to the office:**
   ```powershell
   .\scripts\docsbot.ps1 serve --host 0.0.0.0 --port 8000
   ```
   Staff open `http://<server-name>:8000`, paste their API key and ask away.
   To start everything at boot and open the port to your local subnet only (run as
   Administrator):
   ```powershell
   .\scripts\register-startup.ps1 -OpenFirewall -LlamaServer C:\llama.cpp\llama-server.exe `
       -ChatModel D:\models\<your-model>-Q6_K_L.gguf -EmbedModel D:\models\nomic-embed-text-v1.5.Q8_0.gguf
   ```

Stop the model servers with `.\scripts\stop-llm.ps1`.

## Choosing a model

Any GGUF chat model works with llama.cpp. **Q6_K_L** files (Q6_K weights with 8-bit
embedding/output layers) are close to full quality at about 0.85 bytes per parameter.
Approximate memory for the model alone, plus 1–3 GB for context:

| Model size | Q6_K_L file | Fits on |
|---|---|---|
| 8B | ~7 GB | 8–12 GB GPU |
| 14B | ~12.5 GB | 16 GB GPU |
| 32B | ~27 GB | 24 GB GPU with partial offload (`-GpuLayers 50`), or 32 GB+ |

**huihui-ai builds** are "abliterated" versions of open models with the built-in
refusals removed. Answers here are tied to your documents, so this rarely matters, but
they'll follow odd requests a standard model would decline. Pick the standard model if
your policies prefer that. Reasoning models (Qwen3, DeepSeek-R1) work too: their
`<think>` sections are stripped from answers automatically.

For embeddings, `nomic-embed-text-v1.5` (768 dimensions) is a good default. Changing the
embedding model later means re-indexing (`init-db` will tell you).

## Linux server (Docker)

```bash
cp docsbot.env.example docsbot.env
echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
# one time, while the server still has internet: fetch the models into the volume
docker run --rm -d --name ollama-setup -v docsbot-ollama:/root/.ollama ollama/ollama:0.40.16
docker exec ollama-setup ollama pull llama3.1:8b
docker exec ollama-setup ollama pull nomic-embed-text
docker rm -f ollama-setup
docker compose exec app docsbot init-db
docker compose exec app docsbot add-user maria --groups hr,everyone
docker compose exec app docsbot ingest /documents --groups everyone
```
Put documents in `./documents` (or set `DOCUMENTS_DIR`). The database and Ollama sit on
an internal Docker network with no internet access.

## Everyday commands

| Task | Command |
|---|---|
| Add a user | `docsbot add-user NAME --groups hr,everyone` |
| Remove a user (revokes key) | `docsbot remove-user NAME` |
| List users and groups | `docsbot list-users` |
| Index or refresh a folder | `docsbot ingest PATH --groups GROUPS` (unchanged files are skipped) |
| Also forget deleted files | add `--prune` |
| Change who can see a folder | re-run `ingest` with the new `--groups` |
| Ask from the command line | `docsbot ask --as NAME "question"` |
| Delete old audit entries | `docsbot purge-audit --older-than-days 730` |

On Windows, prefix each with `.\scripts\docsbot.ps1` instead of `docsbot`. Supported
files are `.pdf`, `.docx`, `.md` and `.txt`. Scanned PDFs without a text layer are
reported as skipped (OCR them first).

## Settings (`docsbot.env`)

| Variable | Default | Meaning |
|---|---|---|
| `DOCSBOT_DATABASE_URL` | (required) | PostgreSQL connection string |
| `DOCSBOT_LLM_BASE_URL` | `http://localhost:11434/v1` | Chat model server (OpenAI-compatible) |
| `DOCSBOT_EMBED_BASE_URL` | same as above | Embedding server, if separate (llama.cpp) |
| `DOCSBOT_CHAT_MODEL` / `DOCSBOT_EMBED_MODEL` | `llama3.1:8b` / `nomic-embed-text` | Model names |
| `DOCSBOT_EMBED_DIM` | `768` | Must match the embedding model |
| `DOCSBOT_LLM_API_KEY` | none | If the model server was started with an API key |
| `DOCSBOT_TOP_K` | `5` | Text chunks given to the model per question |
| `DOCSBOT_LLM_TIMEOUT` | `300` | Seconds to wait for an answer |
| `DOCSBOT_ALLOW_REMOTE_LLM` | `false` | Leave false: keeps the model on your network |

## Security notes

- The web app speaks plain HTTP. On a shared network, put it behind HTTPS (IIS, Caddy
  or nginx as a reverse proxy) so API keys aren't sent in the clear.
- `start-llm.ps1` binds the model servers to `127.0.0.1`, so only this server can use them.
- Documents are trusted input: text inside a document can steer the model's wording,
  but it can never widen which documents a user can see.

## Keeping it healthy for years

| Component | Pinned to | Supported until |
|---|---|---|
| Python | 3.14 (Docker), 3.13 or 3.14 (Windows) | Oct 2030 (3.14), Oct 2029 (3.13) |
| PostgreSQL + pgvector | 18 + 0.8.7 | Nov 2030 |
| Python packages | exact versions in `constraints.txt` | regenerate yearly, then run the checks |

Once a year: regenerate `constraints.txt` (command at its top), bump the image tags in
`docker-compose.yml`, run the checks below, and set a retention policy with
`purge-audit` (e.g. a monthly scheduled task). Moving to a new PostgreSQL major version
needs `pg_upgrade` or a dump and restore.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -c constraints.txt -e '.[dev]'
.venv/bin/ruff check docsbot tests && .venv/bin/mypy docsbot
DOCSBOT_TEST_REQUIRE_DB=1 .venv/bin/pytest
```
Database tests use `DOCSBOT_TEST_DATABASE_URL`
(default `postgresql://docsbot:docsbot@localhost/docsbot_test`). They skip if it's
unreachable unless `DOCSBOT_TEST_REQUIRE_DB=1` is set, which turns a skip into a failure.
Any warning fails the suite, so library deprecations show up years before they break. The PowerShell end-to-end test runs when `pwsh` is installed and uses a
stand-in for llama.cpp, so no model download is needed.
