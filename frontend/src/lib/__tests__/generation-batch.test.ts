import assert from "node:assert/strict";
import test from "node:test";
import {
  countBatchShortfall,
  mergeQuestionBatch,
  replaceQuestionInList,
  usableQuestions,
} from "../generationBatch.ts";
import type { TargetMCQuestion } from "../types.ts";

function question(
  id: string,
  status: TargetMCQuestion["status"] = "draft"
): TargetMCQuestion {
  return {
    id,
    course_id: "course_1",
    type: "mcq",
    difficulty: "medium",
    bloom_level: "understand",
    question: `Câu ${id}`,
    options: [
      { id: "A", text: "A" },
      { id: "B", text: "B" },
      { id: "C", text: "C" },
      { id: "D", text: "D" },
    ],
    correct_option_id: "A",
    explanation: "Giải thích",
    source_refs: [],
    status,
  };
}

test("usableQuestions bỏ câu đã loại nhưng giữ draft và accepted", () => {
  const questions = [
    question("q1", "draft"),
    question("q2", "accepted"),
    question("q3", "rejected"),
  ];

  assert.deepEqual(
    usableQuestions(questions).map((item) => item.id),
    ["q1", "q2"]
  );
});

test("countBatchShortfall tính theo số câu dùng được, không tính rejected", () => {
  const batch = [
    question("q1"),
    question("q2"),
    question("q3", "rejected"),
  ];

  assert.equal(countBatchShortfall(10, batch), 8);
  assert.equal(countBatchShortfall(2, batch), 0);
  assert.equal(countBatchShortfall(1, batch), 0);
  assert.equal(countBatchShortfall(0, batch), 0);
});

test("mergeQuestionBatch gộp nhiều lần sinh và không nhân đôi câu", () => {
  const merged = mergeQuestionBatch(
    [question("q1"), question("q2")],
    [question("q2", "accepted"), question("q3")]
  );

  assert.deepEqual(
    merged.map((item) => item.id),
    ["q1", "q2", "q3"]
  );
  assert.equal(merged[1].status, "accepted");
});

test("replaceQuestionInList cập nhật đúng câu sau khi duyệt", () => {
  const updated = question("q2", "rejected");
  const next = replaceQuestionInList([question("q1"), question("q2")], updated);

  assert.equal(next[0].status, "draft");
  assert.equal(next[1], updated);
});
