"use client";

import React, { useMemo, useState } from "react";
import {
  Brain,
  CheckCircle2,
  Clock,
  Info,
  Play,
  RotateCcw,
  Trash2,
  TrendingUp,
  XCircle,
} from "lucide-react";
import { computeMasteryOverview } from "@/lib/telemetry";
import {
  BLOOM_META,
  LEARNER_LEVEL_META,
  type LearnerProfile,
  type LocalAttemptRecord,
  type TargetMCQuestion,
} from "@/lib/types";

interface MasteryViewProps {
  courseId: string | null;
  courseName: string;
  attempts: LocalAttemptRecord[];
  profile?: LearnerProfile | null;
  onPracticeWeakest: () => void;
  onClearHistory: () => void;
}

export function MasteryView({
  courseId,
  courseName,
  attempts,
  profile,
  onPracticeWeakest,
  onClearHistory,
}: MasteryViewProps) {
  const [filterStatus, setFilterStatus] = useState<
    "all" | "needs_review" | "mastered"
  >("all");

  const overview = useMemo(
    () => computeMasteryOverview(attempts, courseId || undefined),
    [attempts, courseId]
  );

  // The adaptive diagnostic writes real mastery to the backend profile;
  // practice sessions still live in localStorage. Prefer the backend profile
  // when it has data so this screen cannot disagree with the test result.
  const hasProfile = Boolean(profile?.assessed && profile.topics.length > 0);
  const profileMasteryPct = hasProfile
    ? Math.round((profile?.overall_mastery ?? 0) * 100)
    : 0;
  const visibleProfileTopics = useMemo(() => {
    const topics = profile?.topics ?? [];
    if (filterStatus === "all") return topics;
    if (filterStatus === "needs_review") {
      return topics.filter((t) => t.mastery < 0.75);
    }
    return topics.filter((t) => t.mastery >= 0.75);
  }, [profile?.topics, filterStatus]);

  const visibleTopics = useMemo(() => {
    if (filterStatus === "all") return overview.topics;
    if (filterStatus === "needs_review") {
      return overview.topics.filter((t) => t.accuracyPct < 75);
    }
    return overview.topics.filter((t) => t.accuracyPct >= 75);
  }, [overview.topics, filterStatus]);

  return (
    <div className="space-y-6">
      {/* Header + Preservation Notice */}
      <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-headline text-2xl font-bold text-on-surface">
              Bản đồ năng lực
            </h1>
            <span className="rounded-full bg-primary-fixed px-2.5 py-0.5 text-xs font-semibold text-primary">
              Giữ lại từ Stitch · Student Model
            </span>
          </div>
          <p className="mt-1 text-sm text-on-surface-variant">
            Trực quan hóa mức thành thạo theo thang Bloom cho học phần{" "}
            <strong>{courseName}</strong>.
          </p>
        </div>

        {attempts.length > 0 && (
          <button
            type="button"
            onClick={onClearHistory}
            className="inline-flex items-center gap-1.5 self-start rounded-xl bg-surface-container-high px-3.5 py-2 text-xs font-semibold text-on-surface-variant hover:bg-error-container hover:text-on-error-container transition-colors cursor-pointer"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>Xóa dữ liệu cục bộ</span>
          </button>
        )}
      </div>

      {/* Data sources: diagnostic profile (backend) + practice (local) */}
      <div className="flex items-start gap-3 rounded-2xl border border-primary/20 bg-primary-fixed/35 p-4 text-xs text-on-surface">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <p className="leading-relaxed">
          <strong>Nguồn dữ liệu:</strong> mức thành thạo lấy từ bài{" "}
          <strong>Kiểm tra đầu vào</strong> qua{" "}
          <code>GET /api/courses/&#123;id&#125;/profile</code>. Các phiên{" "}
          <strong>Luyện tập</strong> vẫn được tính riêng trên trình duyệt (
          <code>localStorage</code>) và không ghi đè kết quả kiểm tra.
        </p>
      </div>

      {/* Diagnostic profile summary (backend truth) */}
      {hasProfile ? (
        <section className="rounded-2xl border border-secondary/30 bg-surface-container-lowest p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-headline text-lg font-bold text-on-surface">
                Kết quả kiểm tra đầu vào
              </h2>
              <p className="text-xs text-on-surface-variant">
                {profile?.answered ?? 0} câu · {profile?.sessions ?? 0} phiên ·
                độ tin cậy {Math.round((profile?.confidence ?? 0) * 100)}%
              </p>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                LEARNER_LEVEL_META[profile?.level ?? "unknown"].badgeClass
              }`}
            >
              {LEARNER_LEVEL_META[profile?.level ?? "unknown"].label}
            </span>
          </div>
          <div className="space-y-3">
            {profile?.topics.map((topic) => (
              <div key={topic.topic_id} className="space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-on-surface">
                    {topic.name}
                  </span>
                  <span className="text-on-surface-variant">
                    {Math.round(topic.mastery * 100)}% · {topic.correct}/
                    {topic.attempts} câu
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${
                      LEARNER_LEVEL_META[topic.level].barClass
                    }`}
                    style={{ width: `${Math.round(topic.mastery * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          {profile?.recommendation && (
            <div className="rounded-xl bg-primary-fixed/40 p-3 text-xs text-on-surface">
              <strong>{profile.recommendation.title}</strong>
              <p className="mt-0.5 text-on-surface-variant">
                {profile.recommendation.reason}
              </p>
            </div>
          )}
        </section>
      ) : (
        <div className="rounded-xl bg-surface-container-low p-4 text-xs text-on-surface-variant">
          Chưa có kết quả kiểm tra đầu vào cho học phần này. Mở tab{" "}
          <strong>Kiểm tra đầu vào</strong> để xác định chủ đề mạnh/yếu trước
          khi luyện tập.
        </div>
      )}

      {/* Row 1: 3 KPI Cards */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-on-surface-variant">
              Mức độ thành thạo chung
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-secondary-fixed px-2 py-0.5 text-[11px] font-semibold text-on-secondary-container">
              <TrendingUp className="h-3 w-3" />
              Thực tế
            </span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="font-headline text-4xl font-bold text-primary">
              {hasProfile ? profileMasteryPct : overview.overallAccuracyPct}%
            </span>
            <span className="text-xs font-medium text-secondary">
              {hasProfile
                ? `${profile?.answered ?? 0} câu kiểm tra đầu vào`
                : `${overview.correctCount}/${overview.totalAttempts} câu đúng`}
            </span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
            <div
              className="h-full rounded-full bg-primary transition-all duration-500"
              style={{
                width: `${hasProfile ? profileMasteryPct : overview.overallAccuracyPct}%`,
              }}
            />
          </div>
        </div>

        <div className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-on-surface-variant">
              Tầng tư duy cao nhất
            </span>
            <span className="rounded-full bg-surface-container-high px-2 py-0.5 text-[11px] font-semibold text-primary">
              Thang Bloom
            </span>
          </div>
          <p className="font-headline text-xl font-bold text-on-surface">
            {overview.highestMasteredBloom}
          </p>
          <div className="grid grid-cols-6 gap-1.5 pt-1">
            {overview.bloomStats.map((b) => (
              <div key={b.level} className="space-y-1 text-center">
                <div className="h-2 overflow-hidden rounded-full bg-surface-container-high">
                  <div
                    className={`h-full rounded-full ${
                      b.accuracyPct >= 70 ? "bg-secondary" : "bg-primary"
                    }`}
                    style={{ width: `${b.accuracyPct}%` }}
                  />
                </div>
                <span className="block truncate text-[10px] text-on-surface-variant">
                  {b.label}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-on-surface-variant">
              Câu hỏi đã luyện tập
            </span>
            <Brain className="h-5 w-5 text-primary" />
          </div>
          <div className="flex items-baseline gap-2">
            <span className="font-headline text-4xl font-bold text-on-surface">
              {overview.totalAttempts}
            </span>
            <span className="text-sm text-on-surface-variant">lượt trả lời</span>
          </div>
          <div className="flex items-center gap-1.5 text-xs text-on-surface-variant">
            <Clock className="h-3.5 w-3.5" />
            <span>{overview.totalMinutes} phút tương tác tích lũy</span>
          </div>
        </div>
      </section>

      {/* Topic Breakdown */}
      <section className="rounded-2xl bg-surface-container-lowest p-6 shadow-sm space-y-4">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <h2 className="font-headline text-lg font-bold text-on-surface">
              Chi tiết theo tài liệu / chủ đề
            </h2>
            <p className="text-xs text-on-surface-variant">
              {hasProfile
                ? "Tổng hợp từ bài kiểm tra đầu vào (backend)"
                : "Tự động tổng hợp sau mỗi câu trả lời trong phiên luyện tập"}
            </p>
          </div>
          <div className="flex items-center gap-1 rounded-lg bg-surface-container-low p-1 text-xs">
            {(
              [
                { id: "all", label: "Tất cả" },
                { id: "needs_review", label: "Cần củng cố" },
                { id: "mastered", label: "Thành thạo" },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setFilterStatus(f.id)}
                className={`rounded-md px-2.5 py-1 font-semibold cursor-pointer ${
                  filterStatus === f.id
                    ? "bg-surface-container-lowest text-on-surface shadow-xs"
                    : "text-on-surface-variant"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        {hasProfile ? (
          visibleProfileTopics.length === 0 ? (
            <div className="rounded-xl bg-surface-container-low p-6 text-center text-xs text-on-surface-variant">
              Không có chủ đề nào khớp bộ lọc hiện tại.
            </div>
          ) : (
            <div className="divide-y divide-surface-container">
              {visibleProfileTopics.map((topic) => (
                <div key={topic.topic_id} className="py-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-on-surface">
                          {topic.name}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                            LEARNER_LEVEL_META[topic.level].badgeClass
                          }`}
                        >
                          {LEARNER_LEVEL_META[topic.level].label}
                        </span>
                      </div>
                      <p className="text-xs text-on-surface-variant">
                        {topic.correct}/{topic.attempts} câu đúng từ bài kiểm
                        tra đầu vào
                      </p>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-headline text-lg font-bold text-primary">
                        {Math.round(topic.mastery * 100)}%
                      </span>
                      {topic.mastery < 0.75 && (
                        <button
                          type="button"
                          onClick={onPracticeWeakest}
                          className="inline-flex items-center gap-1 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-on-primary hover:bg-primary-container cursor-pointer"
                        >
                          <Play className="h-3 w-3" />
                          <span>Luyện ngay</span>
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${
                        LEARNER_LEVEL_META[topic.level].barClass
                      }`}
                      style={{ width: `${Math.round(topic.mastery * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )
        ) : visibleTopics.length === 0 ? (
          <div className="rounded-xl bg-surface-container-low p-6 text-center text-xs text-on-surface-variant">
            Chưa có dữ liệu luyện tập nào. Hãy vào mục{" "}
            <strong>Không gian học</strong> hoặc <strong>Kho câu hỏi</strong>{" "}
            và bấm <strong>Luyện tập ngay</strong> để xem biểu đồ năng lực thực
            tế.
          </div>
        ) : (
          <div className="divide-y divide-surface-container">
            {visibleTopics.map((topic) => (
              <div key={topic.topic} className="py-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-on-surface">
                        {topic.topic}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          topic.status === "mastered"
                            ? "bg-secondary-fixed text-on-secondary-container"
                            : topic.status === "progressing"
                            ? "bg-primary-fixed text-primary"
                            : "bg-error-container text-on-error-container"
                        }`}
                      >
                        {topic.status === "mastered"
                          ? "Thành thạo"
                          : topic.status === "progressing"
                          ? "Đang tiến bộ"
                          : "Cần củng cố"}
                      </span>
                    </div>
                    <p className="text-xs text-on-surface-variant">
                      {topic.correct}/{topic.attempts} câu đúng · Bloom gần
                      nhất: {BLOOM_META[topic.dominantBloom].label}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-headline text-lg font-bold text-primary">
                      {topic.accuracyPct}%
                    </span>
                    {topic.accuracyPct < 75 && (
                      <button
                        type="button"
                        onClick={onPracticeWeakest}
                        className="inline-flex items-center gap-1 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-on-primary hover:bg-primary-container cursor-pointer"
                      >
                        <Play className="h-3 w-3" />
                        <span>Luyện ngay</span>
                      </button>
                    )}
                  </div>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${
                      topic.status === "mastered"
                        ? "bg-secondary"
                        : topic.status === "progressing"
                        ? "bg-primary"
                        : "bg-error"
                    }`}
                    style={{ width: `${topic.accuracyPct}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

interface HistoryViewProps {
  courseId: string | null;
  attempts: LocalAttemptRecord[];
  questions: TargetMCQuestion[];
  onInspectQuestion: (question: TargetMCQuestion) => void;
  onClearHistory: () => void;
}

export function HistoryView({
  courseId,
  attempts,
  questions,
  onInspectQuestion,
  onClearHistory,
}: HistoryViewProps) {
  const scopedAttempts = useMemo(() => {
    const list = courseId
      ? attempts.filter((a) => a.course_id === courseId)
      : attempts;
    return [...list].reverse();
  }, [attempts, courseId]);

  const questionMap = useMemo(() => {
    const map = new Map<string, TargetMCQuestion>();
    for (const q of questions) map.set(q.id, q);
    return map;
  }, [questions]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-headline text-2xl font-bold text-on-surface">
              Lịch sử luyện tập
            </h1>
            <span className="rounded-full bg-primary-fixed px-2.5 py-0.5 text-xs font-semibold text-primary">
              Giữ lại từ Stitch · Attempt Log
            </span>
          </div>
          <p className="mt-1 text-sm text-on-surface-variant">
            Theo dõi từng lượt trả lời (`AttemptRecord`) để ôn lại câu sai kèm
            trích dẫn nguồn.
          </p>
        </div>

        {scopedAttempts.length > 0 && (
          <button
            type="button"
            onClick={onClearHistory}
            className="inline-flex items-center gap-1.5 rounded-xl bg-surface-container-high px-3.5 py-2 text-xs font-semibold text-on-surface-variant hover:bg-error-container hover:text-on-error-container cursor-pointer"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>Đặt lại lịch sử</span>
          </button>
        )}
      </div>

      {scopedAttempts.length === 0 ? (
        <div className="rounded-2xl bg-surface-container-lowest p-10 text-center shadow-sm">
          <Clock className="mx-auto mb-3 h-8 w-8 text-outline" />
          <p className="font-headline text-base font-semibold text-on-surface">
            Chưa có lượt làm bài nào
          </p>
          <p className="mt-1 text-xs text-on-surface-variant">
            Các câu trả lời của bạn trong chế độ Luyện tập sẽ hiển thị tại đây.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {scopedAttempts.map((item) => {
            const linkedQuestion = questionMap.get(item.question_id);
            return (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-surface-container-lowest p-4 shadow-sm"
              >
                <div className="flex min-w-0 items-start gap-3">
                  {item.is_correct ? (
                    <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-secondary" />
                  ) : (
                    <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-error" />
                  )}
                  <div className="min-w-0 space-y-1">
                    <p className="truncate text-sm font-semibold text-on-surface">
                      {linkedQuestion?.question || `Câu hỏi ${item.question_id}`}
                    </p>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-on-surface-variant">
                      <span>
                        Chọn:{" "}
                        <strong>
                          {item.dont_know
                            ? "Bỏ qua"
                            : item.selected_option_id || "—"}
                        </strong>{" "}
                        / Đáp án: <strong>{item.correct_option_id}</strong>
                      </span>
                      <span>·</span>
                      <span>Bloom: {BLOOM_META[item.bloom_level].label}</span>
                      <span>·</span>
                      <span>{item.time_spent_seconds}s</span>
                    </div>
                  </div>
                </div>

                {linkedQuestion && (
                  <button
                    type="button"
                    onClick={() => onInspectQuestion(linkedQuestion)}
                    className="rounded-lg bg-tertiary-fixed px-3 py-1.5 text-xs font-semibold text-on-tertiary-fixed hover:bg-tertiary-fixed-dim cursor-pointer"
                  >
                    Xem lại nguồn
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
