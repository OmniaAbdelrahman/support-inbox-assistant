import json
from pathlib import Path

from app.schemas import Ticket
from app.service import triage_ticket

ROOT = Path(__file__).resolve().parents[1]
tickets = json.loads((ROOT / "data" / "tickets.json").read_text(encoding="utf-8"))
labels_obj = json.loads((ROOT / "data" / "labels.json").read_text(encoding="utf-8"))
labels = {x["id"]: x for x in labels_obj["labels"]}

predictions = []
for raw_ticket in tickets:
    ticket = Ticket.model_validate(raw_ticket)
    prediction = triage_ticket(ticket)
    predictions.append(prediction.model_dump(mode="json"))

category_matches, priority_matches, total = 0, 0, 0
category_errors, priority_errors = [], []
for pred in predictions:
    truth = labels.get(pred["id"])
    if truth is None:
        continue
    total += 1
    if pred["category"] == truth["category"]:
        category_matches += 1
    else:
        category_errors.append({
            "id": pred["id"], "expected": truth["category"], "predicted": pred["category"]
        })
    if pred["priority"] == truth["priority"]:
        priority_matches += 1
    else:
        priority_errors.append({
            "id": pred["id"], "expected": truth["priority"], "predicted": pred["priority"]
        })

results = {
    "metrics": {
        "category_accuracy": round(category_matches / total, 4) if total else 0.0,
        "priority_agreement": round(priority_matches / total, 4) if total else 0.0,
    },
    "evaluation_details": {
        "labeled_ticket_count": total,
        "total_ticket_count": len(tickets),
        "category_errors": category_errors,
        "priority_errors": priority_errors,
        "note": "Metrics are calculated only on the labeled subset; predictions are generated for all tickets."
    },


    "error_analysis": {
    "where_it_fails": (
        "Review category_errors and priority_errors "
        "to identify incorrect predictions."
    ),
    "why": (
        "Potential causes include ambiguous ticket wording, "
        "overlapping categories, and subjective priority judgments."
    ),
    "next_steps": (
        "Review misclassified tickets, refine general business "
        "rules where necessary, and evaluate on an independent "
        "labeled dataset."
    )
},
    "predictions": predictions,
}
out = ROOT / "eval" / "results.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"Generated {len(predictions)} predictions.")
print(f"Scored {total} labeled tickets.")
print(json.dumps(results["metrics"], indent=2))
print(f"Results written to {out}")
