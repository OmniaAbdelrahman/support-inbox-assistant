from .llm import LLMService
from .schemas import Ticket, TicketTriage

_llm = LLMService()

def triage_ticket(ticket: Ticket) -> TicketTriage:
    result, used_fallback = _llm.triage(ticket)
    return TicketTriage(
        id=ticket.id,
        category=result.category,
        priority=result.priority,
        summary=result.summary,
        suggested_reply=result.suggested_reply,
        confidence=result.confidence,
        escalate=bool(result.escalate or used_fallback),
    )
