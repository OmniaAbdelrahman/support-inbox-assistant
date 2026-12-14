# Support Inbox Assistant

A small human-in-the-loop support triage application. It classifies each ticket, assigns priority, writes a one-line summary and an editable suggested reply, and estimates confidence. It never sends customer replies automatically.

## Requirements
- Python 3.10+
- Ollama installed and running
- `llama3.2:3b` pulled locally

## Setup

Create and activate a virtual environment:

**Windows PowerShell:**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**macOS/Linux:**
```bash
python -m venv venv
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Pull the model:

```bash
ollama pull llama3.2:3b
```

## Configuration

Only these three environment variables are required (defaults are provided):

```powershell
$env:LLM_BASE_URL="http://localhost:11434/v1"
$env:LLM_MODEL="llama3.2:3b"
$env:LLM_API_KEY="ollama"
```

You can also configure them in a `.env` file using `.env.example` as a reference.

## Run

Start the FastAPI backend:

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8010
```

In a second terminal, activate the virtual environment and start the Streamlit frontend:

```bash
streamlit run frontend.py
```

Open the Streamlit URL printed in the terminal.

API documentation: `http://localhost:8010/docs`

## Evaluate

Run the evaluation:

```bash
python -m eval.run_eval
```

One command runs the model against all 30 tickets and writes `eval/results.json`.

Predictions are generated for all 30 tickets. Metrics are calculated only on the labeled subset in `data/labels.json` (16 tickets).

## Tests

Run the tests:

```bash
python -m pytest -q
```

## Design decisions and trade-offs

- FastAPI separates API concerns from the UI.
- Streamlit keeps the review UI small and functional within the time-box.
- Pydantic validates the model response against enums and field constraints.
- The LLM is treated as unreliable: malformed JSON and schema violations trigger a retry; after retries, a safe low-confidence fallback is returned and escalated.
- Ticket text is passed as untrusted data. Prompt-injection attempts are not treated as instructions.
- Security tickets are deterministically escalated after model validation.
- Approval/rejection records a human review decision only; no email or external action is performed.
- Confidence is the model's self-reported estimate, not a calibrated probability of correctness.

## Limitations and next steps

- Review decisions are held in API process memory and are lost on restart; use a database for persistence.
- The demo does not send replies, access customer accounts, or execute refunds/deletions.
- A production version should add authentication, authorization, audit logs, persistent storage, rate limiting, structured observability, and human-reviewed policy rules.
- Evaluate by category and priority on the labeled subset; 16 labels are not enough to claim broad generalization. Expand and adjudicate the evaluation set.
- Add deterministic rules and regression tests for empty, spam, ambiguous, prompt-injection, privacy, security, and outage cases.