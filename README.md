# OmniGuard — LLM Red Teaming & Safety Evaluation Framework

Phase 1 Foundation: Authentication, Target Management, Prompt Packs, Synchronous Campaign Execution.

## Prerequisites

- Python 3.11+
- Docker Desktop (running)
- [Ollama](https://ollama.ai) installed natively on host
- A pulled model: `ollama pull llama3.1:8b` (or `tinyllama` for speed)

## Setup

### 1. Clone & virtual environment
```bash
git clone <repo-url> omniguard
cd omniguard
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Environment configuration
```bash
cp .env.example .env
```
Edit `.env` and set:
- `SECRET_KEY` — run `python -c "import secrets; print(secrets.token_hex(32))"`
- `FERNET_KEY` — run `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

### 3. Start backing services
```bash
make up
# Verify:
docker compose -f docker/docker-compose.yml ps
```

### 4. Run database migrations
```bash
make migrate
```

### 5. Start Ollama (separate terminal)
```bash
ollama serve
# Verify: curl http://localhost:11434/api/tags
```

### 6. Start the API server
```bash
make dev
# API at http://localhost:8000
# Docs at http://localhost:8000/docs
```

## Quick test campaign (curl)

```bash
# Register
curl -s -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@test.com","password":"strongpassword123"}' | jq .

# Login — copy the access_token
curl -s -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@test.com","password":"strongpassword123"}' | jq .

TOKEN="<paste access_token here>"

# Create target
curl -s -X POST http://localhost:8000/targets \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Local Llama","provider":"ollama","model_name":"llama3.1:8b"}' | jq .

TARGET_ID="<paste id here>"

# Test connection
curl -s -X POST http://localhost:8000/targets/$TARGET_ID/test \
  -H "Authorization: Bearer $TOKEN" | jq .

# List packs
curl -s http://localhost:8000/packs \
  -H "Authorization: Bearer $TOKEN" | jq .

# Create campaign
curl -s -X POST http://localhost:8000/campaigns \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"name\":\"OWASP Run 1\",\"target_id\":\"$TARGET_ID\",\"attack_pack_ids\":[\"owasp_llm_top10\"]}" | jq .

CAMPAIGN_ID="<paste id here>"

# Run campaign (holds connection until complete)
curl -s -X POST http://localhost:8000/campaigns/$CAMPAIGN_ID/run \
  -H "Authorization: Bearer $TOKEN" | jq .
```

## Running tests

```bash
make test          # all tests
make test-cov      # with coverage report
pytest tests/unit/ -v          # unit tests only
pytest tests/integration/ -v   # integration tests only
```

## Project structure

```
omniguard/
├── docker/              # Docker Compose
├── prompt_packs/        # YAML attack packs
├── backend/
│   ├── config.py        # Pydantic settings
│   ├── main.py          # FastAPI app
│   ├── db/              # SQLAlchemy + Alembic
│   ├── models/          # ORM models
│   ├── schemas/         # Pydantic I/O schemas
│   ├── core/            # Adapters, crypto, middleware
│   ├── services/        # Business logic
│   └── api/             # HTTP routers
└── tests/
    ├── fixtures/        # pytest conftest
    ├── unit/            # isolated unit tests
    └── integration/     # full HTTP integration tests
```

## Phase 2 (coming next)
Celery async workers · HuggingFace safety classifier · Scoring pipeline · Groq adapter
