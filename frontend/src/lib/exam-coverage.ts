import { BLOOM_META } from "./types.ts";
import type {
  BloomLevel,
  CognitiveMastery,
  ExamBlueprintItem,
  ExamCoverage,
} from "./types.ts";

/**
 * Questions the generated exam is missing compared with its blueprint.
 *
 * The backend fills gaps from the question bank and fallback questions, but a
 * failed repair can still leave the exam one or two questions short. The UI
 * must say so instead of presenting the short exam as if it matched the plan.
 */
export function plannedQuestionShortfall(
  coverage: ExamCoverage | null
): number {
  if (!coverage) return 0;
  return Math.max(0, coverage.questions_planned - coverage.questions_total);
}

export interface BloomShortfall {
  bloom_level: BloomLevel;
  planned: number;
  actual: number;
}

/**
 * Bloom tiers that received fewer questions than the blueprint planned.
 *
 * Bank reuse and fallback repair preserve total coverage but can skew the
 * per-tier composition, so the total count alone is not enough.
 */
export function bloomShortfalls(
  blueprint: ExamBlueprintItem[],
  cognitive: CognitiveMastery[]
): BloomShortfall[] {
  const planned = new Map<BloomLevel, number>();
  for (const item of blueprint) {
    planned.set(
      item.bloom_level,
      (planned.get(item.bloom_level) ?? 0) + item.count
    );
  }
  const actual = new Map<BloomLevel, number>();
  for (const item of cognitive) {
    actual.set(item.bloom_level, item.attempts);
  }

  return [...planned.entries()]
    .map(([bloom_level, plannedCount]) => ({
      bloom_level,
      planned: plannedCount,
      actual: actual.get(bloom_level) ?? 0,
    }))
    .filter((item) => item.actual < item.planned)
    .sort(
      (a, b) =>
        BLOOM_META[a.bloom_level].order - BLOOM_META[b.bloom_level].order
    );
}
