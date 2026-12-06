# CloudPulse Support Triage

CloudPulse Support Triage helps a B2B cloud monitoring support team classify incoming customer requests, prepare FAQ-grounded replies, flag tickets requiring a person, and manage an operations queue.

## Architecture

```text
┌──────────────────────┐      HTTP/JSON      ┌────────────────────────┐
│ Streamlit web client │ ──────────────────▶ │ FastAPI triage service │
│ Customer + operations│                     │ Gemini + FAQ grounding │
└──────────────────────┘                     └────────────┬───────────┘
                                                         │
                                                         ▼
                                              ┌───────────────────────┐
                                              │ SQLite ticket store  │
                                              └───────────────────────┘
```

The backend validates tickets, requests structured triage from Gemini 2.5 Flash, and stores each result in SQLite. When the Gemini key is unavailable or the service is rate-limited/network-unavailable, it creates a high-urgency ticket requiring human review. The model's suggested reply is grounded in `company_faq.md`.

The operations API uses a bearer token shared only between the Streamlit server and FastAPI. The health endpoint remains public. CORS is restricted to the local Streamlit origins by default; set `CORS_ORIGINS` to the exact frontend origins when deploying.

## API

Run the API at `http://localhost:8000` by default.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Check API availability |
| `POST` | `/triage` | Triage and save a ticket; returns `201 Created` |
| `GET` | `/tickets` | List tickets; optionally filter with `?status=Open` and/or `?urgency=High` |
| `PATCH` | `/tickets/{ticket_id}/resolve` | Mark a ticket resolved (`404` when it does not exist) |

The three ticket endpoints require `Authorization: Bearer <CLOUDPULSE_API_TOKEN>`. The Streamlit server adds this header automatically.

Example request (include the bearer token header):

```json
{
  "customer_name": "Jordan Lee",
  "customer_email": "jordan@example.com",
  "message": "I have a question about my CloudPulse subscription."
}
```

## Local setup

Use Python 3.10 or newer. From the project root, create a virtual environment and install dependencies:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to `.env`. Add your Gemini key and replace the API-token placeholder with a long random value:

```text
GEMINI_API_KEY=your_actual_gemini_api_key
CLOUDPULSE_API_TOKEN=your_long_random_token
CORS_ORIGINS=http://localhost:8501,http://127.0.0.1:8501
```

Keep `.env` local; it is ignored by Git. Do not paste credentials into chat or commit them.

Start the backend in one terminal:

```powershell
uvicorn backend.main:app --reload
```

Start the Streamlit frontend in a second terminal:

```powershell
streamlit run frontend/app.py
```

The web UI is available at `http://localhost:8501`. The SQLite database (`cloudpulse.db`) is created in the project root, and eight sample tickets are inserted the first time the service starts with an empty database.

## Tests and CI

Run the automated suite from the project root:

```powershell
python -m unittest discover -v
```

GitHub Actions runs the same suite on pushes and pull requests.
