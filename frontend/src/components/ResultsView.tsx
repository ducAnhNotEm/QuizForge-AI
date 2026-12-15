"use client";

import React from "react";
import {
  AlertCircle,
  BarChart3,
  BookOpen,
  Brain,
  CheckCircle2,
  Loader2,
  Lock,
  Play,
  Target,
  TrendingUp,
} from "lucide-react";
import {
  BLOOM_META,
  LEARNER_LEVEL_META,
  type CognitiveMastery,
  type Course,
  type DiagnosticResult,
  type LearnerLevel,
  type LearnerProfile,
  type TopicMastery,
} from "@/lib/types";
import { BloomGatePanel } from "@/components/BloomGatePanel";

interface ResultsViewProps {
  course: Course | null;
  profile: LearnerProfile | null;
  latestResult: DiagnosticResult | null;
  loading: boolean;
  startingExam: boolean;
  onStartExam: () => void;
  onOpenWorkspace: () => void;
  onOpenExam: () => void;
}

function percent(value: number): number {
  return Math.round(Math.max(0, Math.min(1, value)) * 100);
}

function LevelBadge({ level }: { level: LearnerLevel }) {
  const meta = LEARNER_LEVEL_META[level];
  return (
    <span
      className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-bold ${meta.badgeClass}`}
    >
      {meta.label}
    </span>
  );
}

function MasteryBar({ value, level }: { value: number; level: LearnerLevel }) {
  const meta = LEARNER_LEVEL_META[level];
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
      <div
        className={`h-full rounded-full transition-all ${meta.barClass}`}
        style={{ width: `${percent(value)}%` }}
      />
    </div>
  );
}

function CognitiveRow({
  item,
  locked = false,
}: {
  item: CognitiveMastery;
  locked?: boolean;
}) {
  const meta = BLOOM_META[item.bloom_level];
  return (
    <div
      className={`rounded-xl p-3 space-y-1.5 ${
        locked ? "bg-surface-container-low/60" : "bg-surface-container-low"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="flex items-center gap-2 font-bold text-on-surface">
          <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary-fixed text-[10px] font-bold text-primary">
            {meta.order}
          </span>
          {meta.label}
          {locked && <Lock className="h-3.5 w-3.5 text-outline" />}
        </span>
        <span className={locked ? "text-outline" : "text-on-surface-variant"}>
          {item.attempts > 0
            ? `${percent(item.mastery)}% · ${item.correct}/${item.attempts} câu`
            : "Chưa kiểm tra"}
        </span>
      </div>
      <MasteryBar
        value={item.attempts > 0 ? item.mastery : 0}
        level={item.level}
      />
    </div>
  );
}

function TopicRow({ topic }: { topic: TopicMastery }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-3 text-xs">
        <span className="truncate font-semibold text-on-surface">
          {topic.name}
        </span>
        <span className="shrink-0 text-on-surface-variant">
          {topic.attempts > 0
            ? `${percent(topic.mastery)}% · ${topic.correct}/${topic.attempts} câu`
            : "Chưa kiểm tra"}
        </span>
      </div>
      <MasteryBar
        value={topic.attempts > 0 ? topic.mastery : 0}
        level={topic.level}
      />
    </div>
  );
}

