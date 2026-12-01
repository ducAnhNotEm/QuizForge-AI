"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  FileText,
  HelpCircle,
  Lightbulb,
  Loader2,
  RotateCcw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Timer,
  Verified,
  XCircle,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import {
  BLOOM_META,
  DIFFICULTY_META,
  STATUS_META,
  type LocalAttemptRecord,
  type OptionId,
  type PracticeMode,
  type RetrievedChunk,
  type TargetMCQuestion,
} from "@/lib/types";

interface QuizAndCitationViewProps {
  courseName: string;
  questions: TargetMCQuestion[];
  mode: PracticeMode;
  inspectOnly?: boolean;
  onExit: () => void;
  onRecordAttempt: (attempt: LocalAttemptRecord) => void;
  onReviewQuestion: (
    questionId: string,
    status: "accepted" | "rejected"
  ) => Promise<void>;
  onLoadNeighborChunks: (query: string) => Promise<RetrievedChunk[]>;
}

const OPTION_KEYS: OptionId[] = ["A", "B", "C", "D"];

function highlightQuote(text: string, quote?: string | null): React.ReactNode {
  if (!quote || !quote.trim()) return text;
  const idx = text.toLowerCase().indexOf(quote.trim().toLowerCase());
  if (idx === -1) return text;
  const before = text.slice(0, idx);
  const match = text.slice(idx, idx + quote.trim().length);
  const after = text.slice(idx + quote.trim().length);
  return (
    <>
      {before}
      <mark className="rounded bg-tertiary-fixed px-1 py-0.5 font-semibold text-on-tertiary-fixed">
        {match}
      </mark>
      {after}
    </>
  );
}

