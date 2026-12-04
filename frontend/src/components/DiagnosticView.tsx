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
  Lightbulb,
  Loader2,
  Play,
  RefreshCw,
  Sparkles,
  Target,
  TrendingUp,
  XCircle,
} from "lucide-react";
import type { QuizForgeApiError } from "@/lib/api";
import {
  BLOOM_META,
  DIFFICULTY_META,
  LEARNER_LEVEL_META,
  type Course,
  type DiagnosticFeedback,
  type DiagnosticSession,
  type LearnerProfile,
  type LearnerLevel,
  type OptionId,
  type Recommendation,
  type TopicMastery,
} from "@/lib/types";

interface DiagnosticViewProps {
  course: Course | null;
  profile: LearnerProfile | null;
  session: DiagnosticSession | null;
  availableQuestions: number;
  starting: boolean;
  submitting: boolean;
  profileLoading: boolean;
  error: QuizForgeApiError | null;
  onStart: () => void;
  onAnswer: (questionId: string, optionId: OptionId | null) => Promise<void>;
  onPracticeRecommendation: (recommendation: Recommendation) => void;
  onOpenWorkspace: () => void;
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

function MasteryBar({
  value,
  level,
}: {
  value: number;
  level: LearnerLevel;
}) {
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
      <MasteryBar value={topic.attempts > 0 ? topic.mastery : 0} level={topic.level} />
    </div>
  );
}

