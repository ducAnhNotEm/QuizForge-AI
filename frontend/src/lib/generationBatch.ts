import type { TargetMCQuestion } from "./types.ts";

/** Questions that can enter a practice/diagnostic session. */
export function usableQuestions(
  questions: TargetMCQuestion[]
): TargetMCQuestion[] {
  return questions.filter((question) => question.status !== "rejected");
}

/**
 * Accumulate generated batches for "Sinh bù" without duplicating a question
 * that the backend already returned in an earlier round.
 */
export function mergeQuestionBatch(
  existing: TargetMCQuestion[],
  incoming: TargetMCQuestion[]
): TargetMCQuestion[] {
  const byId = new Map(existing.map((question) => [question.id, question]));
  for (const question of incoming) {
    byId.set(question.id, question);
  }
  return [...byId.values()];
}

/** How many more accepted questions the current generation batch still needs. */
export function countBatchShortfall(
  target: number,
  questions: TargetMCQuestion[]
): number {
  if (target <= 0) return 0;
  return Math.max(0, target - usableQuestions(questions).length);
}

/** Replace one question in a list after a review without changing its order. */
export function replaceQuestionInList(
  questions: TargetMCQuestion[],
  updated: TargetMCQuestion
): TargetMCQuestion[] {
  return questions.map((question) =>
    question.id === updated.id ? updated : question
  );
}
