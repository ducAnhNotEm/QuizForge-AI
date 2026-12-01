import assert from "node:assert/strict";
import test from "node:test";
import { createQuizForgeClient, QuizForgeApiError } from "../api.ts";
import { computeMasteryOverview } from "../telemetry.ts";
import type { LocalAttemptRecord } from "../types.ts";

test("createQuizForgeClient unwraps success envelope for courses and generation", async () => {
  const calls: Array<{ url: string; method: string }> = [];
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, method: init?.method ?? "GET" });
    if (url.endsWith("/api/courses") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          success: true,
          data: {
            id: "course_1",
            name: "Hệ thống phân tán",
            description: "Chương 4",
            created_at: "2026-11-29T10:00:00Z",
          },
          message: "Đã tạo môn học",
        }),
        { status: 201 }
      );
    }
    return new Response(
      JSON.stringify({
        success: true,
        data: { status: "ok", prompt_version: "mcq-v1.1", question_count: 0 },
      }),
      { status: 200 }
    );
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  const health = await client.getHealth();
  assert.equal(health.prompt_version, "mcq-v1.1");

  const course = await client.createCourse("Hệ thống phân tán", "Chương 4");
  assert.equal(course.id, "course_1");
  assert.equal(calls[1].method, "POST");
});

test("createQuizForgeClient maps backend error envelope and Ollama hint", async () => {
  const mockFetch = (async () => {
    return new Response(
      JSON.stringify({
        success: false,
        error: {
          code: "EMBEDDING_ERROR",
          message: "Could not create embeddings with Ollama model 'embeddinggemma'",
          details: {},
        },
      }),
      { status: 502 }
    );
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  await assert.rejects(
    () => client.searchCourse("course_1", "raft"),
    (err: unknown) => {
      assert.ok(err instanceof QuizForgeApiError);
      assert.equal(err.code, "EMBEDDING_ERROR");
      assert.equal(err.status, 502);
      assert.match(err.hint, /embeddinggemma/i);
      return true;
    }
  );
});

test("computeMasteryOverview aggregates Bloom tiers and weakest topics accurately", () => {
  const attempts: LocalAttemptRecord[] = [
    {
      id: "a1",
      course_id: "c1",
      question_id: "q1",
      topic: "Raft.pdf",
      bloom_level: "remember",
      difficulty: "easy",
      selected_option_id: "A",
      correct_option_id: "A",
      is_correct: true,
      dont_know: false,
      hint_used: false,
      time_spent_seconds: 20,
      answered_at: "2026-11-29T10:00:00Z",
      mode: "adaptive",
    },
    {
      id: "a2",
      course_id: "c1",
      question_id: "q2",
      topic: "CAP.pdf",
      bloom_level: "analyze",
      difficulty: "hard",
      selected_option_id: "B",
      correct_option_id: "C",
      is_correct: false,
      dont_know: false,
      hint_used: true,
      time_spent_seconds: 40,
      answered_at: "2026-11-29T10:01:00Z",
      mode: "adaptive",
    },
    {
      id: "a3",
      course_id: "c2",
      question_id: "q3",
      topic: "Other.pdf",
      bloom_level: "apply",
      difficulty: "medium",
      selected_option_id: "D",
      correct_option_id: "D",
      is_correct: true,
      dont_know: false,
      hint_used: false,
      time_spent_seconds: 30,
      answered_at: "2026-11-29T10:02:00Z",
      mode: "timed",
    },
  ];

  const c1 = computeMasteryOverview(attempts, "c1");
  assert.equal(c1.totalAttempts, 2);
  assert.equal(c1.correctCount, 1);
  assert.equal(c1.overallAccuracyPct, 50);
  assert.equal(c1.totalMinutes, 1);
  assert.equal(c1.highestMasteredBloom, "Nhận biết");
  assert.equal(c1.weakestTopic?.topic, "CAP.pdf");
  assert.equal(c1.weakestTopic?.status, "needs_review");
});
