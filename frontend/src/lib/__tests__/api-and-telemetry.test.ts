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

test("requestJson aborts slow requests with REQUEST_TIMEOUT", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const mockFetch = ((_input: RequestInfo | URL, init?: RequestInit) => {
    return new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => {
        reject(new DOMException("The operation was aborted.", "AbortError"));
      });
    });
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  const pending = client.getHealth();
  const assertion = assert.rejects(pending, (err: unknown) => {
    assert.ok(err instanceof QuizForgeApiError);
    assert.equal(err.code, "REQUEST_TIMEOUT");
    assert.match(err.message, /60 giây/);
    assert.match(err.hint, /quá lâu/i);
    return true;
  });
  t.mock.timers.tick(60_000);
  await assertion;
});

test("adaptive diagnostic client sends learner id, answers, and reads profile", async () => {
  const calls: Array<{ url: string; method: string; body: string | null }> = [];
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({
      url,
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : null,
    });
    if (url.endsWith("/api/courses/course_1/diagnostics")) {
      return new Response(
        JSON.stringify({
          success: true,
          data: {
            session_id: "diag_1",
            course_id: "course_1",
            learner_id: "learner_1",
            status: "in_progress",
            question: {
              id: "q1",
              course_id: "course_1",
              type: "mcq",
              difficulty: "medium",
              bloom_level: "understand",
              question: "Câu hỏi mẫu đủ dài?",
              options: [
                { id: "A", text: "Một" },
                { id: "B", text: "Hai" },
                { id: "C", text: "Ba" },
                { id: "D", text: "Bốn" },
              ],
              concept_ids: [],
            },
            feedback: null,
            progress: { answered: 0, total_planned: 8, min_questions: 4 },
            result: null,
          },
        }),
        { status: 201 }
      );
    }
    if (url.endsWith("/api/diagnostics/diag_1/answers")) {
      return new Response(
        JSON.stringify({
          success: true,
          data: {
            session_id: "diag_1",
            course_id: "course_1",
            learner_id: "learner_1",
            status: "in_progress",
            question: null,
            feedback: {
              question_id: "q1",
              is_correct: false,
              selected_option_id: null,
              correct_option_id: "A",
              explanation: "Giải thích đáp án đúng.",
              difficulty: "medium",
              bloom_level: "understand",
              topic_id: "bloom:understand",
              topic_name: "Thông hiểu",
            },
            progress: { answered: 1, total_planned: 8, min_questions: 4 },
            result: null,
          },
        }),
        { status: 200 }
      );
    }
    return new Response(
      JSON.stringify({
        success: true,
        data: {
          course_id: "course_1",
          learner_id: "learner_1",
          assessed: true,
          overall_mastery: 0.65,
          level: "proficient",
          confidence: 0.4,
          sessions: 1,
          answered: 1,
          topics: [],
          weakest_topic: null,
          recommendation: {
            action: "practice_topic",
            title: "Ôn lại",
            reason: "Chủ đề yếu",
            question_ids: ["q1"],
          },
          updated_at: null,
        },
      }),
      { status: 200 }
    );
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  const session = await client.startDiagnostic("course_1", {
    learner_id: "learner_1",
    question_count: 8,
  });
  assert.equal(session.session_id, "diag_1");
  assert.equal(session.question?.difficulty, "medium");
  assert.equal(session.question && "correct_option_id" in session.question, false);

  const answered = await client.answerDiagnostic("diag_1", {
    question_id: "q1",
    selected_option_id: null,
  });
  assert.equal(answered.feedback?.is_correct, false);
  assert.equal(answered.progress.answered, 1);

  const profile = await client.getLearnerProfile("course_1", "learner_1");
  assert.equal(profile.level, "proficient");

  assert.equal(calls[0].method, "POST");
  assert.match(calls[0].body ?? "", /"learner_id":"learner_1"/);
  assert.equal(calls[1].method, "POST");
  assert.match(calls[1].body ?? "", /"selected_option_id":null/);
  assert.match(calls[2].url, /\/api\/courses\/course_1\/profile\?learner_id=learner_1/);
});

test("diagnostic readiness errors explain the minimum question count", () => {
  const error = new QuizForgeApiError(
    422,
    "DIAGNOSTIC_NOT_READY",
    "cần ít nhất 4 câu hỏi"
  );
  assert.match(error.hint, /4 câu/);
});

test("error hints expose the backend request id when provided", () => {
  const error = new QuizForgeApiError(
    500,
    "INTERNAL_ERROR",
    "Lỗi máy chủ",
    { request_id: "req-12345678" }
  );
  assert.equal(error.requestId, "req-12345678");
  assert.match(error.hint, /Mã yêu cầu: req-12345678/);
});