export function DiagnosticView({
  course,
  profile,
  session,
  availableQuestions,
  starting,
  submitting,
  profileLoading,
  error,
  onStart,
  onAnswer,
  onPracticeRecommendation,
  onOpenWorkspace,
}: DiagnosticViewProps) {
  const [selected, setSelected] = useState<OptionId | null>(null);
  const [dismissedFeedback, setDismissedFeedback] = useState<string | null>(null);

  const sessionId = session?.session_id ?? null;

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
  const profileRecommendation = profile?.recommendation ?? null;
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
          Bài kiểm tra đầu vào gắn với một học phần cụ thể để hồ sơ năng lực
          không trộn lẫn nội dung.
        </p>
      </div>
    );
  }

  const header = (
    <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="font-headline text-2xl font-bold tracking-tight text-on-surface">
            Kiểm tra đầu vào thích ứng
          </h1>
          <span className="inline-flex items-center gap-1 rounded-full bg-primary-fixed px-2.5 py-0.5 text-xs font-semibold text-primary">
            <Target className="h-3.5 w-3.5" />
            Adaptive
          </span>
        </div>
        <p className="mt-0.5 text-sm text-on-surface-variant">
          {course.name} · khoảng 8 câu, độ khó tự điều chỉnh theo câu trả lời.
        </p>
      </div>
      {profile?.assessed && !started && (
        <div className="flex items-center gap-2 rounded-xl bg-surface-container-low px-3 py-2 text-xs text-on-surface-variant">
          <TrendingUp className="h-4 w-4 text-secondary" />
          <span>
            {profile.sessions} phiên · {profile.answered} câu đã làm
          </span>
        </div>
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
    const correctOption = question?.options.find(
      (option) => option.id === feedback.correct_option_id
    );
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
                Chủ đề: {feedback.topic_name} ·{" "}
                {DIFFICULTY_META[feedback.difficulty].label} ·{" "}
                {BLOOM_META[feedback.bloom_level].shortLabel}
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
                {correctOption ? ` ${correctOption.text}` : ""}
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
            className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-sm font-bold text-on-primary shadow-sm hover:bg-primary-container transition-colors cursor-pointer sm:w-auto"
          >
            <span>{session?.result ? "Xem kết quả" : "Câu tiếp theo"}</span>
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    );
  }

  // 2. Completed session result.
  if (result) {
    const meta = LEARNER_LEVEL_META[result.level];
    return (
      <div className="mx-auto max-w-4xl space-y-5">
        {header}
        {errorBanner}
        <div className="grid gap-4 lg:grid-cols-5">
          <section className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm lg:col-span-3">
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
                <p className="text-[11px] text-on-surface-variant">năng lực ước tính</p>
              </div>
              <div className="rounded-xl bg-surface-container-low p-3">
                <p className="text-2xl font-bold text-tertiary">
                  {percent(result.confidence)}%
                </p>
                <p className="text-[11px] text-on-surface-variant">độ tin cậy</p>
              </div>
            </div>

            <div className="mt-5 space-y-3">
              <div className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4 text-primary" />
                <h3 className="text-sm font-bold">Năng lực theo chủ đề</h3>
              </div>
              {result.topics.length === 0 ? (
                <p className="rounded-xl bg-surface-container-low p-3 text-xs text-on-surface-variant">
                  Chưa đủ câu trả lời để tách theo chủ đề.
                </p>
              ) : (
                result.topics.map((topic) => (
                  <TopicRow key={topic.topic_id} topic={topic} />
                ))
              )}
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
                onClick={() => onPracticeRecommendation(result.recommendation)}
                disabled={result.recommendation.question_ids.length === 0}
                className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-xs font-bold text-on-primary shadow-sm hover:bg-primary-container disabled:opacity-50 transition-colors cursor-pointer"
              >
                <Play className="h-3.5 w-3.5" />
                <span>
                  Luyện ngay
                  {result.recommendation.question_ids.length > 0
                    ? ` (${result.recommendation.question_ids.length} câu)`
                    : ""}
                </span>
              </button>
              <button
                type="button"
                onClick={onStart}
                disabled={starting}
                className="mt-2 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-surface-container-high px-4 py-2 text-xs font-semibold text-on-surface-variant hover:bg-surface-container-highest disabled:opacity-50 transition-colors cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>Làm lại bài kiểm tra</span>
              </button>
            </section>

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
          </aside>
        </div>
      </div>
    );
  }

  // 3. Active question (no feedback on screen).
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
                {BLOOM_META[question.bloom_level].shortLabel}
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  DIFFICULTY_META[question.difficulty].badgeClass
                }`}
              >
                Độ khó: {DIFFICULTY_META[question.difficulty].label}
              </span>
            </div>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
            <div
              className="h-full rounded-full bg-primary transition-all"
              style={{ width: `${progressPct}%` }}
            />
          </div>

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
                  className={`flex w-full items-start gap-3 rounded-xl border px-4 py-3 text-left text-sm transition-all disabled:opacity-60 cursor-pointer ${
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
              Câu tiếp theo sẽ khó hơn hoặc dễ hơn tùy câu trả lời này.
            </p>
            <button
              type="button"
              disabled={submitting}
              onClick={() => submitAnswer(null)}
              className="text-xs font-semibold text-on-surface-variant underline-offset-2 hover:text-error hover:underline disabled:opacity-50 cursor-pointer"
            >
              Tôi không biết (tính là sai)
            </button>
          </div>

          {submitting && (
            <div className="flex items-center justify-center gap-2 rounded-xl bg-primary-fixed/30 py-2 text-xs font-semibold text-primary">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Đang cập nhật hồ sơ năng lực...</span>
            </div>
          )}
        </div>
      </div>
    );
  }

  // 4. Intro / existing profile.
  const needsMoreQuestions = availableQuestions < 4;
  return (
    <div className="mx-auto max-w-4xl space-y-5">
      {header}
      {errorBanner}

      <div className="grid gap-4 lg:grid-cols-5">
        <section className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm lg:col-span-3 space-y-4">
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-primary" />
            <h2 className="font-headline text-lg font-bold">
              {profile?.assessed
                ? "Hồ sơ năng lực hiện tại"
                : "Bài kiểm tra đầu vào hoạt động thế nào?"}
            </h2>
          </div>

          {profileLoading && !profile ? (
            <div className="flex items-center gap-2 rounded-xl bg-surface-container-low p-4 text-xs text-on-surface-variant">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Đang tải hồ sơ năng lực...</span>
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
                </div>
                <div className="text-right space-y-1">
                  <LevelBadge level={profile.level} />
                  <p className="text-[11px] text-on-surface-variant">
                    Độ tin cậy {percent(profile.confidence)}%
                  </p>
                </div>
              </div>

              {profile.topics.length > 0 && (
                <div className="space-y-3">
                  <div className="flex items-center gap-2">
                    <BarChart3 className="h-4 w-4 text-primary" />
                    <h3 className="text-sm font-bold">Theo chủ đề</h3>
                  </div>
                  {profile.topics.map((topic) => (
                    <TopicRow key={topic.topic_id} topic={topic} />
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="space-y-3 text-sm text-on-surface-variant">
              <p>
                Hệ thống bắt đầu ở mức trung bình, sau đó tăng độ khó khi bạn
                trả lời đúng và giảm khi bạn trả lời sai. Mục tiêu là tìm đúng
                vùng năng lực trong khoảng 8 câu, không phải bắt bạn làm một
                đề dài.
              </p>
              <ul className="space-y-2 text-xs">
                <li className="flex items-start gap-2 rounded-xl bg-surface-container-low p-3">
                  <Target className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                  <span>Ưu tiên phủ đủ các chủ đề chính trước khi hỏi lại.</span>
                </li>
                <li className="flex items-start gap-2 rounded-xl bg-surface-container-low p-3">
                  <Brain className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />
                  <span>
                    Sau mỗi câu, hệ thống cập nhật mastery và chọn câu kế tiếp.
                  </span>
                </li>
                <li className="flex items-start gap-2 rounded-xl bg-surface-container-low p-3">
                  <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-tertiary" />
                  <span>
                    Kết thúc bằng một hành động cụ thể: ôn chủ đề yếu hoặc nâng
                    độ khó.
                  </span>
                </li>
              </ul>
            </div>
          )}

          {needsMoreQuestions && (
            <div className="flex items-start gap-2.5 rounded-xl bg-tertiary-fixed/40 p-3.5 text-xs text-on-tertiary-fixed">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <p className="font-bold">Kho câu hỏi còn ít</p>
                <p className="mt-0.5">
                  Hiện có {availableQuestions} câu. Khi bắt đầu, hệ thống sẽ tự
                  sinh thêm câu hỏi từ tài liệu để đủ tối thiểu 4 câu cho bài
                  kiểm tra.
                </p>
                <button
                  type="button"
                  onClick={onOpenWorkspace}
                  className="mt-2 inline-flex items-center gap-1 font-bold text-primary hover:underline cursor-pointer"
                >
                  <BookOpen className="h-3.5 w-3.5" />
                  Quay lại tài liệu để kiểm tra
                </button>
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={onStart}
            disabled={starting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-3 text-sm font-bold text-on-primary shadow-sm hover:bg-primary-container disabled:opacity-50 transition-colors cursor-pointer"
          >
            {starting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            <span>
              {starting
                ? "Đang tạo bài kiểm tra..."
                : profile?.assessed
                  ? "Làm lại bài kiểm tra đầu vào"
                  : "Bắt đầu bài kiểm tra đầu vào"}
            </span>
          </button>
        </section>

        <aside className="space-y-4 lg:col-span-2">
          <section className="rounded-2xl border border-primary/20 bg-gradient-to-br from-primary-fixed/40 to-surface-container-lowest p-5 shadow-sm">
            <div className="flex items-center gap-2">
              <Lightbulb className="h-5 w-5 text-primary" />
              <h2 className="text-sm font-bold">Gợi ý hiện tại</h2>
            </div>
            <p className="mt-3 text-sm font-bold text-on-surface">
              {profileRecommendation?.title ?? "Làm bài kiểm tra đầu vào"}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-on-surface-variant">
              {profileRecommendation?.reason ??
                "Chưa có dữ liệu năng lực. Bài kiểm tra sẽ tạo hồ sơ theo chủ đề và đề xuất bước tiếp theo."}
            </p>
            {profileRecommendation &&
              profileRecommendation.action !== "start_diagnostic" && (
                <button
                  type="button"
                  onClick={() =>
                    onPracticeRecommendation(profileRecommendation)
                  }
                  disabled={profileRecommendation.question_ids.length === 0}
                  className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-xs font-bold text-on-primary shadow-sm hover:bg-primary-container disabled:opacity-50 transition-colors cursor-pointer"
                >
                  <Play className="h-3.5 w-3.5" />
                  <span>Luyện theo gợi ý</span>
                </button>
              )}
          </section>

          <section className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm text-xs text-on-surface-variant space-y-2">
            <p className="font-bold text-on-surface">Vì sao không phải đề cố định?</p>
            <p>
              Đề tuyến tính dễ→khó khiến người giỏi thấy nhàm và người yếu bị
              nản. Bài test thích ứng chọn độ khó theo từng câu trả lời để ước
              lượng năng lực nhanh hơn với ít câu hơn.
            </p>
          </section>
        </aside>
      </div>
    </div>
  );
}
