import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from .schemas import Ticket, TicketTriage, ReviewDecision
from .service import triage_ticket

app = FastAPI(title="Support Inbox Assistant", version="1.0.0")
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
_reviews: dict[str, dict] = {}

def load_tickets():
    path = DATA_DIR / "tickets.json"
    return [Ticket.model_validate(x) for x in json.loads(path.read_text(encoding="utf-8"))]

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/tickets")
def get_tickets():
    return [t.model_dump(by_alias=True) for t in load_tickets()]

@app.post("/triage/{ticket_id}", response_model=TicketTriage)
def triage_one(ticket_id: str):
    ticket = next((t for t in load_tickets() if t.id == ticket_id), None)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return triage_ticket(ticket)

@app.post("/review/{ticket_id}")
def review(ticket_id: str, decision: ReviewDecision):
    known_ids = {t.id for t in load_tickets()}
    if ticket_id not in known_ids:
        raise HTTPException(status_code=404, detail="Ticket not found")
    _reviews[ticket_id] = decision.model_dump()
    return {"ticket_id": ticket_id, **_reviews[ticket_id]}
