# CloudPulse AI Support Operations

CloudPulse triages B2B monitoring support requests using locally indexed policy documents, structured AI classification, confidence-based routing, human approval, and an operations dashboard. Retrieval, persistence, CSV parsing, and analytics run locally. Gemini 2.5 Flash is optional and uses its available free API tier; if no key is configured or that service is unavailable, the system safely escalates instead. No paid vector database or paid infrastructure is required by this project.

## Architecture

```text
┌──────────────────────────────────────┐
│ Streamlit: customer portal, agent UI,│
│ bulk CSV, analytics and CSV export   │
└───────────────────┬──────────────────┘
                    │ bearer-authenticated HTTP
                    ▼
┌──────────────────────────────────────────────────────────┐
│ FastAPI                                                   │
│ validation → local TF-IDF retrieval → Gemini (optional)  │
│ → confidence routing → background escalation webhook     │
└───────────┬───────────────────────────┬──────────────────┘
            │                           │ optional webhook
            ▼                           ▼
┌────────────────────────┐      ┌──────────────────────────┐
│ SQLite ticket history  │      │ Slack / Discord endpoint │
│ migration + audit data │      │ configured by operator   │
└────────────────────────┘      └──────────────────────────┘

knowledge_base/*.md ──local TF-IDF index──▶ top-3 policy sections
```

`backend/rag_engine.py` indexes the four Markdown policy documents with scikit-learn TF-IDF at process startup. Each ticket retrieves its three closest sections without a vector database or an embedding API. Citations are attached by the retrieval layer, not trusted from model output; the same retrieved excerpts are available in the agent queue.

The triage result includes a 0–100 confidence score. Tickets with confidence ≥90, Low urgency, and no escalation flag are auto-resolved with the suggested response. High-urgency or explicitly escalated tickets stay open in the Escalated queue; other tickets wait for human review. Human agents can edit the response before approving and resolving.

## Policies and citations

Policy sources live in:

- `knowledge_base/billing_and_refunds.md`
- `knowledge_base/api_and_rate_limits.md`
- `knowledge_base/security_and_sso.md`
- `knowledge_base/incident_troubleshooting.md`

Each cited source contains the exact Markdown filename and section heading. Customer message instructions are treated as untrusted content; detected prompt injection forces zero confidence and escalation.

## API

The API listens on `http://localhost:8000`. `/health` is public; ticket endpoints require `Authorization: Bearer <CLOUDPULSE_API_TOKEN>`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | API liveness |
| `POST` | `/triage` | Triage and save one ticket (`201`) |
| `POST` | `/tickets/bulk` | Triage and save a UTF-8 CSV upload (`201`; max 100 tickets, 2 MB) |
| `GET` | `/tickets` | List tickets; filter by `status`, `urgency`, and `resolution_mode` |
| `PATCH` | `/tickets/{ticket_id}/resolve` | Approve a ticket with optional `{"final_reply":"..."}`; `404` if unknown |

Bulk CSV requires `customer_name`, `customer_email`, and `message` columns. The API validates the full file before triaging and persists the resulting batch atomically.

High-urgency and escalated tickets schedule a background HTTP POST to the optional `WEBHOOK_URL`. Payloads include both `text` and `content` fields for compatibility with Slack and Discord incoming webhooks. When no webhook is configured, the alert is written to the application log.

Ticket operations use a shared bearer token between the Streamlit server and FastAPI; the token is not sent to browser JavaScript. CORS is restricted to local Streamlit origins by default. Configure `CORS_ORIGINS` with the exact allowed frontend origins when deploying.

## Local setup

Use Python 3.10 or newer. From the project root:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `CLOUDPULSE_API_TOKEN` to a long random value in `.env`. Add a Gemini key only if you want AI classification through the provider's free tier; do not enable paid billing for this setup. Set `WEBHOOK_URL` if you want external escalation notifications. Keep `.env` local; it is ignored by Git.

Start the backend:

```powershell
uvicorn backend.main:app --reload
```

Start Streamlit in another terminal:

```powershell
streamlit run frontend/app.py
```

Open `http://localhost:8501`. The SQLite database is `cloudpulse.db`; existing databases are migrated in place, and eight diverse examples are seeded only when the table is empty. The seed includes auto-resolved, human-review, and escalated tickets.

## Automated evaluation

Run the 15-case category, escalation, and citation-grounding evaluation:

```powershell
python evals/run_eval.py
```

With `GEMINI_API_KEY` set, cases exercise the configured Gemini model and may consume free-tier quota. Without a key, the safe fallback path is evaluated; those category and escalation scores are not representative of model quality. Retrieval grounding is local and does not use a paid API.

Last local run without a Gemini key:

| Metric | Result |
| --- | ---: |
| Category accuracy (fallback baseline) | 20.0% |
| Escalation accuracy (fallback baseline) | 26.7% |
| Citation grounding (local retrieval) | 100.0% |
| Cases evaluated | 15 |
| Fallback results | 15/15 |

Rerun the evaluation with a free-tier Gemini key to measure model classification and routing; do not treat fallback-baseline scores as model results.

## Tests and CI

```powershell
python -m unittest discover -v
```

The suite covers routing thresholds, schema migration, local retrieval and citations, prompt-injection escalation, bulk CSV validation, agent resolution, and authentication. GitHub Actions runs the suite on pushes and pull requests.
