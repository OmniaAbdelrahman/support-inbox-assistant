import pytest
from pydantic import ValidationError
from app.schemas import TriageResult

def test_valid_triage_result():
    result = TriageResult(
        category="billing", priority="high", summary="Duplicate charge.",
        suggested_reply="We will investigate.", confidence=0.9, escalate=False
    )
    assert result.category == "billing"

def test_invalid_category_is_rejected():
    with pytest.raises(ValidationError):
        TriageResult(
            category="payment", priority="high", summary="x",
            suggested_reply="y", confidence=0.9, escalate=False
        )

def test_confidence_out_of_range_is_rejected():
    with pytest.raises(ValidationError):
        TriageResult(
            category="billing", priority="high", summary="x",
            suggested_reply="y", confidence=1.5, escalate=False
        )
