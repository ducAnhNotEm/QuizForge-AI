import {
  BLOOM_META,
  type BloomLevel,
  type LocalAttemptRecord,
  type TopicMasterySummary,
} from "./types.ts";

const ATTEMPTS_STORAGE_KEY = "quizforge.attempts.v1";
const CONCEPTS_STORAGE_KEY = "quizforge.concepts.v1";
const LEARNER_STORAGE_KEY = "quizforge.learner_id.v1";

/**
 * Stable anonymous learner id for this browser.
 *
 * The backend profile is keyed by (course_id, learner_id). Until the project
 * has real accounts, a local id keeps diagnostics and mastery scoped to the
 * same person across page reloads without sending personal data anywhere.
 */
export function getOrCreateLearnerId(): string {
  if (typeof window === "undefined") return "local-learner";
  try {
    const existing = window.localStorage.getItem(LEARNER_STORAGE_KEY);
    if (existing && existing.trim()) return existing;
    const suffix =
      typeof window.crypto?.randomUUID === "function"
        ? window.crypto.randomUUID().replace(/-/g, "").slice(0, 16)
        : Math.random().toString(36).slice(2, 18);
    const generated = `learner_${suffix}`;
    window.localStorage.setItem(LEARNER_STORAGE_KEY, generated);
    return generated;
  } catch {
    return "local-learner";
  }
}

export function loadAttempts(): LocalAttemptRecord[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(ATTEMPTS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as LocalAttemptRecord[]) : [];
  } catch {
    return [];
  }
}

export function saveAttempts(attempts: LocalAttemptRecord[]): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(ATTEMPTS_STORAGE_KEY, JSON.stringify(attempts));
  } catch {
    // Ignore quota failures in private browsing.
  }
}

export function loadCustomTopics(courseId: string): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(CONCEPTS_STORAGE_KEY);
    if (!raw) return [];
    const map = JSON.parse(raw) as Record<string, string[]>;
    return Array.isArray(map[courseId]) ? map[courseId] : [];
  } catch {
    return [];
  }
}

export function saveCustomTopics(courseId: string, topics: string[]): void {
  if (typeof window === "undefined") return;
  try {
    const raw = window.localStorage.getItem(CONCEPTS_STORAGE_KEY);
    const map = raw ? (JSON.parse(raw) as Record<string, string[]>) : {};
    map[courseId] = topics;
    window.localStorage.setItem(CONCEPTS_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Ignore storage errors.
  }
}

export interface MasteryOverview {
  totalAttempts: number;
  correctCount: number;
  overallAccuracyPct: number;
  totalMinutes: number;
  bloomStats: Array<{
    level: BloomLevel;
    label: string;
    attempts: number;
    correct: number;
    accuracyPct: number;
  }>;
  highestMasteredBloom: string;
  topics: TopicMasterySummary[];
  weakestTopic: TopicMasterySummary | null;
}

export function computeMasteryOverview(
  attempts: LocalAttemptRecord[],
  courseId?: string
): MasteryOverview {
  const scoped = courseId
    ? attempts.filter((item) => item.course_id === courseId)
    : attempts;

  const totalAttempts = scoped.length;
  const correctCount = scoped.filter((item) => item.is_correct).length;
  const overallAccuracyPct =
    totalAttempts > 0 ? Math.round((correctCount / totalAttempts) * 100) : 0;

  const totalSeconds = scoped.reduce(
    (sum, item) => sum + (item.time_spent_seconds || 0),
    0
  );

  const bloomLevels: BloomLevel[] = [
    "remember",
    "understand",
    "apply",
    "analyze",
    "evaluate",
    "create",
  ];

  const bloomStats = bloomLevels.map((level) => {
    const matches = scoped.filter((item) => item.bloom_level === level);
    const correct = matches.filter((item) => item.is_correct).length;
    return {
      level,
      label: BLOOM_META[level].label,
      attempts: matches.length,
      correct,
      accuracyPct:
        matches.length > 0 ? Math.round((correct / matches.length) * 100) : 0,
    };
  });

  const masteredBlooms = bloomStats.filter(
    (item) => item.attempts > 0 && item.accuracyPct >= 70
  );
  const highestMasteredBloom =
    masteredBlooms.length > 0
      ? masteredBlooms[masteredBlooms.length - 1].label
      : totalAttempts > 0
      ? "Đang xây dựng nền tảng"
      : "Chưa có dữ liệu";

  const topicMap = new Map<string, LocalAttemptRecord[]>();
  for (const item of scoped) {
    const key = item.topic.trim() || "Tổng hợp học phần";
    const list = topicMap.get(key) ?? [];
    list.push(item);
    topicMap.set(key, list);
  }

  const topics: TopicMasterySummary[] = Array.from(topicMap.entries())
    .map(([topic, items]) => {
      const correct = items.filter((item) => item.is_correct).length;
      const accuracyPct = Math.round((correct / items.length) * 100);
      const latest = items.reduce((a, b) =>
        a.answered_at > b.answered_at ? a : b
      );
      const status: TopicMasterySummary["status"] =
        accuracyPct >= 75
          ? "mastered"
          : accuracyPct >= 50
          ? "progressing"
          : "needs_review";
      return {
        topic,
        attempts: items.length,
        correct,
        accuracyPct,
        dominantBloom: latest.bloom_level,
        lastPracticedAt: latest.answered_at,
        status,
      };
    })
    .sort((a, b) => a.accuracyPct - b.accuracyPct);

  const weakestTopic =
    topics.find((item) => item.accuracyPct < 75) ?? topics[0] ?? null;

  return {
    totalAttempts,
    correctCount,
    overallAccuracyPct,
    totalMinutes: Math.round((totalSeconds / 60) * 10) / 10,
    bloomStats,
    highestMasteredBloom,
    topics,
    weakestTopic,
  };
}
