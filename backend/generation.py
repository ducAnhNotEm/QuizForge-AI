"""Question-generation orchestration for M3.

This module builds the existing SV1 prompt and sends it to the SV2 LLM client.
It returns raw model output plus source metadata; JSON parsing and target-schema
validation remain with the SV3 quality-gate module.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Union

from backend.exam_context import AssembledContext, ContextSource, DEFAULT_MAX_CONTEXT_TOKENS
from backend.llm_client import LLMClient, LLMResponse
from backend.prompts import PromptPayload, build_mcq_prompt
from backend.quality_gate import QualityGateResult, validate_generated_questions
from backend.schemas import BloomLevel, DifficultyLevel, RetrievedChunk


@dataclass(frozen=True)
class GenerationResult:
    raw_output: str
    provider: str
    model: str
    prompt_version: str
    response_schema: dict
    source_refs: tuple[ContextSource, ...]
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    finish_reason: Optional[str] = None


@dataclass(frozen=True)
class ValidatedGeneration:
    """Raw provider output plus the deterministic quality-gate result."""

    generation: GenerationResult
    quality: QualityGateResult


async def generate_from_prompt(
    prompt: PromptPayload,
    *,
    llm_client: LLMClient,
) -> GenerationResult:
    """Send a prepared prompt to the provider without parsing its response."""

    response: LLMResponse = await llm_client.generate(prompt)
    return GenerationResult(
        raw_output=response.content,
        provider=response.provider,
        model=response.model,
        prompt_version=prompt.prompt_version,
        response_schema=prompt.response_schema,
        source_refs=prompt.source_refs,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        finish_reason=response.finish_reason,
    )


async def generate_questions(
    context: Union[AssembledContext, Sequence[RetrievedChunk]],
    *,
    course_name: str,
    bloom_level: Union[BloomLevel, str],
    difficulty: Union[DifficultyLevel, str],
    llm_client: LLMClient,
    count: int = 1,
    concept: Optional[str] = None,
    concepts: Optional[Sequence[str]] = None,
    misconceptions: Optional[Sequence[str]] = None,
    language: str = "vi",
    max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
    plan: Optional[
        Sequence[
            tuple[
                Union[BloomLevel, str],
                Union[DifficultyLevel, str],
                Optional[str],
            ]
        ]
    ] = None,
) -> GenerationResult:
    """Build an M3 prompt from retrieved context and generate raw model output."""

    prompt = build_mcq_prompt(
        context,
        course_name=course_name,
        bloom_level=bloom_level,
        difficulty=difficulty,
        count=count,
        concept=concept,
        concepts=concepts,
        misconceptions=misconceptions,
        language=language,
        max_context_tokens=max_context_tokens,
        plan=plan,
    )
    return await generate_from_prompt(prompt, llm_client=llm_client)


async def generate_validated_questions(
    context: Union[AssembledContext, Sequence[RetrievedChunk]],
    *,
    course_name: str,
    course_id: str,
    bloom_level: Union[BloomLevel, str],
    difficulty: Union[DifficultyLevel, str],
    llm_client: LLMClient,
    count: int = 1,
    concept: Optional[str] = None,
    concepts: Optional[Sequence[str]] = None,
    misconceptions: Optional[Sequence[str]] = None,
    language: str = "vi",
    max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
    question_id_prefix: str = "q",
    concept_ids: Optional[Sequence[str]] = None,
    require_evidence: bool = True,
    require_rationales: bool = True,
    reject_positional_options: bool = True,
    existing_stems: Sequence[str] = (),
    shuffle: bool = True,
    plan: Optional[
        Sequence[
            tuple[
                Union[BloomLevel, str],
                Union[DifficultyLevel, str],
                Optional[str],
            ]
        ]
    ] = None,
    status: str = "draft",
) -> ValidatedGeneration:
    """Generate raw output, then run the deterministic quality gate in one call.

    This is the minimal closed loop: the same ``ContextSource`` objects sent to
    the model are used to verify ``source_ids`` and ``evidence_quote``, so a
    hallucinated citation is rejected instead of entering the question bank.
    """
    generation = await generate_questions(
        context,
        course_name=course_name,
        bloom_level=bloom_level,
        difficulty=difficulty,
        llm_client=llm_client,
        count=count,
        concept=concept,
        concepts=concepts,
        misconceptions=misconceptions,
        language=language,
        max_context_tokens=max_context_tokens,
        plan=plan,
    )
    quality = validate_generated_questions(
        generation.raw_output,
        course_id=course_id,
        source_refs=generation.source_refs,
        question_id_prefix=question_id_prefix,
        bloom_level=bloom_level,
        difficulty=difficulty,
        question_plan=plan,
        status=status,
        prompt_version=generation.prompt_version,
        generator_model=generation.model,
        concept_ids=concept_ids,
        require_evidence=require_evidence,
        require_rationales=require_rationales,
        reject_positional_options=reject_positional_options,
        existing_stems=existing_stems,
        shuffle=shuffle,
    )
    return ValidatedGeneration(generation=generation, quality=quality)
