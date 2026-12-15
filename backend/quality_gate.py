"""M3.Q - Validate raw LLM output before it becomes a question bank item.

The prompt asks for one JSON object with a ``questions`` list. This module is the
deterministic half of the quality gate:

1. Extract the JSON object even when a provider wraps it in Markdown/prose.
2. Validate the envelope (``questions`` list, ``refusal_reason`` string).
3. For each question, check grounding (``source_ids`` + ``evidence_quote``),
   required distractor rationales, forbidden positional options, and duplicate
   stems.
4. Convert survivors with ``questgen_to_target_schema`` and collect per-question
   rejection reasons instead of failing the whole batch.

Semantic judging (LLM-as-judge, difficulty calibration) is intentionally out of
scope: deterministic checks come first, and a judge should only rank what this
module has already accepted.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Optional, Sequence, Union

from backend.exam_context import ContextSource, find_evidence, sources_to_lookup
from backend.mcq_parsing import canon_text, has_positional_option
from backend.schemas import (
    BloomLevel,
    DifficultyLevel,
    QuestionStatus,
    TargetMCQuestion,
    questgen_to_target_schema,
)

# Vietnamese slide paragraphs often run 300-500 characters. A 300-character
# cap rejected grounded questions solely because DeepSeek copied a whole
# paragraph verbatim; 600 still keeps the evidence compact for the UI.
MAX_EVIDENCE_QUOTE_CHARS = 600
_MARKDOWN_FENCE = re.compile(r"^\s*```(?:json)?\s*", re.IGNORECASE)
_TRAILING_FENCE = re.compile(r"\s*```\s*$")


class QualityGateError(ValueError):
    """The raw response is unusable as a question envelope."""


@dataclass(frozen=True)
class RejectedQuestion:
    """A question that failed a deterministic check, with its raw payload."""

    index: int
    reason: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class QualityGateResult:
    """Accepted questions plus diagnostics for the rejected ones."""

    questions: tuple[TargetMCQuestion, ...]
    rejected: tuple[RejectedQuestion, ...]
    refusal_reason: str
    raw_question_count: int

    @property
    def accepted_count(self) -> int:
        return len(self.questions)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected)


def _strip_markdown_fence(text: str) -> str:
    text = _MARKDOWN_FENCE.sub("", text, count=1)
    text = _TRAILING_FENCE.sub("", text, count=1)
    return text.strip()


def _first_json_object(text: str) -> Optional[str]:
    """Return the first balanced ``{...}`` block, ignoring braces inside strings."""
    start = text.find("{")
    if start < 0:
        return None

    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def parse_question_payload(raw_output: str) -> dict[str, Any]:
    """Parse and minimally validate the top-level generation envelope.

    Accepts a bare JSON object, a fenced ```json block, or JSON embedded in a
    short prose response. Raises ``QualityGateError`` when no usable object is
    present; per-question problems are handled by ``validate_generated_questions``.
    """
    text = _strip_markdown_fence(raw_output or "")
    if not text:
        raise QualityGateError("LLM returned an empty response")

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        candidate = _first_json_object(text)
        if candidate is None:
            raise QualityGateError("LLM response does not contain a JSON object") from None
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise QualityGateError(f"LLM response is not valid JSON: {exc.msg}") from exc

    if not isinstance(payload, dict):
        raise QualityGateError("LLM response must be a JSON object")
    if "questions" not in payload:
        raise QualityGateError("LLM response is missing the 'questions' field")
    if not isinstance(payload["questions"], list):
        raise QualityGateError("'questions' must be a list")

    refusal_reason = payload.get("refusal_reason", "")
    if refusal_reason is None:
        refusal_reason = ""
    if not isinstance(refusal_reason, str):
        raise QualityGateError("'refusal_reason' must be a string")
    return payload


def _question_id(prefix: str, stem: str, course_id: str) -> str:
    """Deterministic ID from the course and normalized stem.

    ``course_id`` is part of the hash so two courses that happen to ask the same
    question do not collide in the question bank (which keys by ID).
    """
    payload = f"{course_id}\x1f{canon_text(stem)}".encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()[:12]
    return f"{prefix or 'q'}_{digest}"


def _source_ids(raw_question: dict[str, Any]) -> Optional[list[str]]:
    value = raw_question.get("source_ids")
    if not isinstance(value, list):
        return None
    # Preserve order but avoid duplicate SourceReference rows.
    return list(dict.fromkeys(str(source_id) for source_id in value))


def _coerce_plan_index(value: Any) -> Optional[int]:
    """Convert a 1-based ``plan_index`` into a 0-based list position."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value - 1
    if isinstance(value, float) and value.is_integer():
        return int(value) - 1
    if isinstance(value, str) and value.strip():
        try:
            return int(value.strip()) - 1
        except ValueError:
            return None
    return None


def _resolve_plan_position(
    raw_question: dict[str, Any],
    index: int,
    plan: Sequence[tuple[Any, ...]],
    used: set[int],
    source_ids: Optional[Sequence[str]],
) -> tuple[Optional[int], Optional[str]]:
    """Find the blueprint slot a raw question implements.

    The model is asked to echo ``plan_index`` (1-based). When it omits the
    field, a unique source match is the strongest fallback because the plan
    pins every question to a chunk; plain list position is the last resort.
    This keeps tiers correct when the model skips or reorders a plan item
    instead of silently shifting every later question by one slot.
    """
    if raw_question.get("plan_index") is not None:
        position = _coerce_plan_index(raw_question.get("plan_index"))
        if position is None:
            return None, "plan_index must be an integer"
        if position < 0 or position >= len(plan):
            return None, f"plan_index must be between 1 and {len(plan)}"
        if position in used:
            return None, f"duplicate plan_index {position + 1}"
        return position, None

    cited = set(source_ids or ())
    candidates = [
        position
        for position in range(len(plan))
        if position not in used
        and len(plan[position]) > 2
        and plan[position][2]
        and plan[position][2] in cited
    ]
    if len(candidates) == 1:
        return candidates[0], None
    if index < len(plan) and index not in used:
        return index, None
    for position in range(len(plan)):
        if position not in used:
            return position, None
    return None, "no plan slot left for this extra question"


def _reject(index: int, reason: str, raw: dict[str, Any]) -> RejectedQuestion:
    return RejectedQuestion(index=index, reason=reason, raw=raw)


def validate_generated_questions(
    raw_output: str,
    *,
    course_id: str,
    source_refs: Sequence[ContextSource],
    question_id_prefix: str = "q",
    bloom_level: Optional[Union[BloomLevel, str]] = None,
    difficulty: Optional[Union[DifficultyLevel, str]] = None,
    question_plan: Optional[
        Sequence[
            tuple[
                Union[BloomLevel, str],
                Union[DifficultyLevel, str],
                Optional[str],
            ]
        ]
    ] = None,
    status: Union[QuestionStatus, str] = QuestionStatus.DRAFT,
    prompt_version: Optional[str] = None,
    generator_model: Optional[str] = None,
    concept_ids: Optional[Sequence[str]] = None,
    require_evidence: bool = True,
    require_rationales: bool = True,
    reject_positional_options: bool = True,
    existing_stems: Sequence[str] = (),
    shuffle: bool = True,
) -> QualityGateResult:
    """Validate raw model output and return accepted ``TargetMCQuestion`` items.

    ``source_refs`` must be the exact ``ContextSource`` tuple that was placed in
    the prompt, because ``evidence_quote`` is checked against those contents.
    Per-question failures are collected in ``rejected``; only a malformed
    envelope raises ``QualityGateError``.

    ``question_plan`` maps each raw question index to the Bloom/difficulty pair
    the prompt asked for. A third optional item is the ``source_id`` that the
    question must cite, so an exam can guarantee one question per planned chunk
    instead of letting the model reuse a favourite page. It also lets one batch
    carry a mixed exam blueprint while keeping tag assignment exact.
    """
    payload = parse_question_payload(raw_output)
    raw_questions = payload["questions"]
    refusal_reason = payload.get("refusal_reason", "") or ""
    source_lookup = sources_to_lookup(source_refs)
    seen_stems = {canon_text(stem) for stem in existing_stems}
    seen_stems.discard("")

    accepted: list[TargetMCQuestion] = []
    rejected: list[RejectedQuestion] = []
    used_plan_positions: set[int] = set()

    for index, raw_question in enumerate(raw_questions):
        if not isinstance(raw_question, dict):
            rejected.append(_reject(index, "question must be a JSON object", {}))
            continue

        stem = str(raw_question.get("question") or raw_question.get("stem") or "").strip()
        if not stem:
            rejected.append(_reject(index, "missing question stem", raw_question))
            continue

        normalized_stem = canon_text(stem)
        if normalized_stem in seen_stems:
            rejected.append(_reject(index, "duplicate question stem", raw_question))
            continue

        source_ids = _source_ids(raw_question)
        planned_bloom, planned_difficulty = bloom_level, difficulty
        expected_source_id: Optional[str] = None
        plan_position: Optional[int] = None
        if question_plan is not None:
            plan_position, plan_error = _resolve_plan_position(
                raw_question,
                index,
                question_plan,
                used_plan_positions,
                source_ids,
            )
            if plan_error is not None or plan_position is None:
                rejected.append(
                    _reject(
                        index,
                        plan_error or "question does not match a plan slot",
                        raw_question,
                    )
                )
                continue
            entry = question_plan[plan_position]
            planned_bloom, planned_difficulty = entry[0], entry[1]
            if len(entry) > 2 and entry[2]:
                expected_source_id = str(entry[2]).strip() or None

        if require_evidence:
            if source_ids is None or not source_ids:
                rejected.append(
                    _reject(index, "source_ids must be a non-empty list", raw_question)
                )
                continue
            unknown = [source_id for source_id in source_ids if source_id not in source_lookup]
            if unknown:
                rejected.append(
                    _reject(index, f"unknown source_ids: {unknown}", raw_question)
                )
                continue
            if expected_source_id is not None and expected_source_id not in source_ids:
                rejected.append(
                    _reject(
                        index,
                        f"question must cite its assigned source {expected_source_id}",
                        raw_question,
                    )
                )
                continue
            evidence_quote = str(raw_question.get("evidence_quote") or "").strip()
            if not evidence_quote:
                rejected.append(_reject(index, "evidence_quote is required", raw_question))
                continue
            if len(evidence_quote) > MAX_EVIDENCE_QUOTE_CHARS:
                rejected.append(
                    _reject(
                        index,
                        f"evidence_quote exceeds {MAX_EVIDENCE_QUOTE_CHARS} characters",
                        raw_question,
                    )
                )
                continue
            # The planned source is the coverage unit: the evidence must be
            # found there, not merely in another source the question happens to
            # cite alongside it.
            evidence_source_ids = (
                [expected_source_id] if expected_source_id is not None else source_ids
            )
            if not find_evidence(evidence_quote, source_refs, evidence_source_ids):
                rejected.append(
                    _reject(
                        index,
                        "evidence_quote was not found in the cited sources",
                        raw_question,
                    )
                )
                continue

        if require_rationales and not raw_question.get("distractor_rationales"):
            rejected.append(
                _reject(index, "distractor_rationales are required", raw_question)
            )
            continue

        if reject_positional_options:
            raw_options = raw_question.get("options")
            if isinstance(raw_options, list) and has_positional_option(
                [str(option) for option in raw_options]
            ):
                rejected.append(
                    _reject(
                        index,
                        "position-dependent options are not allowed",
                        raw_question,
                    )
                )
                continue

        # Normalize source IDs before the adapter resolves them in source_lookup.
        adapter_input = dict(raw_question)
        if source_ids is not None:
            adapter_input["source_ids"] = source_ids

        adapter_status = status.value if isinstance(status, QuestionStatus) else status
        try:
            question = questgen_to_target_schema(
                adapter_input,
                question_id=_question_id(question_id_prefix, stem, course_id),
                course_id=course_id,
                source_lookup=source_lookup,
                status=adapter_status,
                bloom_level=planned_bloom,
                difficulty=planned_difficulty,
                strict_sources=True,
                strict_labels=False,
                shuffle=shuffle,
                concept_ids=list(concept_ids or []),
                generator_model=generator_model,
                prompt_version=prompt_version,
            )
        except (TypeError, ValueError) as exc:
            rejected.append(_reject(index, str(exc), raw_question))
            continue

        seen_stems.add(normalized_stem)
        if plan_position is not None:
            # Only a question that survives every check consumes its slot, so a
            # rejected attempt does not block a later valid one.
            used_plan_positions.add(plan_position)
        accepted.append(question)

    return QualityGateResult(
        questions=tuple(accepted),
        rejected=tuple(rejected),
        refusal_reason=refusal_reason,
        raw_question_count=len(raw_questions),
    )