export function ResultsView({
  course,
  profile,
  latestResult,
  loading,
  startingExam,
  onStartExam,
  onOpenWorkspace,
  onOpenExam,
}: ResultsViewProps) {
  if (!course) {
    return (
      <div className="mx-auto max-w-2xl rounded-2xl bg-surface-container-lowest p-8 text-center shadow-sm">
        <BarChart3 className="mx-auto h-10 w-10 text-primary" />
        <h1 className="mt-3 font-headline text-xl font-bold">
          Chọn học phần để xem kết quả
        </h1>
        <p className="mt-1 text-sm text-on-surface-variant">
          Mỗi học phần có hồ sơ nhận thức riêng.
        </p>
      </div>
    );
  }

  const cognitive =
    profile?.cognitive && profile.cognitive.length > 0
      ? profile.cognitive
      : latestResult?.cognitive ?? [];
  const reached = profile?.cognitive_level ?? latestResult?.cognitive_level ?? null;
  const assessed = Boolean(profile?.assessed || latestResult);
  const gate = profile?.bloom_gate ?? latestResult?.bloom_gate ?? null;
  const unlockedOrder = gate
    ? BLOOM_META[gate.unlocked_level].order
    : BLOOM_META.apply.order;

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="font-headline text-2xl font-bold tracking-tight text-on-surface">
            Kết quả học tập
          </h1>
          <p className="mt-0.5 text-sm text-on-surface-variant">
            {course.name} · đánh giá theo mức nhận thức và chủ đề.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onStartExam}
            disabled={startingExam}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-on-primary shadow-sm transition-colors hover:bg-primary-container disabled:cursor-wait disabled:opacity-60"
          >
            {startingExam ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            <span>{startingExam ? "Đang tạo đề..." : "Tạo đề mới"}</span>
          </button>
          <button
            type="button"
            onClick={onOpenWorkspace}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-surface-container-high px-4 py-2 text-sm font-semibold text-primary transition-colors hover:bg-primary-fixed"
          >
            <BookOpen className="h-4 w-4" />
            <span>Tài liệu</span>
          </button>
        </div>
      </div>

      {loading && !profile ? (
        <div className="flex items-center gap-2 rounded-2xl bg-surface-container-lowest p-5 text-sm text-on-surface-variant shadow-sm">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>Đang tải kết quả...</span>
        </div>
      ) : !assessed ? (
        <div className="rounded-2xl border border-dashed border-outline-variant/60 bg-surface-container-low/40 p-8 text-center space-y-3">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-primary-fixed text-primary">
            <Target className="h-6 w-6" />
          </div>
          <div>
            <p className="text-sm font-bold text-on-surface">
              Chưa có dữ liệu nhận thức
            </p>
            <p className="mx-auto mt-1 max-w-md text-xs text-on-surface-variant">
              Làm bài kiểm tra đầu tiên để xem mức nhận thức đạt được ở từng
              tầng: Nhận biết, Thông hiểu, Vận dụng, Phân tích, Đánh giá, Sáng
              tạo.
            </p>
          </div>
          <button
            type="button"
            onClick={onStartExam}
            disabled={startingExam}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-xs font-bold text-on-primary shadow-sm transition-colors hover:bg-primary-container disabled:opacity-60"
          >
            {startingExam ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            <span>{startingExam ? "Đang sinh đề..." : "Bắt đầu bài kiểm tra"}</span>
          </button>
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                Mastery tổng thể
              </p>
              <p className="mt-1 text-2xl font-bold text-primary">
                {percent(profile?.overall_mastery ?? 0)}%
              </p>
            </div>
            <div className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                Mức nhận thức đạt được
              </p>
              <p className="mt-1 text-lg font-bold text-secondary">
                {reached ? BLOOM_META[reached].label : "Chưa đủ dữ liệu"}
              </p>
              <p className="mt-0.5 text-[11px] text-on-surface-variant">
                Đã mở tới{" "}
                {gate ? BLOOM_META[gate.unlocked_level].label : "Vận dụng"}
              </p>
            </div>
            <div className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                Số câu đã làm
              </p>
              <p className="mt-1 text-2xl font-bold text-on-surface">
                {profile?.answered ?? latestResult?.answered ?? 0}
              </p>
            </div>
            <div className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Xếp loại
                </p>
                <TrendingUp className="h-4 w-4 text-secondary" />
              </div>
              <div className="mt-1">
                <LevelBadge level={profile?.level ?? latestResult?.level ?? "unknown"} />
              </div>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-5">
            <section className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm lg:col-span-3">
              <div className="flex items-center gap-2">
                <Brain className="h-5 w-5 text-primary" />
                <h2 className="font-headline text-lg font-bold">
                  Đánh giá 6 mức nhận thức
                </h2>
              </div>
              <p className="mt-0.5 text-xs text-on-surface-variant">
                Mỗi tầng cho biết bạn đã trả lời đúng bao nhiêu câu ở mức đó.
                Mức đạt được chỉ tính tầng có tối thiểu 2 câu trả lời.
              </p>
              <div className="mt-4 space-y-2">
                {cognitive.length === 0 ? (
                  <p className="rounded-xl bg-surface-container-low p-3 text-xs text-on-surface-variant">
                    Chưa đủ dữ liệu. Hãy làm một đề mới.
                  </p>
                ) : (
                  cognitive.map((item) => (
                    <CognitiveRow
                      key={item.bloom_level}
                      item={item}
                      locked={
                        BLOOM_META[item.bloom_level].order > unlockedOrder
                      }
                    />
                  ))
                )}
              </div>
            </section>

            <aside className="space-y-4 lg:col-span-2">
              {profile?.weakest_topic && (
                <section className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                    Chủ đề yếu nhất
                  </p>
                  <p className="mt-1 text-sm font-bold text-on-surface">
                    {profile.weakest_topic.name}
                  </p>
                  <p className="mt-1 text-xs text-on-surface-variant">
                    Đúng {profile.weakest_topic.correct}/
                    {profile.weakest_topic.attempts} câu ·{" "}
                    {percent(profile.weakest_topic.mastery)}% mastery
                  </p>
                </section>
              )}

              <BloomGatePanel gate={gate} compact />

              <section className="rounded-2xl border border-primary/20 bg-gradient-to-br from-primary-fixed/40 to-surface-container-lowest p-4 shadow-sm">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-primary" />
                  <h3 className="text-sm font-bold">Gợi ý tiếp theo</h3>
                </div>
                <p className="mt-2 text-sm font-bold text-on-surface">
                  {profile?.recommendation.title ??
                    latestResult?.recommendation.title ??
                    "Làm bài kiểm tra mới"}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-on-surface-variant">
                  {profile?.recommendation.reason ??
                    latestResult?.recommendation.reason ??
                    "Làm đề mới để cập nhật mức nhận thức."}
                </p>
                <button
                  type="button"
                  onClick={onStartExam}
                  disabled={startingExam}
                  className="mt-3 inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2 text-xs font-bold text-on-primary shadow-sm transition-colors hover:bg-primary-container disabled:opacity-60"
                >
                  <Play className="h-3.5 w-3.5" />
                  <span>Làm đề mới</span>
                </button>
                <button
                  type="button"
                  onClick={onOpenExam}
                  className="mt-2 inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-surface-container-high px-4 py-2 text-xs font-semibold text-on-surface-variant transition-colors hover:bg-surface-container-highest"
                >
                  <Target className="h-3.5 w-3.5" />
                  <span>Mở bài kiểm tra</span>
                </button>
              </section>

              {latestResult && (
                <section className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                    Đề gần nhất
                  </p>
                  <p className="mt-1 text-sm font-bold text-on-surface">
                    Đúng {latestResult.correct}/{latestResult.answered} câu
                  </p>
                  <p className="mt-0.5 text-xs text-on-surface-variant">
                    Độ tin cậy {percent(latestResult.confidence)}% ·{" "}
                    {new Date(latestResult.completed_at).toLocaleDateString("vi-VN")}
                  </p>
                </section>
              )}
            </aside>
          </div>

          {profile && profile.topics.length > 0 && (
            <section className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm">
              <div className="flex items-center gap-2">
                <BarChart3 className="h-5 w-5 text-primary" />
                <h2 className="font-headline text-lg font-bold">Theo chủ đề</h2>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                {profile.topics.map((topic) => (
                  <TopicRow key={topic.topic_id} topic={topic} />
                ))}
              </div>
            </section>
          )}
        </>
      )}

      {!profile && latestResult && (
        <div className="flex items-start gap-2 rounded-xl bg-tertiary-fixed/40 p-3 text-xs text-on-tertiary-fixed">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            Đã có kết quả đề vừa làm. Hồ sơ tổng hợp sẽ cập nhật sau khi tải lại
            trang.
          </span>
        </div>
      )}
    </div>
  );
}
