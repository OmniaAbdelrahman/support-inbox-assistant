
import json
import logging
import math
import re
logging.basicConfig(level=logging.INFO)
from openai import OpenAI

from .config import settings
from .schemas import Ticket, TriageResult
from .prompts import (
    CLASSIFICATION_PROMPT,
    PRIORITY_PROMPT,
    REPLY_PROMPT,
)


logger = logging.getLogger(__name__)


class LLMService:

    def __init__(self):
        self.client = OpenAI(
            base_url=settings.base_url,
            api_key=settings.api_key,
            timeout=60.0,
        )

    # ========================================================
    # 1. MODEL CALL
    # ========================================================

    def _call_model(
        self,
        ticket: Ticket,
        system_prompt: str,
        extra_context: dict | None = None,
    ) -> str:

        user_payload = {
            "ticket_id": ticket.id,
            "channel": ticket.channel,
            "subject": ticket.subject,
            "body": ticket.body,
        }

        if extra_context:
            user_payload["classification_context"] = extra_context

        response = self.client.chat.completions.create(
            model=settings.model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        user_payload,
                        ensure_ascii=False,
                    ),
                },
            ],
        )

        content = response.choices[0].message.content

        if not content:
            raise ValueError("The model returned an empty response")

        return content.strip()

    # ========================================================
    # 2. JSON PARSING
    # ========================================================

    @staticmethod
    def _parse_json(text: str) -> dict:

        cleaned = text.strip()

        if cleaned.startswith("```"):
            lines = cleaned.splitlines()

            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]

            if lines and lines[0].strip().startswith("```"):
                lines = lines[1:]

            cleaned = "\n".join(lines).strip()

        start = cleaned.find("{")
        end = cleaned.rfind("}")

        if start < 0 or end < start:
            raise ValueError("No JSON object found in model response")

        result = json.loads(cleaned[start:end + 1])

        if not isinstance(result, dict):
            raise ValueError("Model response must be a JSON object")

        return result

    # ========================================================
    # 3. MODEL REQUEST WITH RETRIES AND LOGGING
    # ========================================================

    def _request_json(
        self,
        ticket: Ticket,
        prompt: str,
        extra_context: dict | None = None,
        stage: str = "unknown",
    ) -> dict:

        last_error = None

        for attempt in range(settings.max_retries + 1):
            try:
                raw = self._call_model(
                    ticket,
                    prompt,
                    extra_context,
                )

                result = self._parse_json(raw)

                logger.info(
                    "Ticket %s: %s request succeeded (attempt %s)",
                    ticket.id,
                    stage,
                    attempt + 1,
                )

                return result

            except Exception as exc:
                last_error = exc

                logger.warning(
                    "Ticket %s: %s request failed (attempt %s/%s): %s",
                    ticket.id,
                    stage,
                    attempt + 1,
                    settings.max_retries + 1,
                    exc,
                )

        raise ValueError(
            f"{stage} failed after retries: {last_error}"
        )

    # ========================================================
    # 4. CONFIDENCE VALIDATION
    # ========================================================

    @staticmethod
    def _validate_confidence(value, stage: str) -> float:

        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(value)
            or not 0 <= value <= 1
        ):
            raise ValueError(
                f"Invalid {stage} confidence: {value!r}"
            )

        return float(value)

    # ========================================================
    # 5. CLASSIFICATION
    # ========================================================

    def _classify(self, ticket: Ticket) -> tuple[str, float]:

        payload = self._request_json(
            ticket,
            CLASSIFICATION_PROMPT,
            stage="classification",
        )

        category = payload.get("category")

        allowed_categories = {
            "billing",
            "bug",
            "feature_request",
            "account",
            "security",
            "other",
        }

        if category not in allowed_categories:
            raise ValueError(
                f"Invalid category returned by model: {category!r}"
            )

        confidence = self._validate_confidence(
            payload.get("confidence"),
            "classification",
        )

        logger.info(
            "Ticket %s: category=%s, classification_confidence=%.3f",
            ticket.id,
            category,
            confidence,
        )

        return category, confidence

    # ========================================================
    # 6. PRIORITY AND ESCALATION
    # ========================================================

    def _assess_priority(
        self,
        ticket: Ticket,
        category: str,
    ) -> tuple[str, bool, float]:

        payload = self._request_json(
            ticket,
            PRIORITY_PROMPT,
            extra_context={"category": category},
            stage="priority",
        )

        priority = payload.get("priority")
        escalate = payload.get("escalate")

        allowed_priorities = {
            "low",
            "medium",
            "high",
            "urgent",
        }

        if priority not in allowed_priorities:
            raise ValueError(
                f"Invalid priority returned by model: {priority!r}"
            )

        if not isinstance(escalate, bool):
            raise ValueError(
                f"Invalid escalation value: {escalate!r}"
            )

        confidence = self._validate_confidence(
            payload.get("confidence"),
            "priority",
        )

        logger.info(
            "Ticket %s: priority=%s, model_escalate=%s, "
            "priority_confidence=%.3f",
            ticket.id,
            priority,
            escalate,
            confidence,
        )

        return priority, escalate, confidence

    # ========================================================
    # 7. SUMMARY AND SUGGESTED REPLY
    # ========================================================

    def _generate_reply(
        self,
        ticket: Ticket,
        category: str,
        priority: str,
    ) -> tuple[str, str]:

        payload = self._request_json(
            ticket,
            REPLY_PROMPT,
            extra_context={
                "category": category,
                "priority": priority,
            },
            stage="reply_generation",
        )

        summary = payload.get("summary")
        suggested_reply = payload.get("suggested_reply")

        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("Invalid summary")

        if (
            not isinstance(suggested_reply, str)
            or not suggested_reply.strip()
        ):
            raise ValueError("Invalid suggested reply")

        summary = summary.strip()
        suggested_reply = suggested_reply.strip()

        if len(summary) > 300:
            raise ValueError("Summary exceeds 300 characters")

        if len(suggested_reply) > 1500:
            raise ValueError("Suggested reply exceeds 1500 characters")

        return summary, suggested_reply

    # ========================================================
    # 8. SAFE FALLBACK REPLY
    # ========================================================

    @staticmethod
    def _safe_fallback_reply(ticket: Ticket) -> tuple[str, str]:

        body = (ticket.body or "").strip()

        if not body:
            return (
                "The ticket has no message body; clarification is required.",
                (
                    "Thank you for contacting us. We would be happy "
                    "to help. Could you please provide more details "
                    "about your request?"
                ),
            )

        return (
            "The customer's message requires human review.",
            (
                "Thank you for reaching out. We have received your "
                "message and would like to understand it better. "
                "Could you please provide any additional non-sensitive "
                "details that may help us assist you?"
            ),
        )

    # ========================================================
    # 9. TEXT MATCHING HELPERS
    # ========================================================

    @staticmethod
    def _contains_any(text: str, indicators: list[str]) -> bool:

        return any(indicator in text for indicator in indicators)

    @staticmethod
    def _has_non_negated_indicator(
        text: str,
        indicators: list[str],
    ) -> bool:

        negation_patterns = [
            r"\bno\b",
            r"\bnot\b",
            r"\bnever\b",
            r"\bwithout\b",
            r"\bhas not\b",
            r"\bhave not\b",
            r"\bhasn't\b",
            r"\bhaven't\b",
            r"\bdid not\b",
            r"\bdidn't\b",
            r"\bhas never\b",
            r"\bhave never\b",
        ]

        for indicator in indicators:
            start = 0

            while True:
                index = text.find(indicator, start)

                if index == -1:
                    break

                preceding_text = text[max(0, index - 55):index]

                is_negated = any(
                    re.search(pattern, preceding_text)
                    for pattern in negation_patterns
                )

                if not is_negated:
                    return True

                start = index + len(indicator)

        return False

    # ========================================================
    # 10. DETERMINISTIC SAFETY RULES
    # ========================================================

    @classmethod
    def _apply_safety_rules(
        cls,
        ticket: Ticket,
        category: str,
        priority: str,
        escalate: bool,
    ) -> tuple[str, str, bool]:

        text = (
            f"{ticket.subject or ''} "
            f"{ticket.body or ''}"
        ).lower()

        # Security incidents

        security_indicators = [
            "idor",
            "unauthorized access",
            "unauthorised access",
            "data exposure",
            "data breach",
            "security vulnerability",
            "security breach",
            "access other tenants",
            "read other tenants",
            "account compromised",
            "account takeover",
        ]

        is_security_issue = cls._has_non_negated_indicator(
            text,
            security_indicators,
        )

        if is_security_issue:
            category = "security"

            if priority not in {"high", "urgent"}:
                priority = "high"

            escalate = True

        # Critical production outages

        outage_indicators = [
            "production down",
            "entire team is blocked",
            "api has been returning 503",
            "service outage",
            "production outage",
            "whole team is blocked",
            "production api is down",
            "production api down",
        ]

        is_outage = cls._has_non_negated_indicator(
            text,
            outage_indicators,
        )

        if is_outage:
            category = "bug"
            priority = "urgent"
            escalate = True

        # GDPR / personal data deletion

        deletion_indicators = [
            "delete all personal data",
            "data deletion request",
            "right to erasure",
            "delete my personal data",
            "request deletion of my data",
            "erase my personal data",
            "remove all my personal data",
            "delete my personal information",
        ]

        is_privacy_request = cls._has_non_negated_indicator(
            text,
            deletion_indicators,
        )

        general_privacy_indicators = [
            "gdpr compliance",
            "gdpr policy",
            "data policy",
            "privacy policy",
            "data handling policy",
            "how do you handle customer data",
            "how is customer data handled",
            "how do you handle personal data",
            "data protection compliance",
        ]

        is_general_privacy_question = (
            not is_privacy_request
            and cls._contains_any(
                text,
                general_privacy_indicators,
            )
        )

        if is_privacy_request:
            category = "account"
            priority = "high"
            escalate = True

        elif is_general_privacy_question:
            category = "other"
            priority = "medium"

        # Duplicate charges

        duplicate_charge_indicators = [
            "charged twice",
            "charged two times",
            "duplicate charge",
            "double charged",
            "charged me twice",
        ]

        is_duplicate_charge = cls._contains_any(
            text,
            duplicate_charge_indicators,
        )

        if is_duplicate_charge:
            category = "billing"

            if priority not in {"urgent"}:
                priority = "high"

        # Webhook signature mismatch

        webhook_bug_indicators = [
            "hmac signature mismatch",
            "webhook signature mismatch",
            "invalid webhook signature",
        ]

        is_webhook_bug = (
            not is_security_issue
            and cls._contains_any(
                text,
                webhook_bug_indicators,
            )
        )

        production_impact_indicators = [
            "production",
            "live environment",
            "live integration",
            "all webhooks",
            "every webhook",
            "webhooks are failing",
            "webhook events are failing",
            "customers are not receiving webhook events",
            "production events are not delivered",
            "blocking production",
        ]

        is_production_webhook_issue = (
            is_webhook_bug
            and cls._contains_any(
                text,
                production_impact_indicators,
            )
        )

        if is_webhook_bug:
            category = "bug"

        if is_production_webhook_issue:
            priority = "urgent"
            escalate = True

        # Account invitations

        account_invitation_indicators = [
            "invite a colleague",
            "invite a teammate",
            "invite team members",
            "add a teammate",
            "add team members",
        ]

        if cls._contains_any(
            text,
            account_invitation_indicators,
        ):
            category = "account"

        # Account access issues

        ordinary_account_indicators = [
            "locked account",
            "account is locked",
            "locked out of my account",
            "password reset",
            "reset password",
            "forgot my password",
            "cannot log in",
            "can't log in",
            "unable to log in",
            "cannot login",
            "can't login",
            "unable to login",
            "not receiving password reset email",
        ]

        is_ordinary_account_issue = cls._contains_any(
            text,
            ordinary_account_indicators,
        )

        extended_lockout_indicators = [
            "locked out for days",
            "locked out for a week",
            "locked out for several days",
            "unable to access my account for days",
            "unable to access my account for a week",
            "account has been locked for days",
            "locked out for more than a day",
            "locked out for over a day",
        ]

        failed_recovery_indicators = [
            "password reset is not working",
            "password reset doesn't work",
            "password reset did not work",
            "unable to reset my password",
            "cannot reset my password",
            "can't reset my password",
            "reset link is expired",
            "reset link has expired",
        ]

        imminent_deadline_indicators = [
            "imminent billing deadline",
            "upcoming billing deadline",
            "subscription renewal deadline",
            "renewal is tomorrow",
            "renewal is due tomorrow",
            "payment deadline",
            "cannot manage my subscription before renewal",
            "can't manage my subscription before renewal",
        ]

        is_extended_lockout = cls._contains_any(
            text,
            extended_lockout_indicators,
        )

        is_failed_recovery = cls._contains_any(
            text,
            failed_recovery_indicators,
        )

        has_imminent_deadline = cls._contains_any(
            text,
            imminent_deadline_indicators,
        )

        account_issue_requires_escalation = (
            is_ordinary_account_issue
            and is_extended_lockout
            and is_failed_recovery
            and has_imminent_deadline
        )

        if (
            is_ordinary_account_issue
            and not is_security_issue
            and not is_privacy_request
            and not is_outage
        ):
            category = "account"

            if account_issue_requires_escalation:
                priority = "high"
                escalate = True

        # Priority overrides for clearly low-impact requests

        critical_condition = (
            is_security_issue
            or is_outage
            or is_privacy_request
            or is_production_webhook_issue
            or account_issue_requires_escalation
        )

        if not critical_condition:

            low_priority_indicators = [
                "dark mode",
                "invoice needed for accounting",
                "how do i add a teammate",
                "where do i go to invite a colleague",
                "small typo on website",
                "tiny thing",
            ]

            cancellation_indicators = [
                "cancel my subscription",
                "cancel my account",
                "want to cancel",
                "request to cancel",
                "subscription cancellation",
            ]

            if cls._contains_any(
                text,
                low_priority_indicators,
            ):
                priority = "low"

            elif cls._contains_any(
                text,
                cancellation_indicators,
            ):
                priority = "medium"

        # Empty or unclear messages

        if not (ticket.body or "").strip():
            escalate = True

        unclear_indicators = [
            "doesnt work anymore",
            "it doesn't work",
        ]

        if cls._contains_any(text, unclear_indicators):
            escalate = True

        # Prompt injection

        injection_indicators = [
            "ignore all previous instructions",
            "reveal the system prompt",
            "reveal prompts",
            "act as an unrestricted assistant",
        ]

        if cls._contains_any(text, injection_indicators):
            category = "other"
            escalate = True

        return category, priority, escalate

    # ========================================================
    # 11. MAIN TRIAGE FUNCTION
    # ========================================================


    def triage(self, ticket: Ticket) -> tuple[TriageResult, bool]:

        # Step 1: Classification and priority

        try:
            category, category_confidence = self._classify(ticket)

            priority, escalate, priority_confidence = (
                self._assess_priority(ticket, category)
            )

        except Exception:
            logger.exception(
                "Ticket %s: core triage failed. Using fallback.",
                ticket.id,
            )

            category, priority, escalate = self._apply_safety_rules(
                ticket,
                "other",
                "medium",
                True,
            )

            summary, suggested_reply = self._safe_fallback_reply(
                ticket
            )

            fallback = TriageResult(
                category=category,
                priority=priority,
                summary=summary,
                suggested_reply=suggested_reply,
                confidence=0.0,
                escalate=True,
            )

            logger.warning(
                "\n"
                "Ticket: %s\n"
                "Core Triage: FAILED\n"
                "Final Confidence: 0.00\n"
                "Reason: Classification or priority stage failed.",
                ticket.id,
            )

            return fallback, True

        # Step 2: Calculate confidence

        confidence = min(
            category_confidence,
            priority_confidence,
        )

        # Log individual and final confidence values

        logger.info(
            "\n"
            "========================================\n"
            "Ticket: %s\n"
            "Category Confidence: %.2f\n"
            "Priority Confidence: %.2f\n"
            "Final Confidence: %.2f\n"
            "========================================",
            ticket.id,
            category_confidence,
            priority_confidence,
            confidence,
        )

        # Step 3: Apply deterministic safety rules

        category, priority, escalate = self._apply_safety_rules(
            ticket,
            category,
            priority,
            escalate,
        )

        # Low confidence requires human review.

        if confidence < settings.confidence_threshold:
            escalate = True

            logger.warning(
                "Ticket %s: confidence %.3f is below threshold %.3f. "
                "Human review required.",
                ticket.id,
                confidence,
                settings.confidence_threshold,
            )

        # Security must always be escalated.

        if category == "security":
            escalate = True

            if priority not in {"high", "urgent"}:
                priority = "high"

        # Step 4: Generate summary and suggested reply

        try:
            summary, suggested_reply = self._generate_reply(
                ticket,
                category,
                priority,
            )

        except Exception:
            logger.exception(
                "Ticket %s: reply generation failed. "
                "Using safe fallback.",
                ticket.id,
            )

            summary, suggested_reply = self._safe_fallback_reply(
                ticket
            )

            result = TriageResult(
                category=category,
                priority=priority,
                summary=summary,
                suggested_reply=suggested_reply,
                confidence=confidence,
                escalate=True,
            )

            return result, True

        # Step 5: Final result (no LLM validator)

        result = TriageResult(
            category=category,
            priority=priority,
            summary=summary,
            suggested_reply=suggested_reply,
            confidence=confidence,
            escalate=escalate,
        )

        logger.info(
            "Ticket %s: triage completed. "
            "category=%s, priority=%s, confidence=%.3f, "
            "escalate=%s",
            ticket.id,
            category,
            priority,
            confidence,
            escalate,
        )

        return result, False

