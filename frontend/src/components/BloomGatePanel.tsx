"use client";

import React from "react";
import {
  CheckCircle2,
  Lock,
  LockKeyhole,
  Sparkles,
  Unlock,
} from "lucide-react";
import {
  BLOOM_META,
  type BloomGate,
  type BloomLevel,
} from "@/lib/types";

const BLOOM_ORDER: BloomLevel[] = [
  "remember",
  "understand",
  "apply",
  "analyze",
  "evaluate",
  "create",
];

function percent(value: number): number {
  return Math.round(Math.max(0, Math.min(1, value)) * 100);
}

interface BloomGatePanelProps {
  gate?: BloomGate | null;
  /** The first exam is a placement probe: all six tiers stay open. */
  placement?: boolean;
  compact?: boolean;
  className?: string;
}

export function BloomGatePanel({
  gate,
  placement = false,
  compact = false,
  className = "",
}: BloomGatePanelProps) {
  const threshold = gate?.threshold ?? 0.6;
  const minAttempts = gate?.min_attempts ?? 3;
  const unlockedOrder = placement
    ? BLOOM_ORDER.length
    : gate
      ? BLOOM_META[gate.unlocked_level].order
      : BLOOM_META.apply.order;
  const nextLevel = placement ? null : gate?.next_level ?? null;
  const newlyUnlocked = placement ? [] : gate?.newly_unlocked ?? [];
  const accuracyOk = (gate?.current_mastery ?? 0) >= threshold;
  const attemptsNeeded = Math.max(
    0,
    minAttempts - (gate?.current_attempts ?? 0)
  );

  return (
    <section
      className={`rounded-2xl border border-primary/15 bg-surface-container-lowest p-4 shadow-sm ${className}`}
    >
      <div className="flex items-center gap-2">
        <LockKeyhole className="h-4 w-4 text-primary" />
        <h3 className="text-sm font-bold text-on-surface">
          Lộ trình mở khóa Bloom
        </h3>
      </div>
      {newlyUnlocked.length === 0 && (placement || !gate || nextLevel) && (
        <p className="mt-1 text-[11px] leading-relaxed text-on-surface-variant">
          {placement
            ? "Bài khảo sát đầu vào mở đủ 6 mức để xếp hạng ban đầu. Từ đề thứ hai, hệ thống chỉ sinh câu trong các mức đã mở."
            : gate?.message ??
              "Ba mức nền tảng luôn mở; các mức cao hơn mở dần khi bạn đạt ngưỡng."}
        </p>
      )}

      {newlyUnlocked.length > 0 && (
        <div className="mt-2 flex items-start gap-2 rounded-xl bg-secondary-container/50 p-2.5 text-[11px] font-semibold text-on-secondary-container">
          <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-secondary" />
          <span>
            Đã mở khóa{" "}
            {newlyUnlocked
              .map((level) => BLOOM_META[level].label)
              .join(", ")}
            . Đề tiếp theo sẽ có câu ở mức này.
          </span>
        </div>
      )}

      <div
        className={`mt-3 ${compact ? "space-y-1.5" : "grid gap-2 sm:grid-cols-2"}`}
      >
        {BLOOM_ORDER.map((level) => {
          const meta = BLOOM_META[level];
          const isUnlocked = placement || meta.order <= unlockedOrder;
          const isCurrent = !placement && gate?.unlocked_level === level;
          const isNext = !placement && nextLevel === level;

          let status = "Đã khóa";
          if (isUnlocked) {
            status =
              placement || !isCurrent || !gate || !nextLevel
                ? "Đã mở"
                : `${gate.current_correct}/${gate.current_attempts} câu · ${percent(gate.current_mastery)}%`;
          } else if (isNext && gate) {
            status = `Cần ≥${percent(threshold)}% ở mức ${BLOOM_META[gate.unlocked_level].label}`;
          }

          return (
            <div
              key={level}
              className={`rounded-xl border px-2.5 py-2 ${
                isUnlocked
                  ? "border-primary/20 bg-primary-fixed/20"
                  : "border-outline-variant/30 bg-surface-container-low"
              }`}
            >
              <div className="flex items-center gap-2">
                <span
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${
                    isUnlocked
                      ? "bg-primary-fixed text-primary"
                      : "bg-surface-container-high text-outline"
                  }`}
                >
                  {meta.order}
                </span>
                <p
                  className={`min-w-0 flex-1 truncate text-xs font-bold ${
                    isUnlocked ? "text-on-surface" : "text-on-surface-variant"
                  }`}
                >
                  {meta.label}
                </p>
                {isUnlocked ? (
                  <Unlock className="h-3.5 w-3.5 shrink-0 text-secondary" />
                ) : (
                  <Lock className="h-3.5 w-3.5 shrink-0 text-outline" />
                )}
              </div>
              {!compact && (
                <p className="mt-0.5 line-clamp-2 text-[10px] leading-snug text-on-surface-variant">
                  {meta.description}
                </p>
              )}
              <p
                className={`mt-0.5 text-[10px] font-medium ${
                  isUnlocked ? "text-primary" : "text-outline"
                }`}
              >
                {status}
              </p>
            </div>
          );
        })}
      </div>

      {!placement && gate && nextLevel && (
        <div className="mt-3 rounded-xl bg-surface-container-low p-3">
          <div className="flex flex-wrap items-center justify-between gap-1 text-[11px]">
            <span className="font-semibold text-on-surface">
              Tiến độ mở {BLOOM_META[nextLevel].label}
            </span>
            <span className="text-on-surface-variant">
              {Math.min(gate.current_attempts, minAttempts)}/{minAttempts} câu ·{" "}
              {percent(gate.current_mastery)}%
            </span>
          </div>
          <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
            <div
              className={`h-full rounded-full transition-all ${
                accuracyOk ? "bg-secondary" : "bg-primary"
              }`}
              style={{ width: `${percent(gate.current_mastery)}%` }}
            />
          </div>
          <p className="mt-1 text-[10px] leading-relaxed text-on-surface-variant">
            {attemptsNeeded > 0
              ? `Cần thêm ${attemptsNeeded} câu ở mức ${
                  BLOOM_META[gate.unlocked_level].label
                } (tối thiểu ${minAttempts} câu), đồng thời giữ độ chính xác ≥${percent(
                  threshold
                )}%.`
              : accuracyOk
                ? `Điều kiện đã đạt. Làm đề mới để mở ${BLOOM_META[nextLevel].label}.`
                : `Cần nâng độ chính xác ở mức ${
                    BLOOM_META[gate.unlocked_level].label
                  } lên ≥${percent(threshold)}% (hiện ${percent(
                    gate.current_mastery
                  )}%).`}
          </p>
        </div>
      )}

      {!placement && gate && !nextLevel && (
        <p className="mt-2 flex items-center gap-1.5 text-[11px] font-semibold text-secondary">
          <CheckCircle2 className="h-3.5 w-3.5" />
          Toàn bộ 6 mức nhận thức đã mở.
        </p>
      )}
    </section>
  );
}