test("rate limit hints include the retry delay", () => {
  const error = new QuizForgeApiError(
    429,
    "RATE_LIMITED",
    "Thao tác quá nhanh",
    { retry_after_seconds: 7 }
  );
  assert.match(error.hint, /thử lại sau 7 giây/i);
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

test("deleteDocument calls the DELETE endpoint and exposes vector and question cleanup state", async () => {
  const calls: Array<{ url: string; method: string }> = [];
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), method: init?.method ?? "GET" });
    return new Response(
      JSON.stringify({
        success: true,
        data: {
          doc_id: "doc_1",
          course_id: "course_1",
          file_name: "lesson.pdf",
          sha256: "abc",
          page_count: 2,
          chunk_count: 9,
          created_at: "2026-12-11T10:00:00Z",
          vectors_deleted: true,
          questions_deleted: 3,
        },
        message: "Đã xóa tài liệu",
      }),
      { status: 200 }
    );
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  const result = await client.deleteDocument("course_1", "doc_1");

  assert.equal(result.vectors_deleted, true);
  assert.equal(result.questions_deleted, 3);
  assert.deepEqual(calls, [
    { url: "/api/courses/course_1/documents/doc_1", method: "DELETE" },
  ]);
});

test("assistant chat posts scope and unwraps citations", async () => {
  const calls: Array<{ url: string; method: string; body: string | null }> = [];
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({
      url: String(input),
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : null,
    });
    return new Response(
      JSON.stringify({
        success: true,
        data: {
          conversation_id: "conv_1",
          message_id: "msg_1",
          answer: "Cảm biến đo nhiệt độ [S1].",
          citations: [
            {
              source_id: "S1",
              doc_id: "doc_1",
              file_name: "bai.pdf",
              page: 2,
              chunk_index: 3,
              chunk_id: "doc_1:3",
              snippet: "Đoạn trích",
            },
          ],
          suggested_questions: [],
          mode: "explain",
          refused: false,
          prompt_version: "tutor-v1",
          created_at: "2026-12-16T10:00:00Z",
        },
      }),
      { status: 200 }
    );
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  const answer = await client.assistantChat("course_1", {
    learner_id: "learner_1",
    document_id: "doc_1",
    message: "Cảm biến là gì?",
    mode: "explain",
  });

  assert.equal(answer.conversation_id, "conv_1");
  assert.equal(answer.citations[0].chunk_id, "doc_1:3");
  assert.equal(calls[0].method, "POST");
  assert.match(calls[0].url, /\/api\/courses\/course_1\/assistant\/chat$/);
  assert.match(calls[0].body ?? "", /"document_id":"doc_1"/);
  assert.match(calls[0].body ?? "", /"mode":"explain"/);
});

test("assistant conversation list, detail and delete are learner scoped", async () => {
  const calls: Array<{ url: string; method: string }> = [];
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ url, method });
    if (method === "DELETE") {
      return new Response(
        JSON.stringify({
          success: true,
          data: { deleted: true, conversation_id: "conv_1" },
        }),
        { status: 200 }
      );
    }
    if (url.includes("/conversations/conv_1")) {
      return new Response(
        JSON.stringify({
          success: true,
          data: {
            conversation_id: "conv_1",
            course_id: "course_1",
            learner_id: "learner_1",
            document_id: null,
            created_at: "2026-12-16T10:00:00Z",
            updated_at: "2026-12-16T10:01:00Z",
            message_count: 2,
            messages: [],
          },
        }),
        { status: 200 }
      );
    }
    return new Response(
      JSON.stringify({
        success: true,
        data: [
          {
            conversation_id: "conv_1",
            course_id: "course_1",
            learner_id: "learner_1",
            document_id: "doc_1",
            created_at: "2026-12-16T10:00:00Z",
            updated_at: "2026-12-16T10:01:00Z",
            message_count: 2,
          },
        ],
      }),
      { status: 200 }
    );
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  const conversations = await client.listConversations("course_1", "learner_1");
  assert.equal(conversations[0].document_id, "doc_1");

  const detail = await client.getConversation(
    "course_1",
    "conv_1",
    "learner_1"
  );
  assert.equal(detail.message_count, 2);

  const deleted = await client.deleteConversation(
    "course_1",
    "conv_1",
    "learner_1"
  );
  assert.equal(deleted.deleted, true);

  assert.deepEqual(calls, [
    {
      url: "/api/courses/course_1/assistant/conversations?learner_id=learner_1",
      method: "GET",
    },
    {
      url: "/api/courses/course_1/assistant/conversations/conv_1?learner_id=learner_1",
      method: "GET",
    },
    {
      url: "/api/courses/course_1/assistant/conversations/conv_1?learner_id=learner_1",
      method: "DELETE",
    },
  ]);
});

test("assistant chat forwards an external abort as REQUEST_ABORTED", async () => {
  const mockFetch = ((_input: RequestInfo | URL, init?: RequestInit) => {
    return new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => {
        reject(new DOMException("The operation was aborted.", "AbortError"));
      });
    });
  }) as typeof fetch;

  const client = createQuizForgeClient(mockFetch);
  const controller = new AbortController();
  const pending = client.assistantChat(
    "course_1",
    { learner_id: "learner_1", message: "hỏi" },
    { signal: controller.signal }
  );
  const assertion = assert.rejects(pending, (err: unknown) => {
    assert.ok(err instanceof QuizForgeApiError);
    assert.equal(err.code, "REQUEST_ABORTED");
    return true;
  });
  controller.abort();
  await assertion;
});
