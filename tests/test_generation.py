"""Tests for prompt-to-provider orchestration without a live LLM."""

import asyncio
import json

from backend.generation import generate_questions, generate_validated_questions
from backend.llm_client import LLMResponse
from backend.schemas import RetrievedChunk


class FakeLLMClient:
    def __init__(self, content=None):
        self.payload = None
        self.content = content or '{"questions": [], "refusal_reason": "context too short"}'

    async def generate(self, payload):
        self.payload = payload
        return LLMResponse(
            content=self.content,
            provider="fake",
            model="fake-model",
            prompt_tokens=12,
            completion_tokens=4,
            finish_reason="stop",
        )


def test_generate_questions_builds_prompt_and_keeps_source_handoff():
    async def scenario():
        llm_client = FakeLLMClient()
        chunk = RetrievedChunk(
            chunk_id="chunk-1",
            doc_id="doc-1",
            course_id="course-1",
            file_name="lesson.txt",
            page=2,
            chunk_index=0,
            content="Tìm kiếm nhị phân áp dụng cho mảng đã sắp xếp.",
            score=0.9,
        )

        result = await generate_questions(
            [chunk],
            course_name="Cấu trúc dữ liệu",
            bloom_level="understand",
            difficulty="easy",
            llm_client=llm_client,
        )

        assert llm_client.payload is not None
        assert llm_client.payload.messages[0]["role"] == "system"
        assert "Cấu trúc dữ liệu" in llm_client.payload.messages[1]["content"]
        assert result.raw_output.startswith('{"questions"')
        assert result.provider == "fake"
        assert result.prompt_version == llm_client.payload.prompt_version
        assert result.source_refs == llm_client.payload.source_refs
        assert result.source_refs[0].page == 2
        assert result.prompt_tokens == 12

    asyncio.run(scenario())


def test_generate_questions_forwards_the_concept_list_to_the_prompt():
    async def scenario():
        llm_client = FakeLLMClient()
        chunk = RetrievedChunk(
            chunk_id="chunk-1",
            doc_id="doc-1",
            course_id="course-1",
            file_name="lesson.txt",
            page=2,
            chunk_index=0,
            content="Tìm kiếm nhị phân áp dụng cho mảng đã sắp xếp.",
            score=0.9,
        )

        await generate_questions(
            [chunk],
            course_name="Cấu trúc dữ liệu",
            bloom_level="understand",
            difficulty="easy",
            concepts=["Tìm kiếm nhị phân", "Sắp xếp nhanh"],
            llm_client=llm_client,
        )

        user = llm_client.payload.messages[1]["content"]
        assert "Các khái niệm cần bao phủ" in user
        assert "  + Tìm kiếm nhị phân" in user
        assert "  + Sắp xếp nhanh" in user

    asyncio.run(scenario())


def test_generate_validated_questions_closes_the_loop():
    valid_question = {
        "question": "Tìm kiếm nhị phân yêu cầu điều kiện gì ở mảng đầu vào?",
        "options": [
            "Mảng đã được sắp xếp",
            "Mảng có kích thước lũy thừa của 2",
            "Mảng không chứa phần tử trùng lặp",
            "Mảng liên kết động qua con trỏ",
        ],
        "correct_option_id": "A",
        "explanation": "Tìm kiếm nhị phân chỉ đúng khi mảng đã được sắp xếp.",
        "distractor_rationales": [
            {"option_id": "B", "rationale": "Kích thước không bắt buộc là lũy thừa của 2."},
            {"option_id": "C", "rationale": "Phần tử trùng lặp không phá vỡ điều kiện tìm kiếm."},
            {"option_id": "D", "rationale": "Mảng liên kết không hỗ trợ truy cập ngẫu nhiên."},
        ],
        "source_ids": ["S1"],
        "evidence_quote": "mảng đã sắp xếp",
    }
    content = json.dumps(
        {"questions": [valid_question], "refusal_reason": ""}, ensure_ascii=False
    )

    async def scenario():
        llm_client = FakeLLMClient(content)
        chunk = RetrievedChunk(
            chunk_id="chunk-1",
            doc_id="doc-1",
            course_id="course-1",
            file_name="lesson.txt",
            page=2,
            chunk_index=0,
            content="Tìm kiếm nhị phân áp dụng cho mảng đã sắp xếp.",
            score=0.9,
        )

        outcome = await generate_validated_questions(
            [chunk],
            course_name="Cấu trúc dữ liệu",
            course_id="course-1",
            bloom_level="understand",
            difficulty="easy",
            llm_client=llm_client,
        )

        assert outcome.generation.provider == "fake"
        assert outcome.quality.accepted_count == 1
        question = outcome.quality.questions[0]
        assert question.course_id == "course-1"
        assert question.source_refs[0].chunk_id == "chunk-1"
        assert question.prompt_version == outcome.generation.prompt_version
        assert question.generator_model == "fake-model"

    asyncio.run(scenario())