export function QuizAndCitationView({
  courseName,
  questions,
  mode,
  inspectOnly = false,
  onExit,
  onRecordAttempt,
  onReviewQuestion,
  onLoadNeighborChunks,
}: QuizAndCitationViewProps) {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [selectedOption, setSelectedOption] = useState<OptionId | null>(null);
  const [submitted, setSubmitted] = useState(inspectOnly);
  const [showHint, setShowHint] = useState(false);
  const [showIncorrectAnalysis, setShowIncorrectAnalysis] = useState(false);
  const [zoomPct, setZoomPct] = useState(100);
  const [pulseHighlight, setPulseHighlight] = useState(false);
  const [questionStartMs, setQuestionStartMs] = useState(() => Date.now());
  const [secondsLeft, setSecondsLeft] = useState(60);
  const [sessionFinished, setSessionFinished] = useState(false);
  const [sessionScore, setSessionScore] = useState({ correct: 0, total: 0 });
  const [reviewing, setReviewing] = useState(false);
  const [expandedChunks, setExpandedChunks] = useState<RetrievedChunk[] | null>(
    null
  );
  const [loadingContext, setLoadingContext] = useState(false);

  const highlightBoxRef = useRef<HTMLDivElement | null>(null);

  const currentQuestion = questions[currentIndex] || null;
  const primaryRef = currentQuestion?.source_refs[0] ?? null;

  // Reset per-question UI when changing index
  useEffect(() => {
    setSelectedOption(null);
    setSubmitted(inspectOnly);
    setShowHint(false);
    setShowIncorrectAnalysis(false);
    setQuestionStartMs(Date.now());
    setSecondsLeft(60);
    setExpandedChunks(null);
  }, [currentIndex, inspectOnly]);

  // Countdown timer only in timed mode before submission
  useEffect(() => {
    if (mode !== "timed" || submitted || inspectOnly || sessionFinished) return;
    if (secondsLeft <= 0) {
      handleSubmit(true);
      return;
    }
    const timer = window.setInterval(() => {
      setSecondsLeft((prev) => prev - 1);
    }, 1000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, submitted, inspectOnly, secondsLeft, sessionFinished]);

  const handleSubmit = (asDontKnow = false) => {
    if (!currentQuestion || submitted) return;
    if (!asDontKnow && !selectedOption) return;

    const chosen = asDontKnow ? null : selectedOption;
    const isCorrect =
      !asDontKnow && chosen === currentQuestion.correct_option_id;
    const elapsedSec = Math.max(
      1,
      Math.round((Date.now() - questionStartMs) / 1000)
    );

    setSubmitted(true);
    setSessionScore((prev) => ({
      correct: prev.correct + (isCorrect ? 1 : 0),
      total: prev.total + 1,
    }));

    onRecordAttempt({
      id: `att_${Date.now()}_${currentQuestion.id}`,
      course_id: currentQuestion.course_id,
      question_id: currentQuestion.id,
      topic:
        currentQuestion.source_refs[0]?.file_name ||
        courseName ||
        "Tổng hợp học phần",
      bloom_level: currentQuestion.bloom_level,
      difficulty: currentQuestion.difficulty,
      selected_option_id: chosen,
      correct_option_id: currentQuestion.correct_option_id,
      is_correct: isCorrect,
      dont_know: asDontKnow,
      hint_used: showHint,
      time_spent_seconds: elapsedSec,
      answered_at: new Date().toISOString(),
      mode,
    });
  };

  const handleNext = () => {
    if (currentIndex + 1 < questions.length) {
      setCurrentIndex((i) => i + 1);
    } else if (inspectOnly) {
      onExit();
    } else {
      setSessionFinished(true);
    }
  };

  // Keyboard shortcuts: 1-4 to select, Enter to check / next, Esc to exit
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (sessionFinished || !currentQuestion) return;
      if (e.key === "Escape") {
        onExit();
        return;
      }
      if (!submitted && !inspectOnly) {
        const idx = ["1", "2", "3", "4"].indexOf(e.key);
        if (idx !== -1 && OPTION_KEYS[idx]) {
          setSelectedOption(OPTION_KEYS[idx]);
          return;
        }
      }
      if (e.key === "Enter") {
        if (!submitted && selectedOption) {
          e.preventDefault();
          handleSubmit(false);
        } else if (submitted) {
          e.preventDefault();
          handleNext();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    submitted,
    selectedOption,
    currentIndex,
    questions.length,
    sessionFinished,
    inspectOnly,
  ]);

  const handleTriggerCitation = () => {
    highlightBoxRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "center",
    });
    setPulseHighlight(true);
    window.setTimeout(() => setPulseHighlight(false), 950);
  };

  const handleExpandRagContext = async () => {
    if (!currentQuestion) return;
    setLoadingContext(true);
    try {
      const q =
        currentQuestion.evidence_quote ||
        primaryRef?.snippet ||
        currentQuestion.question;
      const chunks = await onLoadNeighborChunks(q.slice(0, 200));
      setExpandedChunks(chunks);
    } catch {
      setExpandedChunks([]);
    } finally {
      setLoadingContext(false);
    }
  };

  const handleQuickReview = async (status: "accepted" | "rejected") => {
    if (!currentQuestion) return;
    setReviewing(true);
    try {
      await onReviewQuestion(currentQuestion.id, status);
    } finally {
      setReviewing(false);
    }
  };

  const accuracyPct = useMemo(() => {
    if (sessionScore.total === 0) return 0;
    return Math.round((sessionScore.correct / sessionScore.total) * 100);
  }, [sessionScore]);

  if (!currentQuestion) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface p-6">
        <div className="rounded-2xl bg-surface-container-lowest p-8 text-center shadow-md">
          <p className="text-sm text-on-surface-variant">
            Không có câu hỏi nào trong phiên này.
          </p>
          <button
            type="button"
            onClick={onExit}
            className="mt-4 rounded-xl bg-primary px-4 py-2 text-xs font-semibold text-on-primary cursor-pointer"
          >
            Quay lại
          </button>
        </div>
      </div>
    );
  }

  if (sessionFinished) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface p-6">
        <div className="w-full max-w-lg rounded-2xl bg-surface-container-lowest p-8 text-center shadow-lg space-y-5">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-secondary-container text-secondary">
            <CheckCircle2 className="h-8 w-8" />
          </div>
          <div>
            <h1 className="font-headline text-2xl font-bold text-on-surface">
              Hoàn thành phiên luyện tập!
            </h1>
            <p className="mt-1 text-sm text-on-surface-variant">
              Học phần: {courseName}
            </p>
          </div>
          <div className="grid grid-cols-3 gap-3 rounded-xl bg-surface-container-low p-4">
            <div>
              <p className="text-[11px] font-semibold uppercase text-outline">
                Số câu
              </p>
              <p className="font-headline text-2xl font-bold text-on-surface">
                {sessionScore.total}
              </p>
            </div>
            <div>
              <p className="text-[11px] font-semibold uppercase text-outline">
                Đúng
              </p>
              <p className="font-headline text-2xl font-bold text-secondary">
                {sessionScore.correct}
              </p>
            </div>
            <div>
              <p className="text-[11px] font-semibold uppercase text-outline">
                Độ chính xác
              </p>
              <p className="font-headline text-2xl font-bold text-primary">
                {accuracyPct}%
              </p>
            </div>
          </div>
          <p className="text-xs text-on-surface-variant">
            Kết quả đã được ghi vào <strong>Bản đồ năng lực</strong> &{" "}
            <strong>Lịch sử luyện tập</strong> cục bộ.
          </p>
          <div className="flex gap-3">
            <button
              type="button"
              onClick={() => {
                setCurrentIndex(0);
                setSessionScore({ correct: 0, total: 0 });
                setSessionFinished(false);
              }}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-surface-container-high py-3 text-xs font-bold text-on-surface hover:bg-surface-container-highest cursor-pointer"
            >
              <RotateCcw className="h-4 w-4" />
              <span>Làm lại</span>
            </button>
            <button
              type="button"
              onClick={onExit}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-primary py-3 text-xs font-bold text-on-primary hover:bg-primary-container cursor-pointer"
            >
              <span>Về không gian học</span>
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-surface text-on-surface flex flex-col">
      {/* Focused Header (matches Stitch luy_n_t_p_t_p_trung + k_t_qu_i_chi_u_ngu_n) */}
      <header className="sticky top-0 z-40 h-16 border-b border-outline-variant/30 bg-surface-container-lowest/95 px-4 backdrop-blur-xl lg:px-8 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={onExit}
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-on-surface-variant hover:bg-surface-container hover:text-on-surface transition-colors cursor-pointer"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Thoát phiên</span>
          </button>
          <div className="hidden h-4 w-px bg-outline-variant/40 sm:block" />
          <div className="hidden sm:flex items-center gap-1.5 rounded-lg bg-surface-container-low px-2.5 py-1 text-xs font-medium text-on-surface-variant max-w-[260px] truncate">
            <FileText className="h-3.5 w-3.5 shrink-0 text-primary" />
            <span className="truncate">
              {primaryRef?.file_name || courseName}
            </span>
          </div>
        </div>

        {/* Segmented Progress Bar */}
        <div className="flex flex-1 max-w-[320px] flex-col items-center">
          <div className="mb-1 flex w-full items-center justify-between text-[11px]">
            <span className="font-medium text-on-surface-variant">
              {inspectOnly ? "Đối chiếu nguồn" : "Tiến trình phiên"}
            </span>
            <span className="font-bold text-primary">
              Câu {currentIndex + 1} / {questions.length}
            </span>
          </div>
          <div className="flex h-1.5 w-full items-center gap-1">
            {questions.map((q, idx) => (
              <div
                key={q.id}
                className={`h-full flex-1 rounded-full transition-colors ${
                  idx < currentIndex
                    ? "bg-secondary"
                    : idx === currentIndex
                    ? "bg-primary"
                    : "bg-surface-container-high"
                }`}
              />
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {mode === "timed" && !submitted && !inspectOnly && (
            <span
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold ${
                secondsLeft <= 15
                  ? "bg-error-container text-on-error-container"
                  : "bg-tertiary-fixed text-on-tertiary-fixed"
              }`}
            >
              <Timer className="h-3.5 w-3.5" />
              <span>{secondsLeft}s</span>
            </span>
          )}
          <span
            className={`hidden md:inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold ${
              STATUS_META[currentQuestion.status].badgeClass
            }`}
          >
            {STATUS_META[currentQuestion.status].label}
          </span>
        </div>
      </header>

      {/* PRE-SUBMIT: Centered Focus Assessment Card */}
      {!submitted ? (
        <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8 space-y-5">
          {/* Meta Chips */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-surface-container-high px-3 py-1 text-xs font-semibold text-primary">
                <Sparkles className="h-3.5 w-3.5" />
                <span>{courseName}</span>
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-surface-container px-3 py-1 text-xs font-semibold uppercase tracking-wide text-on-surface-variant">
                Bloom: {BLOOM_META[currentQuestion.bloom_level].label}
              </span>
              <span
                className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                  DIFFICULTY_META[currentQuestion.difficulty].badgeClass
                }`}
              >
                {DIFFICULTY_META[currentQuestion.difficulty].label}
              </span>
            </div>

            {currentQuestion.source_refs.length > 0 && (
              <span className="inline-flex items-center gap-1 rounded-full bg-secondary-container/45 px-2.5 py-1 text-xs font-semibold text-on-secondary-container">
                <Verified className="h-3.5 w-3.5 text-secondary" />
                Có {currentQuestion.source_refs.length} nguồn trích dẫn
              </span>
            )}
          </div>

          {/* Question Card */}
          <div className="relative overflow-hidden rounded-2xl bg-surface-container-lowest p-6 shadow-md sm:p-8 space-y-6">
            <div className="absolute left-0 right-0 top-0 h-1 bg-gradient-to-r from-primary-container via-primary to-secondary" />

            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs font-medium text-outline">
                <span>Mã câu: {currentQuestion.id}</span>
                <span>Chọn 1 phương án đúng</span>
              </div>
              <h1 className="font-headline text-lg font-semibold leading-relaxed text-on-surface sm:text-xl">
                {currentQuestion.question}
              </h1>
            </div>

            {/* 4 Options */}
            <div className="space-y-3" role="radiogroup">
              {currentQuestion.options.map((opt, idx) => {
                const selected = selectedOption === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setSelectedOption(opt.id)}
                    className={`group relative flex w-full items-start justify-between gap-3 rounded-xl p-4 text-left transition-all cursor-pointer ${
                      selected
                        ? "bg-surface-container-high shadow-sm ring-2 ring-primary"
                        : "bg-surface-container-lowest shadow-xs ring-1 ring-outline-variant/30 hover:bg-surface-container-low"
                    }`}
                  >
                    <div className="flex items-start gap-3.5">
                      <span
                        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg font-headline text-sm font-bold transition-colors ${
                          selected
                            ? "bg-primary text-on-primary"
                            : "bg-surface-container text-on-surface-variant group-hover:bg-surface-container-high"
                        }`}
                      >
                        {opt.id}
                      </span>
                      <span
                        className={`pt-1 text-sm leading-relaxed ${
                          selected
                            ? "font-medium text-primary"
                            : "text-on-surface"
                        }`}
                      >
                        {opt.text}
                      </span>
                    </div>
                    <kbd className="hidden sm:inline-flex h-6 w-6 shrink-0 items-center justify-center rounded bg-surface-container text-xs font-semibold text-outline">
                      {idx + 1}
                    </kbd>
                  </button>
                );
              })}
            </div>

            {/* Safe Hint Drawer (never leaks the answer) */}
            {showHint && (
              <div className="rounded-xl border-l-4 border-primary bg-surface-container p-4 text-xs space-y-1">
                <p className="flex items-center gap-1.5 font-bold text-on-surface">
                  <Lightbulb className="h-4 w-4 text-primary" />
                  <span>Gợi ý định hướng nguồn tài liệu:</span>
                </p>
                <p className="text-on-surface-variant">
                  {primaryRef
                    ? `Xem lại tài liệu "${primaryRef.file_name}"${
                        primaryRef.page !== null ? ` (Trang ${primaryRef.page})` : ""
                      } — cấp độ tư duy ${BLOOM_META[currentQuestion.bloom_level].label}.`
                    : `Áp dụng cấp độ tư duy ${BLOOM_META[currentQuestion.bloom_level].label} cho học phần ${courseName}.`}
                </p>
              </div>
            )}
          </div>

          {/* Action Bar */}
          <div className="flex flex-col items-center justify-between gap-3 sm:flex-row">
            <div className="flex items-center gap-2">
              {mode !== "timed" && (
                <button
                  type="button"
                  onClick={() => setShowHint((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold text-on-surface-variant hover:bg-surface-container hover:text-primary transition-colors cursor-pointer"
                >
                  <Lightbulb className="h-4 w-4 text-tertiary" />
                  <span>{showHint ? "Ẩn gợi ý" : "Xem gợi ý"}</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => handleSubmit(true)}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold text-outline hover:bg-surface-container hover:text-on-surface transition-colors cursor-pointer"
              >
                <HelpCircle className="h-4 w-4" />
                <span>Chưa biết / Bỏ qua</span>
              </button>
            </div>

            <button
              type="button"
              disabled={!selectedOption}
              onClick={() => handleSubmit(false)}
              className="inline-flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl bg-primary px-6 py-3 text-sm font-bold text-on-primary shadow-md hover:bg-primary-container disabled:opacity-45 transition-all cursor-pointer"
            >
              <span>Kiểm tra đáp án</span>
              <kbd className="rounded bg-on-primary/20 px-1.5 py-0.5 text-[11px]">
                ↵ Enter
              </kbd>
            </button>
          </div>
        </main>
      ) : (
        /* POST-SUBMIT / CITATION INSPECTOR: 55% / 45% Split Screen */
        <main className="grid flex-1 grid-cols-1 lg:grid-cols-10">
          {/* LEFT PANEL (55%): Answer Review + Explanation + Distractors */}
          <section className="flex flex-col justify-between bg-surface-bright lg:col-span-6 lg:border-r lg:border-outline-variant/30">
            <div className="space-y-6 p-6 md:p-8">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-surface-container px-3 py-1 text-xs font-semibold text-primary">
                    {courseName}
                  </span>
                  <span className="rounded-full bg-surface-container-high px-3 py-1 text-xs font-semibold uppercase text-on-surface-variant">
                    Bloom: {BLOOM_META[currentQuestion.bloom_level].label}
                  </span>
                </div>
                <span className="text-xs font-bold text-outline">
                  {currentQuestion.id}
                </span>
              </div>

              <h1 className="font-headline text-lg font-semibold leading-relaxed text-on-surface sm:text-xl">
                {currentQuestion.question}
              </h1>

              {/* Options Feedback */}
              <div className="space-y-2.5">
                {currentQuestion.options.map((opt) => {
                  const isCorrect = opt.id === currentQuestion.correct_option_id;
                  const isUserWrong =
                    !inspectOnly &&
                    selectedOption === opt.id &&
                    !isCorrect;

                  return (
                    <div
                      key={opt.id}
                      className={`rounded-xl p-4 transition-all ${
                        isCorrect
                          ? "bg-secondary-container/25 ring-1 ring-secondary/50"
                          : isUserWrong
                          ? "bg-error-container/60 ring-1 ring-error/50"
                          : "bg-surface-container-lowest opacity-70"
                      }`}
                    >
                      <div className="flex items-start gap-3">
                        <span
                          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-xs font-bold ${
                            isCorrect
                              ? "bg-secondary text-on-secondary"
                              : isUserWrong
                              ? "bg-error text-on-error"
                              : "bg-surface-container text-on-surface-variant"
                          }`}
                        >
                          {opt.id}
                        </span>
                        <div className="flex-1 space-y-1">
                          {(isCorrect || isUserWrong) && (
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold ${
                                isCorrect
                                  ? "bg-secondary text-on-secondary"
                                  : "bg-error text-on-error"
                              }`}
                            >
                              {isCorrect ? (
                                <>
                                  <Check className="h-3 w-3" />
                                  <span>
                                    {!inspectOnly &&
                                    selectedOption === opt.id
                                      ? "Đáp án của bạn · Chính xác"
                                      : "Đáp án đúng"}
                                  </span>
                                </>
                              ) : (
                                <>
                                  <XCircle className="h-3 w-3" />
                                  <span>Bạn đã chọn (Chưa chính xác)</span>
                                </>
                              )}
                            </span>
                          )}
                          <p className="text-sm leading-relaxed text-on-surface">
                            {opt.text}
                          </p>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* AI Explanation Card */}
              <div className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-headline text-base font-bold text-on-surface">
                    Vì sao {currentQuestion.correct_option_id} là đáp án đúng?
                  </h2>
                  {primaryRef && (
                    <span className="rounded-md bg-secondary-container/40 px-2.5 py-1 text-[11px] font-semibold text-on-secondary-container">
                      Đối chiếu trực tiếp nguồn học liệu
                    </span>
                  )}
                </div>

                <p className="text-sm leading-relaxed text-on-surface">
                  {currentQuestion.explanation}
                </p>

                {primaryRef && (
                  <button
                    type="button"
                    onClick={handleTriggerCitation}
                    className="inline-flex items-center gap-2 rounded-lg bg-tertiary-fixed px-3.5 py-2 text-xs font-semibold text-on-tertiary-fixed hover:bg-tertiary-fixed-dim transition-colors cursor-pointer"
                  >
                    <BookOpen className="h-4 w-4 text-tertiary" />
                    <span>
                      Đối chiếu tài liệu: [{primaryRef.file_name}
                      {primaryRef.page !== null
                        ? ` · Trang ${primaryRef.page}`
                        : ""}
                      ]
                    </span>
                  </button>
                )}

                {/* Distractor Rationales Accordion */}
                {currentQuestion.distractor_rationales &&
                  currentQuestion.distractor_rationales.length > 0 && (
                    <div className="border-t border-outline-variant/25 pt-3">
                      <button
                        type="button"
                        onClick={() => setShowIncorrectAnalysis((v) => !v)}
                        className="flex w-full items-center justify-between py-1 text-xs font-semibold text-on-surface-variant hover:text-primary cursor-pointer"
                      >
                        <span>
                          Xem giải thích vì sao các phương án khác sai (
                          {currentQuestion.distractor_rationales.length})
                        </span>
                        <ChevronDown
                          className={`h-4 w-4 transition-transform ${
                            showIncorrectAnalysis ? "rotate-180" : ""
                          }`}
                        />
                      </button>

                      {showIncorrectAnalysis && (
                        <div className="mt-3 space-y-2">
                          {currentQuestion.distractor_rationales.map((d) => (
                            <div
                              key={d.option_id}
                              className="rounded-lg bg-surface-container-low p-3 text-xs space-y-1"
                            >
                              <p className="font-bold text-error">
                                Phương án {d.option_id} sai:
                              </p>
                              <p className="text-on-surface-variant leading-relaxed">
                                {d.rationale}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
              </div>
            </div>

            {/* Sticky Bottom Bar with Review + Next */}
            <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant/25 bg-surface-container-lowest/95 px-6 py-4 backdrop-blur-md">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={
                    reviewing ||
                    currentQuestion.source_refs.length === 0 ||
                    currentQuestion.status === "accepted"
                  }
                  onClick={() => handleQuickReview("accepted")}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-secondary px-3 py-2 text-xs font-semibold text-on-secondary hover:opacity-90 disabled:opacity-40 cursor-pointer"
                >
                  {reviewing ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <ThumbsUp className="h-3.5 w-3.5" />
                  )}
                  <span>
                    {currentQuestion.status === "accepted"
                      ? "Đã duyệt"
                      : "Duyệt câu hỏi"}
                  </span>
                </button>
                <button
                  type="button"
                  disabled={reviewing || currentQuestion.status === "rejected"}
                  onClick={() => handleQuickReview("rejected")}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-error-container px-3 py-2 text-xs font-semibold text-on-error-container hover:bg-error hover:text-on-error disabled:opacity-40 cursor-pointer"
                >
                  <ThumbsDown className="h-3.5 w-3.5" />
                  <span>Loại</span>
                </button>
              </div>

              <button
                type="button"
                onClick={handleNext}
                className="inline-flex items-center gap-2 rounded-xl bg-primary-container px-5 py-2.5 text-sm font-semibold text-on-primary shadow-md hover:bg-primary transition-colors cursor-pointer"
              >
                <span>
                  {currentIndex + 1 < questions.length
                    ? "Câu hỏi tiếp theo"
                    : inspectOnly
                    ? "Đóng đối chiếu"
                    : "Xem tổng kết phiên"}
                </span>
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </section>

          {/* RIGHT PANEL (45%): Academic Document Reader & Citation Highlight */}
          <aside className="flex flex-col bg-surface-container-low lg:col-span-4">
            <div className="flex h-12 items-center justify-between border-b border-outline-variant/25 bg-surface-container-lowest px-4">
              <div className="flex items-center gap-2 min-w-0">
                <FileText className="h-4 w-4 shrink-0 text-error" />
                <span className="truncate text-xs font-semibold text-on-surface">
                  {primaryRef?.file_name || "Nguồn học liệu"}
                </span>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {primaryRef?.page !== null && primaryRef?.page !== undefined && (
                  <span className="rounded bg-surface-container px-2 py-0.5 text-[11px] font-semibold text-on-surface">
                    Trang {primaryRef.page}
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => setZoomPct((z) => Math.max(85, z - 10))}
                  className="rounded p-1 text-on-surface-variant hover:bg-surface-container cursor-pointer"
                  title="Thu nhỏ"
                >
                  <ZoomOut className="h-4 w-4" />
                </button>
                <span className="text-[11px] font-medium text-on-surface-variant">
                  {zoomPct}%
                </span>
                <button
                  type="button"
                  onClick={() => setZoomPct((z) => Math.min(125, z + 10))}
                  className="rounded p-1 text-on-surface-variant hover:bg-surface-container cursor-pointer"
                  title="Phóng to"
                >
                  <ZoomIn className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-5 md:p-7">
              <div
                style={{ fontSize: `${zoomPct}%` }}
                className="mx-auto max-w-[540px] rounded-md bg-surface-container-lowest p-7 shadow-md space-y-5 text-on-surface transition-all"
              >
                <div className="flex items-center justify-between border-b border-outline-variant/25 pb-2 text-[10px] font-semibold uppercase tracking-wider text-on-surface-variant">
                  <span>{courseName}</span>
                  <span>Trích dẫn RAG</span>
                </div>

                {currentQuestion.source_refs.length === 0 ? (
                  <p className="text-xs text-on-surface-variant">
                    Câu hỏi này không có `source_refs` đính kèm.
                  </p>
                ) : (
                  currentQuestion.source_refs.map((ref, idx) => (
                    <div
                      key={`${ref.doc_id}-${idx}`}
                      ref={idx === 0 ? highlightBoxRef : undefined}
                      className={`relative rounded-r-xl border-l-4 border-tertiary bg-tertiary-fixed/50 p-4 transition-all duration-300 ${
                        idx === 0 && pulseHighlight
                          ? "scale-[1.02] shadow-lg"
                          : ""
                      }`}
                    >
                      <div className="mb-1.5 flex items-center justify-between text-[11px] font-bold text-on-tertiary-fixed-variant">
                        <span>
                          Căn cứ #{idx + 1} · {ref.file_name}
                        </span>
                        {ref.page !== null && <span>Trang {ref.page}</span>}
                      </div>
                      <p className="text-xs leading-relaxed text-on-surface">
                        {highlightQuote(
                          ref.snippet,
                          currentQuestion.evidence_quote
                        )}
                      </p>
                    </div>
                  ))
                )}

                {currentQuestion.evidence_quote && (
                  <div className="rounded-lg bg-surface-container-low p-3 text-xs">
                    <span className="font-bold text-primary">
                      Trích nguyên văn (`evidence_quote`):
                    </span>{" "}
                    <span className="italic text-on-surface">
                      &ldquo;{currentQuestion.evidence_quote}&rdquo;
                    </span>
                  </div>
                )}

                {/* Load neighboring context from /search */}
                <div className="pt-2">
                  <button
                    type="button"
                    onClick={handleExpandRagContext}
                    disabled={loadingContext}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-surface-container-high px-3 py-1.5 text-xs font-semibold text-primary hover:bg-primary-fixed transition-colors cursor-pointer"
                  >
                    {loadingContext ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <BookOpen className="h-3.5 w-3.5" />
                    )}
                    <span>Tải thêm ngữ cảnh lân cận từ tài liệu</span>
                  </button>

                  {expandedChunks && expandedChunks.length > 0 && (
                    <div className="mt-3 space-y-2 border-t border-outline-variant/25 pt-3">
                      <p className="text-[11px] font-bold uppercase text-outline">
                        Đoạn văn bản lân cận (từ /search)
                      </p>
                      {expandedChunks.slice(0, 3).map((c) => (
                        <div
                          key={c.chunk_id}
                          className="rounded-lg bg-surface-container-low p-2.5 text-[11px] leading-relaxed text-on-surface-variant"
                        >
                          <p className="mb-1 font-semibold text-on-surface">
                            {c.file_name}
                            {c.page !== null ? ` · Trang ${c.page}` : ""}
                          </p>
                          <p>{c.content}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </aside>
        </main>
      )}
    </div>
  );
}
