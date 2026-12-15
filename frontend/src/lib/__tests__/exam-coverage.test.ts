import assert from "node:assert/strict";
import test from "node:test";
import {
  bloomShortfalls,
  plannedQuestionShortfall,
} from "../exam-coverage.ts";
import type {
  CognitiveMastery,
  ExamBlueprintItem,
  ExamCoverage,
} from "../types.ts";

function coverage(planned: number, total: number): ExamCoverage {
  return {
    documents: 1,
    chunks_total: 12,
    chunks_sampled: 12,
    chunks_planned: 12,
    chunks_used: 11,
    questions_planned: planned,
    questions_generated: total,
    questions_reused: 0,
    questions_fallback: 0,
    questions_total: total,
    rejected: 0,
    failed_batches: 0,
    retried_slots: 0,
    recovered_slots: 0,
  };
}

function cognitive(
  attempts: Partial<Record<CognitiveMastery["bloom_level"], number>>
): CognitiveMastery[] {
  return Object.entries(attempts).map(([bloom_level, count]) => ({
    bloom_level: bloom_level as CognitiveMastery["bloom_level"],
    name: bloom_level,
    attempts: count as number,
    correct: 0,
    mastery: 0,
    level: "unknown",
  }));
}

test("plannedQuestionShortfall reports missing and complete exams", () => {
  assert.equal(plannedQuestionShortfall(null), 0);
  assert.equal(plannedQuestionShortfall(coverage(12, 10)), 2);
  assert.equal(plannedQuestionShortfall(coverage(12, 12)), 0);
  // A bank top-up can never make the exam longer than the blueprint, but a
  // defensive UI must not show a negative shortfall if it ever happens.
  assert.equal(plannedQuestionShortfall(coverage(12, 13)), 0);
});

test("bloomShortfalls lists only tiers with fewer questions than planned", () => {
  const blueprint: ExamBlueprintItem[] = [
    { bloom_level: "remember", difficulty: "easy", count: 3 },
    { bloom_level: "understand", difficulty: "easy", count: 3 },
    { bloom_level: "apply", difficulty: "medium", count: 2 },
  ];
  const gaps = bloomShortfalls(
    blueprint,
    cognitive({ remember: 3, understand: 1, apply: 2 })
  );

  assert.deepEqual(gaps, [
    { bloom_level: "understand", planned: 3, actual: 1 },
  ]);
});

test("bloomShortfalls is empty when every planned tier is covered", () => {
  const blueprint: ExamBlueprintItem[] = [
    { bloom_level: "remember", difficulty: "easy", count: 2 },
    { bloom_level: "create", difficulty: "hard", count: 1 },
  ];

  assert.deepEqual(
    bloomShortfalls(blueprint, cognitive({ remember: 2, create: 1 })),
    []
  );
});
