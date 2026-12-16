"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  Award,
  BarChart3,
  BookOpen,
  Brain,
  CheckCircle2,
  Layers,
  Lightbulb,
  Loader2,
  Lock,
  Play,
  RefreshCw,
  Target,
  XCircle,
} from "lucide-react";
import type { QuizForgeApiError } from "@/lib/api";
import { bloomShortfalls, plannedQuestionShortfall } from "@/lib/exam-coverage";
import {
  BLOOM_META,
  DIFFICULTY_META,
  LEARNER_LEVEL_META,
  type BloomAccess,
  type BloomLevel,
  type CognitiveMastery,
  type Course,
  type DiagnosticFeedback,
  type DiagnosticSession,
  type ExamBlueprintItem,
  type ExamCoverage,
  type LearnerProfile,
  type LearnerLevel,
  type OptionId,
  type TopicMastery,
} from "@/lib/types";
import { BloomGatePanel } from "@/components/BloomGatePanel";

interface ExamViewProps {
  course: Course | null;
  profile: LearnerProfile | null;
  session: DiagnosticSession | null;
  coverage: ExamCoverage | null;
  blueprint: ExamBlueprintItem[];
  access: BloomAccess | null;
  starting: boolean;
  submitting: boolean;
  profileLoading: boolean;
  error: QuizForgeApiError | null;
  onStart: () => void;
  onAnswer: (questionId: string, optionId: OptionId | null) => Promise<void>;
  onOpenWorkspace: () => void;
  onOpenResults: () => void;
}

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
      className={`space-y-1.5 rounded-xl p-3 ${
        locked ? "bg-surface-container-low/60" : "bg-surface-container-low"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="flex items-center gap-2 font-bold text-on-surface">
          <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary-fixed text-[10px] font-bold text-primary">
            {meta.order}
          </span>
          {item.name}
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

function CognitiveLadder({
  current,
  blueprint,
  unlockedLevel,
  placement,
}: {
  current: BloomLevel | null;
  blueprint: ExamBlueprintItem[];
  unlockedLevel: BloomLevel | null;
  placement: boolean;
}) {
  const counts = new Map<BloomLevel, number>();
  for (const item of blueprint) {
    counts.set(item.bloom_level, (counts.get(item.bloom_level) || 0) + item.count);
  }
  const currentOrder = current ? BLOOM_META[current].order : null;
  const unlockedOrder = placement
    ? BLOOM_ORDER.length
    : unlockedLevel
      ? BLOOM_META[unlockedLevel].order
      : BLOOM_META.apply.order;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
      {BLOOM_ORDER.map((level) => {
        const meta = BLOOM_META[level];
        const isLocked = meta.order > unlockedOrder;
        const isCurrent = !isLocked && current === level;
        const isPassed =
          !isLocked && currentOrder !== null && meta.order < currentOrder;
        return (
          <div
            key={level}
            className={`rounded-xl border px-2.5 py-2 text-[11px] font-semibold transition-colors ${
              isLocked
                ? "border-dashed border-outline-variant/40 bg-surface-container-low/50 text-outline"
                : isCurrent
                  ? "border-primary bg-primary-fixed/60 text-primary"
                  : isPassed
                    ? "border-secondary/30 bg-secondary-container/20 text-on-secondary-container"
                    : "border-outline-variant/30 bg-surface-container-low text-on-surface-variant"
            }`}
          >
            <div className="flex items-center justify-between gap-1">
              <span>
                {meta.order}. {meta.label}
              </span>
              {isLocked ? (
                <Lock className="h-3.5 w-3.5 shrink-0" />
              ) : isCurrent ? (
                <Target className="h-3.5 w-3.5 shrink-0" />
              ) : isPassed ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              ) : null}
            </div>
            <p className="mt-0.5 text-[10px] font-medium text-outline">
              {isLocked
                ? "Đã khóa"
                : counts.get(level)
                  ? `${counts.get(level)} câu`
                  : "—"}
            </p>
          </div>
        );
      })}
    </div>
  );
}

export function ExamView({
  course,
  profile,
  session,
  coverage,
  blueprint,
  access,
  starting,
  submitting,
  profileLoading,
  error,
  onStart,
  onAnswer,
  onOpenWorkspace,
  onOpenResults,
}: ExamViewProps) {
  const [selected, setSelected] = useState<OptionId | null>(null);
  const [dismissedFeedback, setDismissedFeedback] = useState<string | null>(null);

  const sessionId = session?.session_id ?? null;
  const gate = access?.gate ?? profile?.bloom_gate ?? null;
  const placement =
    access?.placement ?? (!profile || profile.sessions === 0);
  const unlockedOrder = placement
    ? BLOOM_ORDER.length
    : gate
      ? BLOOM_META[gate.unlocked_level].order
      : BLOOM_META.apply.order;

  useEffect(() => {
    setSelected(null);
    setDismissedFeedback(null);
  }, [sessionId]);

  const feedback: DiagnosticFeedback | null = session?.feedback ?? null;
  const showFeedback = Boolean(
    feedback && dismissedFeedback !== feedback.question_id
  );
  const question = session?.question ?? null;
  const result = session?.result ?? null;
  const started = Boolean(session && session.status === "in_progress");

  const progressPct = useMemo(() => {
    if (!session) return 0;
    return Math.round(
      (session.progress.answered / Math.max(1, session.progress.total_planned)) *
        100
    );
  }, [session]);

  const submitAnswer = (optionId: OptionId | null) => {
    if (!question || submitting) return;
    setSelected(optionId);
    void onAnswer(question.id, optionId);
  };

  const continueAfterFeedback = () => {
    if (!feedback) return;
    setDismissedFeedback(feedback.question_id);
    setSelected(null);
  };

  if (!course) {
    return (
      <div className="mx-auto max-w-2xl rounded-2xl bg-surface-container-lowest p-8 text-center shadow-sm">
        <Target className="mx-auto h-10 w-10 text-primary" />
        <h1 className="mt-3 font-headline text-xl font-bold">
          Chọn hoặc tạo học phần trước
        </h1>
        <p className="mt-1 text-sm text-on-surface-variant">
          Bài kiểm tra gắn với một học phần cụ thể để kết quả nhận thức không bị
          trộn lẫn nội dung.
        </p>
      </div>
    );
  }

  const header = (
    <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="font-headline text-2xl font-bold tracking-tight text-on-surface">
            Bài kiểm tra nhận thức
          </h1>
          <span className="inline-flex items-center gap-1 rounded-full bg-primary-fixed px-2.5 py-0.5 text-xs font-semibold text-primary">
            <Target className="h-3.5 w-3.5" />
            Dễ → Khó
          </span>
        </div>
        <p className="mt-0.5 text-sm text-on-surface-variant">
          {course.name} ·{" "}
          {placement
            ? "đề khảo sát đầu vào mở đủ 6 mức nhận thức."
            : `đề chỉ sinh câu trong ${unlockedOrder}/6 mức đã mở khóa.`}
        </p>
      </div>
      {profile?.assessed && !started && (
        <button
          type="button"
          onClick={onOpenResults}
          className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-surface-container-low px-3 py-2 text-xs font-semibold text-primary hover:bg-primary-fixed"
        >
          <BarChart3 className="h-4 w-4" />
          <span>Kết quả học tập</span>
        </button>
      )}
    </div>
  );

  const errorBanner = error && (
    <div className="flex items-start gap-2.5 rounded-xl bg-error-container p-3.5 text-xs text-on-error-container">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-error" />
      <div>
        <p className="font-bold">
          [{error.code}] {error.message}
        </p>
        <p className="mt-0.5">{error.hint}</p>
      </div>
    </div>
  );

  // 1. Post-answer feedback (also shown after the final question).
  if (feedback && showFeedback) {
    const correctOptionText =
      feedback.correct_option_text ??
      question?.options.find((option) => option.id === feedback.correct_option_id)
        ?.text ??
      "";
    return (
      <div className="mx-auto max-w-3xl space-y-5">
        {header}
        {errorBanner}
        <div
          className={`rounded-2xl border p-5 shadow-sm sm:p-6 ${
            feedback.is_correct
              ? "border-secondary/30 bg-secondary-container/30"
              : "border-error/25 bg-error-container/40"
          }`}
        >
          <div className="flex items-start gap-3">
            {feedback.is_correct ? (
              <CheckCircle2 className="mt-0.5 h-6 w-6 shrink-0 text-secondary" />
            ) : (
              <XCircle className="mt-0.5 h-6 w-6 shrink-0 text-error" />
            )}
            <div className="min-w-0 flex-1">
              <p className="text-base font-bold text-on-surface">
                {feedback.is_correct ? "Chính xác!" : "Chưa đúng"}
              </p>
              <p className="mt-0.5 text-xs text-on-surface-variant">
                {BLOOM_META[feedback.bloom_level].label} ·{" "}
                {DIFFICULTY_META[feedback.difficulty].label} ·{" "}
                {feedback.topic_name}
              </p>
            </div>
            {feedback.selected_option_id && !feedback.is_correct && (
              <span className="rounded-full bg-surface-container-lowest px-2.5 py-1 text-[11px] font-semibold text-on-surface-variant">
                Bạn chọn {feedback.selected_option_id}
              </span>
            )}
          </div>

          <div className="mt-4 rounded-xl bg-surface-container-lowest/80 p-4 space-y-3">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                Đáp án đúng
              </p>
              <p className="mt-1 text-sm font-semibold text-on-surface">
                {feedback.correct_option_id}.
                {correctOptionText ? ` ${correctOptionText}` : ""}
              </p>
            </div>
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                Giải thích
              </p>
              <p className="mt-1 text-sm leading-relaxed text-on-surface-variant">
                {feedback.explanation}
              </p>
            </div>
            {feedback.evidence_quote && (
              <blockquote className="border-l-2 border-primary/40 pl-3 text-xs italic text-on-surface-variant">
                “{feedback.evidence_quote}”
              </blockquote>
            )}
          </div>

          <button
            type="button"
            onClick={continueAfterFeedback}
            className="mt-4 inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-sm font-bold text-on-primary shadow-sm transition-colors hover:bg-primary-container sm:w-auto"
          >
            <span>{session?.result ? "Xem kết quả nhận thức" : "Câu tiếp theo"}</span>
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    );
  }

  // 2. Completed session result.
  if (result) {
    const meta = LEARNER_LEVEL_META[result.level];
    const cognitive = result.cognitive ?? [];
    const reached = result.cognitive_level;
    const resultGate = result.bloom_gate ?? gate;
    const resultUnlockedOrder = resultGate
      ? BLOOM_META[resultGate.unlocked_level].order
      : BLOOM_ORDER.length;
    const questionShortfall = plannedQuestionShortfall(coverage);
    const tierGaps = bloomShortfalls(blueprint, cognitive);
    return (
      <div className="mx-auto max-w-5xl space-y-5">
        {header}
        {errorBanner}
        <div className="grid gap-4 lg:grid-cols-5">
          <section className="space-y-4 lg:col-span-3">
            <div className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <Award className="h-5 w-5 text-primary" />
                  <h2 className="font-headline text-lg font-bold">
                    Kết quả bài kiểm tra
                  </h2>
                </div>
                <LevelBadge level={result.level} />
              </div>
              <p className="mt-1 text-xs text-on-surface-variant">
                {meta.description}
              </p>

              <div className="mt-5 grid grid-cols-3 gap-3 text-center">
                <div className="rounded-xl bg-surface-container-low p-3">
                  <p className="text-2xl font-bold text-primary">
                    {result.correct}/{result.answered}
                  </p>
                  <p className="text-[11px] text-on-surface-variant">câu đúng</p>
                </div>
                <div className="rounded-xl bg-surface-container-low p-3">
                  <p className="text-2xl font-bold text-secondary">
                    {percent(result.ability)}%
                  </p>
                  <p className="text-[11px] text-on-surface-variant">năng lực</p>
                </div>
                <div className="rounded-xl bg-surface-container-low p-3">
                  <p className="text-2xl font-bold text-tertiary">
                    {percent(result.confidence)}%
                  </p>
                  <p className="text-[11px] text-on-surface-variant">
                    độ tin cậy
                  </p>
                </div>
              </div>

              <div className="mt-5 rounded-xl border border-primary/20 bg-primary-fixed/20 p-4">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Mức nhận thức đạt được
                </p>
                <p className="mt-1 text-lg font-bold text-primary">
                  {reached ? BLOOM_META[reached].label : "Chưa đủ dữ liệu"}
                </p>
                <p className="mt-0.5 text-xs text-on-surface-variant">
                  {reached
                    ? BLOOM_META[reached].description
                    : "Hãy làm thêm đề để xác định mức nhận thức cao nhất."}
                </p>
                <p className="mt-1 text-[11px] text-outline">
                  Chỉ tính tầng có tối thiểu 2 câu trả lời.
                </p>
              </div>
            </div>

            <div className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm">
              <div className="flex items-center gap-2">
                <Brain className="h-5 w-5 text-primary" />
                <h3 className="text-sm font-bold">Đánh giá theo 6 mức nhận thức</h3>
              </div>
              <div className="mt-3 space-y-2">
                {cognitive.length === 0 ? (
                  <p className="rounded-xl bg-surface-container-low p-3 text-xs text-on-surface-variant">
                    Chưa đủ câu trả lời để tách theo mức nhận thức.
                  </p>
                ) : (
                  cognitive.map((item) => (
                    <CognitiveRow
                      key={item.bloom_level}
                      item={item}
                      locked={
                        BLOOM_META[item.bloom_level].order >
                        resultUnlockedOrder
                      }
                    />
                  ))
                )}
              </div>
            </div>
          </section>

          <aside className="space-y-4 lg:col-span-2">
            <section className="rounded-2xl border border-primary/20 bg-gradient-to-br from-primary-fixed/40 to-surface-container-lowest p-5 shadow-sm">
              <div className="flex items-center gap-2">
                <Lightbulb className="h-5 w-5 text-primary" />
                <h2 className="text-sm font-bold">Việc cần làm tiếp theo</h2>
              </div>
              <p className="mt-3 text-base font-bold text-on-surface">
                {result.recommendation.title}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-on-surface-variant">
                {result.recommendation.reason}
              </p>
              <button
                type="button"
                onClick={onStart}
                disabled={starting}
                className="mt-4 inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-xs font-bold text-on-primary shadow-sm transition-colors hover:bg-primary-container disabled:opacity-50"
              >
                {starting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                <span>{starting ? "Đang tạo đề mới..." : "Làm đề mới"}</span>
              </button>
              <button
                type="button"
                onClick={onOpenResults}
                className="mt-2 inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-surface-container-high px-4 py-2 text-xs font-semibold text-on-surface-variant transition-colors hover:bg-surface-container-highest"
              >
                <BarChart3 className="h-3.5 w-3.5" />
                <span>Xem kết quả học tập</span>
              </button>
            </section>

            <BloomGatePanel gate={resultGate} compact />

            {result.weakest_topic && (
              <section className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Chủ đề yếu nhất
                </p>
                <p className="mt-1 text-sm font-bold text-on-surface">
                  {result.weakest_topic.name}
                </p>
                <p className="mt-1 text-xs text-on-surface-variant">
                  Đúng {result.weakest_topic.correct}/
                  {result.weakest_topic.attempts} câu ·{" "}
                  {percent(result.weakest_topic.mastery)}% mastery
                </p>
              </section>
            )}

            {coverage && (
              <section className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm text-xs text-on-surface-variant">
                <p className="font-bold text-on-surface">Độ phủ của đề</p>
                <p className="mt-1">
                  {coverage.questions_total} câu · {coverage.chunks_used}/
                  {coverage.chunks_total} đoạn tài liệu · {coverage.documents} tài
                  liệu
                </p>
                {coverage.chunks_sampled < coverage.chunks_total && (
                  <p className="mt-0.5">
                    Đề giới hạn số câu nên chỉ lấy mẫu{" "}
                    {coverage.chunks_sampled}/{coverage.chunks_total} đoạn.
                  </p>
                )}
                {questionShortfall > 0 ? (
                  <p className="mt-1 rounded-lg bg-tertiary-fixed/40 px-2 py-1 font-semibold text-on-tertiary-fixed-variant">
                    Thiếu {questionShortfall}/{coverage.questions_planned} câu
                    so với kế hoạch; đề vẫn dùng được với các câu đã bù.
                  </p>
                ) : tierGaps.length > 0 ? (
                  <p className="mt-1 rounded-lg bg-tertiary-fixed/40 px-2 py-1 font-semibold text-on-tertiary-fixed-variant">
                    Đủ {coverage.questions_planned} câu nhưng thiếu ở một số mức
                    nhận thức.
                  </p>
                ) : (
                  <p className="mt-0.5 font-semibold text-secondary">
                    Đủ {coverage.questions_planned} câu theo kế hoạch.
                  </p>
                )}
                {tierGaps.length > 0 && (
                  <p className="mt-0.5">
                    Mức thiếu câu:{" "}
                    {tierGaps
                      .map(
                        (gap) =>
                          `${BLOOM_META[gap.bloom_level].label} ${gap.actual}/${gap.planned}`
                      )
                      .join(" · ")}
                    .
                  </p>
                )}
                {coverage.rejected > 0 && (
                  <p className="mt-0.5">
                    {coverage.rejected} câu bị Quality Gate loại
                    {coverage.failed_batches > 0
                      ? ` · ${coverage.failed_batches} lượt sinh lỗi.`
                      : "."}
                  </p>
                )}
                {(coverage.questions_reused > 0 ||
                  coverage.questions_fallback > 0) && (
                  <p className="mt-0.5">
                    {coverage.questions_generated} câu mới
                    {coverage.questions_reused > 0
                      ? ` · ${coverage.questions_reused} câu tái sử dụng từ kho`
                      : ""}
                    {coverage.questions_fallback > 0
                      ? ` · ${coverage.questions_fallback} câu bù phủ`
                      : ""}
                  </p>
                )}
              </section>
            )}
          </aside>
        </div>
      </div>
    );
  }

  // 3. Active question.
  if (question) {
    return (
      <div className="mx-auto max-w-3xl space-y-5">
        {header}
        {errorBanner}
        <div className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm sm:p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold text-primary">
              Câu {session ? session.progress.answered + 1 : 1}/
              {session?.progress.total_planned ?? "?"}
            </span>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-primary-fixed px-2.5 py-0.5 text-[11px] font-bold text-primary">
                {BLOOM_META[question.bloom_level].label}
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  DIFFICULTY_META[question.difficulty].badgeClass
                }`}
              >
                {DIFFICULTY_META[question.difficulty].label}
              </span>
            </div>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
            <div
              className="h-full rounded-full bg-primary transition-all"
              style={{ width: `${progressPct}%` }}
            />
          </div>

          <CognitiveLadder
            current={question.bloom_level}
            blueprint={blueprint}
            unlockedLevel={gate?.unlocked_level ?? null}
            placement={placement}
          />

          <p className="text-base font-bold leading-relaxed text-on-surface sm:text-lg">
            {question.question}
          </p>

          <div className="space-y-2">
            {question.options.map((option) => {
              const isSelected = selected === option.id;
              return (
                <button
                  key={option.id}
                  type="button"
                  disabled={submitting}
                  onClick={() => submitAnswer(option.id)}
                  className={`flex w-full cursor-pointer items-start gap-3 rounded-xl border px-4 py-3 text-left text-sm transition-all disabled:cursor-wait disabled:opacity-60 ${
                    isSelected
                      ? "border-primary bg-primary-fixed/50 ring-2 ring-primary/30"
                      : "border-outline-variant/40 bg-surface-container-low/60 hover:border-primary/50 hover:bg-surface-container"
                  }`}
                >
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-surface-container-lowest text-xs font-bold text-primary">
                    {option.id}
                  </span>
                  <span className="pt-0.5 font-medium text-on-surface">
                    {option.text}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-col items-center justify-between gap-2 border-t border-outline-variant/25 pt-3 sm:flex-row">
            <p className="text-[11px] text-outline">
              Đề đi theo thứ tự 6 mức nhận thức, từ Nhớ đến Sáng tạo.
            </p>
            <button
              type="button"
              disabled={submitting}
              onClick={() => submitAnswer(null)}
              className="cursor-pointer text-xs font-semibold text-on-surface-variant underline-offset-2 hover:text-error hover:underline disabled:opacity-50"
            >
              Tôi không biết (tính là sai)
            </button>
          </div>

          {submitting && (
            <div className="flex items-center justify-center gap-2 rounded-xl bg-primary-fixed/30 py-2 text-xs font-semibold text-primary">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Đang chấm và cập nhật hồ sơ nhận thức...</span>
            </div>
          )}
        </div>
      </div>
    );
  }

  // 4. Intro / existing profile.
  return (
    <div className="mx-auto max-w-4xl space-y-5">
      {header}
      {errorBanner}

      <div className="grid gap-4 lg:grid-cols-5">
        <section className="space-y-4 rounded-2xl bg-surface-container-lowest p-5 shadow-sm lg:col-span-3">
          <div className="flex items-center gap-2">
            <Brain className="h-5 w-5 text-primary" />
            <h2 className="font-headline text-lg font-bold">
              {profile?.assessed ? "Hồ sơ nhận thức hiện tại" : "Đề kiểm tra hoạt động thế nào?"}
            </h2>
          </div>

          {profileLoading && !profile ? (
            <div className="flex items-center gap-2 rounded-xl bg-surface-container-low p-4 text-xs text-on-surface-variant">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Đang tải hồ sơ nhận thức...</span>
            </div>
          ) : profile?.assessed ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-surface-container-low p-4">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                    Mức tổng thể
                  </p>
                  <p className="mt-0.5 text-lg font-bold">
                    {percent(profile.overall_mastery)}% mastery
                  </p>
                  <p className="mt-0.5 text-[11px] text-on-surface-variant">
                    {profile.sessions} đề · {profile.answered} câu đã làm
                  </p>
                </div>
                <div className="space-y-1 text-right">
                  <LevelBadge level={profile.level} />
                  <p className="text-[11px] text-on-surface-variant">
                    Độ tin cậy {percent(profile.confidence)}%
                  </p>
                </div>
              </div>

              {profile.cognitive.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center gap-2">
                    <Brain className="h-4 w-4 text-primary" />
                    <h3 className="text-sm font-bold">Theo mức nhận thức</h3>
                  </div>
                  {profile.cognitive.map((item) => (
                    <CognitiveRow
                      key={item.bloom_level}
                      item={item}
                      locked={
                        !placement &&
                        BLOOM_META[item.bloom_level].order > unlockedOrder
                      }
                    />
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="space-y-3 text-sm text-on-surface-variant">
              <p>
                Một đề duy nhất đi từ câu dễ đến câu khó và trải đều trên tài liệu
                đã tải lên. Kết quả cho biết bạn đang đạt tới mức nhận thức nào.
              </p>
              <ul className="space-y-2 text-xs">
                <li className="flex items-start gap-2 rounded-xl bg-surface-container-low p-3">
                  <Layers className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                  <span>
                    Bài đầu tiên khảo sát đủ 6 mức để xếp hạng ban đầu; từ đề
                    thứ hai chỉ sinh câu trong các mức đã mở.
                  </span>
                </li>
                <li className="flex items-start gap-2 rounded-xl bg-surface-container-low p-3">
                  <Target className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />
                  <span>
                    Số câu co giãn theo lượng tài liệu (10–50 câu), không còn
                    giới hạn 6–8 câu.
                  </span>
                </li>
                <li className="flex items-start gap-2 rounded-xl bg-surface-container-low p-3">
                  <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-tertiary" />
                  <span>
                    Mức tiếp theo mở khi bạn đạt ≥60% ở mức hiện tại với tối
                    thiểu 3 câu trả lời; mức đã mở không bị khóa lại.
                  </span>
                </li>
              </ul>
            </div>
          )}

          <BloomGatePanel gate={gate} placement={placement} />

          <button
            type="button"
            onClick={onStart}
            disabled={starting}
            className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-primary px-4 py-3 text-sm font-bold text-on-primary shadow-sm transition-colors hover:bg-primary-container disabled:cursor-wait disabled:opacity-50"
          >
            {starting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            <span>
              {starting
                ? "Đang lấy mẫu tài liệu & sinh đề..."
                : placement
                  ? "Bắt đầu bài khảo sát"
                  : "Tạo đề kiểm tra mới"}
            </span>
          </button>

          {starting && (
            <p className="text-center text-[11px] text-on-surface-variant">
              Đề dài cần vài lượt gọi mô hình (tối đa 10 câu/lượt), thường mất
              30–180 giây tùy độ dài tài liệu.
            </p>
          )}
        </section>

        <aside className="space-y-4 lg:col-span-2">
          <section className="rounded-2xl border border-primary/20 bg-gradient-to-br from-primary-fixed/40 to-surface-container-lowest p-5 shadow-sm">
            <div className="flex items-center gap-2">
              <Target className="h-5 w-5 text-primary" />
              <h2 className="text-sm font-bold">Đề có gì khác?</h2>
            </div>
            <ul className="mt-3 space-y-2 text-xs leading-relaxed text-on-surface-variant">
              <li className="flex gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-secondary" />
                Không mặc định toàn câu trung bình.
              </li>
              <li className="flex gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-secondary" />
                Mỗi vùng tài liệu đều có câu hỏi đại diện.
              </li>
              <li className="flex gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-secondary" />
                Kết quả tách riêng 6 mức nhận thức.
              </li>
              <li className="flex gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-secondary" />
                Không sinh câu vượt mức nhận thức đã mở khóa.
              </li>
            </ul>
          </section>

          <button
            type="button"
            onClick={onOpenWorkspace}
            className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-surface-container-low px-4 py-2.5 text-xs font-semibold text-primary hover:bg-primary-fixed"
          >
            <BookOpen className="h-3.5 w-3.5" />
            <span>Quay lại tài liệu</span>
          </button>
        </aside>
      </div>
    </div>
  );
}
