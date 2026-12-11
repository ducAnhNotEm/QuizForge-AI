"use client";

import React, { useMemo, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  Filter,
  Loader2,
  Play,
  Quote,
  Search,
  ThumbsDown,
  ThumbsUp,
  XCircle,
} from "lucide-react";
import {
  BLOOM_META,
  DIFFICULTY_META,
  STATUS_META,
  type QuestionStatus,
  type TargetMCQuestion,
} from "@/lib/types";
import type { QuizForgeApiError } from "@/lib/api";

interface QuestionBankViewProps {
  courseName: string;
  questions: TargetMCQuestion[];
  loading: boolean;
  onReview: (
    questionId: string,
    status: "accepted" | "rejected"
  ) => Promise<void>;
  reviewingId: string | null;
  reviewError: QuizForgeApiError | null;
  onInspectQuestion: (question: TargetMCQuestion) => void;
  onPracticeQuestions: (subset: TargetMCQuestion[]) => void;
}

export function QuestionBankView({
  courseName,
  questions,
  loading,
  onReview,
  reviewingId,
  reviewError,
  onInspectQuestion,
  onPracticeQuestions,
}: QuestionBankViewProps) {
  const [statusFilter, setStatusFilter] = useState<QuestionStatus | "all">(
    "all"
  );
  const [textFilter, setTextFilter] = useState("");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const counts = useMemo(() => {
    return {
      all: questions.length,
      draft: questions.filter((q) => q.status === "draft").length,
      accepted: questions.filter((q) => q.status === "accepted").length,
      rejected: questions.filter((q) => q.status === "rejected").length,
    };
  }, [questions]);

  const filtered = useMemo(() => {
    const query = textFilter.trim().toLowerCase();
    return questions.filter((q) => {
      if (statusFilter !== "all" && q.status !== statusFilter) return false;
      if (!query) return true;
      return (
        q.question.toLowerCase().includes(query) ||
        q.explanation.toLowerCase().includes(query) ||
        q.source_refs.some((ref) =>
          ref.file_name.toLowerCase().includes(query)
        )
      );
    });
  }, [questions, statusFilter, textFilter]);

  // Rejected questions remain reviewable in the bank, but they are not part
  // of a practice list.
  const practiceable = useMemo(
    () => filtered.filter((q) => q.status !== "rejected"),
    [filtered]
  );

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-headline text-2xl font-bold text-on-surface">
              Kho câu hỏi & Kiểm duyệt
            </h1>
            <span className="rounded-full bg-primary-fixed px-2.5 py-0.5 text-xs font-semibold text-primary">
              M1 / M3 Review Flow
            </span>
          </div>
          <p className="mt-1 text-sm text-on-surface-variant">
            Học phần: <strong>{courseName}</strong> · Câu hỏi AI sinh ra bắt đầu
            ở trạng thái <code>draft</code> và cần kiểm duyệt nguồn trước khi
            chấp nhận.
          </p>
        </div>

        <button
          type="button"
          disabled={practiceable.length === 0}
          onClick={() => onPracticeQuestions(practiceable)}
          title={
            practiceable.length < filtered.length
              ? "Câu đã loại không được đưa vào phiên luyện tập"
              : undefined
          }
          className="inline-flex h-10 items-center gap-2 rounded-xl bg-primary px-4 text-sm font-semibold text-on-primary shadow-sm hover:bg-primary-container disabled:opacity-45 transition-colors cursor-pointer"
        >
          <Play className="h-4 w-4" />
          <span>Luyện tập danh sách này ({practiceable.length})</span>
        </button>
      </div>

      {/* Filter Toolbar */}
      <div className="flex flex-col justify-between gap-3 rounded-2xl bg-surface-container-lowest p-4 shadow-sm sm:flex-row sm:items-center">
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { id: "all", label: `Tất cả (${counts.all})` },
              { id: "draft", label: `Chờ duyệt (${counts.draft})` },
              { id: "accepted", label: `Đã duyệt (${counts.accepted})` },
              { id: "rejected", label: `Đã loại (${counts.rejected})` },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setStatusFilter(tab.id)}
              className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition-all cursor-pointer ${
                statusFilter === tab.id
                  ? "bg-primary text-on-primary shadow-xs"
                  : "bg-surface-container-low text-on-surface-variant hover:bg-surface-container"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-outline" />
          <input
            type="text"
            value={textFilter}
            onChange={(e) => setTextFilter(e.target.value)}
            placeholder="Lọc nội dung câu hỏi hoặc tên file..."
            className="h-9 w-full rounded-xl bg-surface-container-low pl-9 pr-3 text-xs text-on-surface placeholder:text-outline outline-none focus:ring-2 focus:ring-primary"
          />
        </div>
      </div>

      {reviewError && (
        <div className="flex items-start gap-2.5 rounded-xl bg-error-container p-4 text-xs text-on-error-container">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-error" />
          <div>
            <p className="font-bold">
              [{reviewError.code}] {reviewError.message}
            </p>
            <p>{reviewError.hint}</p>
          </div>
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center gap-2 rounded-2xl bg-surface-container-lowest p-12 text-sm text-on-surface-variant">
          <Loader2 className="h-5 w-5 animate-spin text-primary" />
          <span>Đang tải danh sách câu hỏi...</span>
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-2xl bg-surface-container-lowest p-10 text-center shadow-sm">
          <Filter className="mx-auto mb-3 h-8 w-8 text-outline" />
          <p className="font-headline text-base font-semibold text-on-surface">
            Không có câu hỏi nào phù hợp bộ lọc
          </p>
          <p className="mt-1 text-xs text-on-surface-variant">
            Hãy chuyển về mục &ldquo;Không gian học&rdquo; để sinh thêm câu hỏi
            từ tài liệu hoặc đổi bộ lọc trạng thái.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map((q, index) => {
            const expanded = !!expandedIds[q.id];
            const isReviewing = reviewingId === q.id;
            const hasSources = q.source_refs.length > 0;

            return (
              <article
                key={q.id}
                className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm transition-all space-y-4"
              >
                {/* Meta Row */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold text-outline">
                      #{index + 1} · {q.id}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                        STATUS_META[q.status].badgeClass
                      }`}
                    >
                      {STATUS_META[q.status].label}
                    </span>
                    <span className="rounded-full bg-surface-container-high px-2.5 py-0.5 text-[11px] font-semibold text-primary">
                      Bloom: {BLOOM_META[q.bloom_level].label}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                        DIFFICULTY_META[q.difficulty].badgeClass
                      }`}
                    >
                      {DIFFICULTY_META[q.difficulty].label}
                    </span>
                  </div>

                  {/* Review Actions */}
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onInspectQuestion(q)}
                      className="inline-flex items-center gap-1 rounded-lg bg-tertiary-fixed px-2.5 py-1.5 text-xs font-semibold text-on-tertiary-fixed hover:bg-tertiary-fixed-dim transition-colors cursor-pointer"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      <span>Đối chiếu nguồn</span>
                    </button>

                    <button
                      type="button"
                      disabled={isReviewing || !hasSources || q.status === "accepted"}
                      title={
                        !hasSources
                          ? "Backend yêu cầu câu hỏi được chấp nhận phải có source_refs"
                          : "Chấp nhận vào ngân hàng"
                      }
                      onClick={() => onReview(q.id, "accepted")}
                      className="inline-flex items-center gap-1 rounded-lg bg-secondary px-3 py-1.5 text-xs font-semibold text-on-secondary hover:opacity-90 disabled:opacity-40 transition-opacity cursor-pointer"
                    >
                      {isReviewing ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <ThumbsUp className="h-3.5 w-3.5" />
                      )}
                      <span>Chấp nhận</span>
                    </button>

                    <button
                      type="button"
                      disabled={isReviewing || q.status === "rejected"}
                      onClick={() => onReview(q.id, "rejected")}
                      className="inline-flex items-center gap-1 rounded-lg bg-error-container px-3 py-1.5 text-xs font-semibold text-on-error-container hover:bg-error hover:text-on-error disabled:opacity-40 transition-colors cursor-pointer"
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                      <span>Loại bỏ</span>
                    </button>
                  </div>
                </div>

                {/* Question Stem */}
                <h3 className="font-headline text-base font-semibold leading-relaxed text-on-surface">
                  {q.question}
                </h3>

                {/* Options */}
                <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                  {q.options.map((opt) => {
                    const isCorrect = opt.id === q.correct_option_id;
                    return (
                      <div
                        key={opt.id}
                        className={`flex items-start gap-2.5 rounded-xl p-3 text-sm ${
                          isCorrect
                            ? "bg-secondary-container/30 ring-1 ring-secondary/50"
                            : "bg-surface-container-low"
                        }`}
                      >
                        <span
                          className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-xs font-bold ${
                            isCorrect
                              ? "bg-secondary text-on-secondary"
                              : "bg-surface-container-highest text-on-surface-variant"
                          }`}
                        >
                          {opt.id}
                        </span>
                        <span className="flex-1 text-xs leading-relaxed text-on-surface">
                          {opt.text}
                        </span>
                        {isCorrect && (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-secondary" />
                        )}
                      </div>
                    );
                  })}
                </div>

                {/* Explanation & Citations toggle */}
                <div className="border-t border-outline-variant/25 pt-3">
                  <button
                    type="button"
                    onClick={() => toggleExpand(q.id)}
                    className="flex w-full items-center justify-between text-xs font-semibold text-primary hover:underline cursor-pointer"
                  >
                    <span className="flex items-center gap-1.5">
                      <BookOpen className="h-4 w-4" />
                      <span>
                        Giải thích, phân tích đáp án nhiễu & {q.source_refs.length}{" "}
                        trích dẫn nguồn
                      </span>
                    </span>
                    {expanded ? (
                      <ChevronUp className="h-4 w-4" />
                    ) : (
                      <ChevronDown className="h-4 w-4" />
                    )}
                  </button>

                  {expanded && (
                    <div className="mt-3 space-y-3 text-xs">
                      <div className="rounded-xl bg-surface-container-low p-3">
                        <p className="font-bold text-on-surface">Giải thích:</p>
                        <p className="mt-1 leading-relaxed text-on-surface-variant">
                          {q.explanation}
                        </p>
                      </div>

                      {q.evidence_quote && (
                        <div className="rounded-xl border-l-4 border-tertiary bg-tertiary-fixed/40 p-3">
                          <p className="flex items-center gap-1 font-bold text-on-tertiary-fixed">
                            <Quote className="h-3.5 w-3.5" />
                            <span>Trích dẫn nguyên văn (evidence_quote):</span>
                          </p>
                          <p className="mt-1 italic text-on-surface">
                            &ldquo;{q.evidence_quote}&rdquo;
                          </p>
                        </div>
                      )}

                      {q.distractor_rationales &&
                        q.distractor_rationales.length > 0 && (
                          <div className="space-y-1.5">
                            <p className="font-bold text-on-surface">
                              Vì sao các phương án nhiễu sai:
                            </p>
                            {q.distractor_rationales.map((item) => (
                              <div
                                key={item.option_id}
                                className="flex items-start gap-2 rounded-lg bg-surface-container-low p-2.5"
                              >
                                <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-error" />
                                <p className="text-on-surface-variant">
                                  <strong className="text-error">
                                    Phương án {item.option_id}:
                                  </strong>{" "}
                                  {item.rationale}
                                </p>
                              </div>
                            ))}
                          </div>
                        )}

                      {q.source_refs.length > 0 && (
                        <div className="space-y-1.5">
                          <p className="font-bold text-on-surface">
                            Nguồn tham chiếu (source_refs):
                          </p>
                          {q.source_refs.map((ref, idx) => (
                            <div
                              key={`${ref.doc_id}-${idx}`}
                              className="rounded-lg border border-outline-variant/30 bg-surface-container-lowest p-2.5"
                            >
                              <p className="font-semibold text-primary">
                                {ref.file_name}
                                {ref.page !== null ? ` · Trang ${ref.page}` : ""}
                              </p>
                              <p className="mt-1 text-on-surface-variant">
                                {ref.snippet}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
