"use client";

import React, { useCallback, useEffect, useState } from "react";
import { api, QuizForgeApiError } from "@/lib/api";
import {
  getOrCreateLearnerId,
  loadAttempts,
  loadCustomTopics,
  saveAttempts,
  saveCustomTopics,
} from "@/lib/telemetry";
import {
  countBatchShortfall,
  mergeQuestionBatch,
  replaceQuestionInList,
  usableQuestions,
} from "@/lib/generationBatch";
import {
  BLOOM_META,
  type Course,
  type DiagnosticSession,
  type DocumentRecord,
  type GenerateQuestionsRequest,
  type GenerateQuestionsResponse,
  type HealthData,
  type LearnerProfile,
  type LocalAttemptRecord,
  type OptionId,
  type PracticeMode,
  type Recommendation,
  type RetrievalResult,
  type TargetMCQuestion,
} from "@/lib/types";
import { AppShell, type AppTab } from "@/components/AppShell";
import { CreateCourseModal } from "@/components/CreateCourseModal";
import { DiagnosticView } from "@/components/DiagnosticView";
import {
  HistoryView,
  MasteryView,
} from "@/components/MasteryAndHistoryViews";
import { QuestionBankView } from "@/components/QuestionBankView";
import { QuizAndCitationView } from "@/components/QuizAndCitationView";
import { WorkspaceView } from "@/components/WorkspaceView";

type GenerationSettings = Omit<GenerateQuestionsRequest, "count">;

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<AppTab>("workspace");
  const [health, setHealth] = useState<HealthData | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [courses, setCourses] = useState<Course[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string | null>(null);
  const [createModalOpen, setCreateModalOpen] = useState(false);

  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [questions, setQuestions] = useState<TargetMCQuestion[]>([]);
  const [loadingQuestions, setLoadingQuestions] = useState(false);

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<QuizForgeApiError | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<RetrievalResult | null>(null);
  const [searchError, setSearchError] = useState<QuizForgeApiError | null>(null);

  const [generating, setGenerating] = useState(false);
  const [generationResult, setGenerationResult] =
    useState<GenerateQuestionsResponse | null>(null);
  const [generationError, setGenerationError] =
    useState<QuizForgeApiError | null>(null);
  // The batch the learner just generated. Practice started from the result
  // card/preview must use exactly this set, not the whole (mixed) bank.
  const [generationBatch, setGenerationBatch] = useState<TargetMCQuestion[]>([]);
  const [generationTarget, setGenerationTarget] = useState(0);
  const [generationSettings, setGenerationSettings] =
    useState<GenerationSettings | null>(null);

  const [reviewingId, setReviewingId] = useState<string | null>(null);
  const [reviewError, setReviewError] = useState<QuizForgeApiError | null>(null);

  const [customTopics, setCustomTopics] = useState<string[]>([]);
  const [attempts, setAttempts] = useState<LocalAttemptRecord[]>([]);

  // Backend learner profile + adaptive diagnostic session
  const [learnerId, setLearnerId] = useState("local-learner");
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [profileLoading, setProfileLoading] = useState(false);
  const [diagnosticSession, setDiagnosticSession] =
    useState<DiagnosticSession | null>(null);
  const [diagnosticStarting, setDiagnosticStarting] = useState(false);
  const [diagnosticSubmitting, setDiagnosticSubmitting] = useState(false);
  const [diagnosticError, setDiagnosticError] =
    useState<QuizForgeApiError | null>(null);

  // Active Practice / Citation Split-Screen session
  const [practiceSession, setPracticeSession] = useState<{
    questions: TargetMCQuestion[];
    mode: PracticeMode;
    inspectOnly: boolean;
  } | null>(null);

  const refreshCourseData = useCallback(async (courseId: string) => {
    setLoadingQuestions(true);
    try {
      const [docs, qs] = await Promise.all([
        api.listDocuments(courseId),
        api.listQuestions(courseId),
      ]);
      setDocuments(docs);
      setQuestions(qs);
    } catch {
      setDocuments([]);
      setQuestions([]);
    } finally {
      setLoadingQuestions(false);
    }
  }, []);

  const refreshProfile = useCallback(
    async (courseId: string, learner: string) => {
      setProfileLoading(true);
      try {
        const next = await api.getLearnerProfile(courseId, learner);
        setProfile(next);
      } catch {
        setProfile(null);
      } finally {
        setProfileLoading(false);
      }
    },
    []
  );

  const bootstrap = useCallback(async () => {
    try {
      const [h, cs] = await Promise.all([api.getHealth(), api.listCourses()]);
      setHealth(h);
      setHealthError(null);
      setCourses(cs);
      if (cs.length > 0) {
        setSelectedCourseId((prev) =>
          prev && cs.some((c) => c.id === prev) ? prev : cs[0].id
        );
      }
    } catch (err) {
      setHealth(null);
      setHealthError(
        err instanceof QuizForgeApiError
          ? err.message
          : "Không kết nối được backend FastAPI."
      );
    }
  }, []);

  useEffect(() => {
    setAttempts(loadAttempts());
    setLearnerId(getOrCreateLearnerId());
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    if (!selectedCourseId) {
      setDocuments([]);
      setQuestions([]);
      setCustomTopics([]);
      setProfile(null);
      setDiagnosticSession(null);
      setDiagnosticError(null);
      return;
    }
    setCustomTopics(loadCustomTopics(selectedCourseId));
    setSearchResult(null);
    setGenerationResult(null);
    setGenerationBatch([]);
    setGenerationTarget(0);
    setGenerationSettings(null);
    setUploadError(null);
    setUploadSuccess(null);
    setDiagnosticSession(null);
    setDiagnosticError(null);
    void refreshCourseData(selectedCourseId);
    void refreshProfile(selectedCourseId, learnerId);
  }, [selectedCourseId, learnerId, refreshCourseData, refreshProfile]);

  const selectedCourse =
    courses.find((c) => c.id === selectedCourseId) || null;

  const handleCreateCourse = async (name: string, description: string) => {
    const created = await api.createCourse(name, description);
    setCourses((prev) => [...prev, created]);
    setSelectedCourseId(created.id);
    setActiveTab("workspace");
  };

  const handleUploadFile = async (file: File) => {
    let courseId = selectedCourseId;
    setUploading(true);
    setUploadError(null);
    setUploadSuccess(null);
    try {
      if (!courseId) {
        const baseName =
          file.name.replace(/\.[^/.]+$/, "").replace(/[-_]/g, " ").trim() ||
          "Học phần mới";
        const created = await api.createCourse(
          baseName,
          `Tự động tạo từ tài liệu ${file.name}`
        );
        setCourses((prev) => [...prev, created]);
        setSelectedCourseId(created.id);
        courseId = created.id;
      }
      const record = await api.uploadDocument(courseId, file);
      setDocuments((prev) => [...prev, record]);
      setUploadSuccess(
        `Đã lập chỉ mục "${record.file_name}" (${record.page_count} trang, ${record.chunk_count} đoạn trích).`
      );
      void refreshCourseData(courseId);
    } catch (err) {
      setUploadError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(500, "UPLOAD_ERROR", "Lỗi khi tải tài liệu.")
      );
    } finally {
      setUploading(false);
    }
  };

  const handleSearch = async (queryText: string) => {
    if (!selectedCourseId || !queryText.trim()) return;
    setSearching(true);
    setSearchError(null);
    try {
      const res = await api.searchCourse(
        selectedCourseId,
        queryText.trim(),
        5,
        1
      );
      setSearchResult(res);
    } catch (err) {
      setSearchError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(500, "SEARCH_ERROR", "Lỗi truy xuất RAG.")
      );
    } finally {
      setSearching(false);
    }
  };

  const handleGenerate = async (req: GenerateQuestionsRequest) => {
    if (!selectedCourseId) return;
    setGenerating(true);
    setGenerationError(null);
    setGenerationResult(null);
    const { count: requestedCount, ...settings } = req;
    try {
      const res = await api.generateQuestions(selectedCourseId, req);
      setGenerationResult(res);
      setGenerationBatch(res.questions);
      setGenerationTarget(requestedCount);
      setGenerationSettings(settings);
      const [qs, h] = await Promise.all([
        api.listQuestions(selectedCourseId),
        api.getHealth(),
      ]);
      setQuestions(qs);
      setHealth(h);
    } catch (err) {
      setGenerationError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(
              500,
              "GENERATION_ERROR",
              "Không thể sinh câu hỏi."
            )
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleRefillGeneration = async () => {
    if (!selectedCourseId || !generationSettings) return;
    const missing = countBatchShortfall(generationTarget, generationBatch);
    if (missing <= 0) return;
    setGenerating(true);
    setGenerationError(null);
    try {
      const res = await api.generateQuestions(selectedCourseId, {
        ...generationSettings,
        count: missing,
      });
      setGenerationResult(res);
      setGenerationBatch((prev) => mergeQuestionBatch(prev, res.questions));
      const [qs, h] = await Promise.all([
        api.listQuestions(selectedCourseId),
        api.getHealth(),
      ]);
      setQuestions(qs);
      setHealth(h);
    } catch (err) {
      setGenerationError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(
              500,
              "GENERATION_ERROR",
              "Không thể sinh bù câu hỏi."
            )
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleReviewQuestion = async (
    questionId: string,
    status: "accepted" | "rejected"
  ) => {
    setReviewingId(questionId);
    setReviewError(null);
    try {
      const updated = await api.reviewQuestion(questionId, status);
      setQuestions((prev) => replaceQuestionInList(prev, updated));
      setGenerationBatch((prev) => replaceQuestionInList(prev, updated));
      setPracticeSession((prev) =>
        prev
          ? {
              ...prev,
              questions: replaceQuestionInList(prev.questions, updated),
            }
          : null
      );
    } catch (err) {
      setReviewError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(
              500,
              "REVIEW_ERROR",
              "Không thể cập nhật trạng thái duyệt."
            )
      );
    } finally {
      setReviewingId(null);
    }
  };

  const handleStartPractice = (
    subset: TargetMCQuestion[],
    mode: PracticeMode,
    inspectOnly = false
  ) => {
    // Rejected questions stay visible in the bank for review, but they must
    // never be mixed into a practice session. Inspect-only is the exception:
    // it is how a reviewer opens a rejected question's evidence.
    const playable = inspectOnly ? subset : usableQuestions(subset);
    if (playable.length === 0) return;
    let ordered = [...playable];
    if (mode === "remedial") {
      ordered.sort(
        (a, b) =>
          BLOOM_META[a.bloom_level].order - BLOOM_META[b.bloom_level].order
      );
    }
    setPracticeSession({ questions: ordered, mode, inspectOnly });
  };

  const handleStartDiagnostic = async () => {
    if (!selectedCourseId) return;
    setDiagnosticStarting(true);
    setDiagnosticError(null);
    try {
      let pool = usableQuestions(await api.listQuestions(selectedCourseId));

      // The entry test is the first thing a learner should be able to do after
      // uploading. When the bank is still too small, generate a short pool
      // instead of sending them back to the workspace to figure it out. The
      // quality gate can reject some drafts, so retry a couple of times before
      // giving up: a single round is not guaranteed to reach 4 accepted items.
      let rounds = 0;
      while (pool.length < 4 && rounds < 3) {
        rounds += 1;
        const count = Math.min(10, Math.max(4, 6 - pool.length));
        await api.generateQuestions(selectedCourseId, {
          count,
          bloom_level: "understand",
          difficulty: "medium",
          language: "vi",
        });
        const [freshQuestions, freshHealth] = await Promise.all([
          api.listQuestions(selectedCourseId),
          api.getHealth(),
        ]);
        setQuestions(freshQuestions);
        setHealth(freshHealth);
        const freshPool = usableQuestions(freshQuestions);
        if (freshPool.length <= pool.length) break;
        pool = freshPool;
      }

      if (pool.length < 4) {
        throw new QuizForgeApiError(
          422,
          "DIAGNOSTIC_NOT_READY",
          `Kho hiện có ${pool.length} câu hỏi dùng được, cần ít nhất 4 câu để tạo bài kiểm tra.`
        );
      }

      const session = await api.startDiagnostic(selectedCourseId, {
        learner_id: learnerId,
        question_count: 8,
      });
      setDiagnosticSession(session);
      setActiveTab("diagnostic");
    } catch (err) {
      setDiagnosticError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(
              500,
              "DIAGNOSTIC_ERROR",
              "Không thể tạo bài kiểm tra đầu vào."
            )
      );
      setActiveTab("diagnostic");
    } finally {
      setDiagnosticStarting(false);
    }
  };

  const handleAnswerDiagnostic = async (
    questionId: string,
    optionId: OptionId | null
  ) => {
    if (!diagnosticSession) return;
    setDiagnosticSubmitting(true);
    setDiagnosticError(null);
    try {
      const updated = await api.answerDiagnostic(diagnosticSession.session_id, {
        question_id: questionId,
        selected_option_id: optionId,
      });
      setDiagnosticSession(updated);
      if (updated.result && selectedCourseId) {
        void refreshProfile(selectedCourseId, learnerId);
      }
    } catch (err) {
      setDiagnosticError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(
              500,
              "DIAGNOSTIC_ERROR",
              "Không thể ghi nhận câu trả lời."
            )
      );
    } finally {
      setDiagnosticSubmitting(false);
    }
  };

  const handlePracticeRecommendation = (recommendation: Recommendation) => {
    const wanted = new Set(recommendation.question_ids);
    const pool = usableQuestions(questions);
    const subset = pool.filter((question) => wanted.has(question.id));
    handleStartPractice(subset.length > 0 ? subset : pool, "adaptive", false);
  };

  const handleRecordAttempt = (attempt: LocalAttemptRecord) => {
    setAttempts((prev) => {
      const next = [...prev, attempt];
      saveAttempts(next);
      return next;
    });
  };

  const handleClearHistory = () => {
    setAttempts([]);
    saveAttempts([]);
  };

  const handleAddCustomTopic = (topic: string) => {
    if (!selectedCourseId) return;
    setCustomTopics((prev) => {
      if (prev.includes(topic)) return prev;
      const next = [...prev, topic];
      saveCustomTopics(selectedCourseId, next);
      return next;
    });
  };

  const handleRemoveCustomTopic = (topic: string) => {
    if (!selectedCourseId) return;
    setCustomTopics((prev) => {
      const next = prev.filter((item) => item !== topic);
      saveCustomTopics(selectedCourseId, next);
      return next;
    });
  };

  if (practiceSession) {
    return (
      <QuizAndCitationView
        courseName={selectedCourse?.name || "Học phần"}
        questions={practiceSession.questions}
        mode={practiceSession.mode}
        inspectOnly={practiceSession.inspectOnly}
        onExit={() => setPracticeSession(null)}
        onRecordAttempt={handleRecordAttempt}
        onReviewQuestion={handleReviewQuestion}
        onLoadNeighborChunks={async (q) => {
          if (!selectedCourseId) return [];
          const res = await api.searchCourse(selectedCourseId, q, 3, 2);
          return res.chunks;
        }}
      />
    );
  }

  const draftCount = questions.filter((q) => q.status === "draft").length;
  const acceptedCount = questions.filter((q) => q.status === "accepted").length;
  const practicePool = usableQuestions(questions);

  return (
    <>
      <AppShell
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        courses={courses}
        selectedCourseId={selectedCourseId}
        onSelectCourse={setSelectedCourseId}
        onOpenCreateCourse={() => setCreateModalOpen(true)}
        health={health}
        healthError={healthError}
        draftCount={draftCount}
        acceptedCount={acceptedCount}
        totalQuestions={questions.length}
        searchQuery={searchQuery}
        onSearchQueryChange={setSearchQuery}
        onRunGlobalSearch={() => {
          setActiveTab("workspace");
          void handleSearch(searchQuery);
        }}
        onStartQuickPractice={() =>
          handleStartPractice(practicePool, "adaptive", false)
        }
      >
        {activeTab === "workspace" && (
          <WorkspaceView
            course={selectedCourse}
            health={health}
            documents={documents}
            questions={questions}
            practicePool={practicePool}
            generationBatch={generationBatch}
            generationTarget={generationTarget}
            customTopics={customTopics}
            onAddCustomTopic={handleAddCustomTopic}
            onRemoveCustomTopic={handleRemoveCustomTopic}
            onOpenCreateCourse={() => setCreateModalOpen(true)}
            onUploadFile={handleUploadFile}
            uploading={uploading}
            uploadError={uploadError}
            uploadSuccess={uploadSuccess}
            searchQuery={searchQuery}
            onSearchQueryChange={setSearchQuery}
            onSearch={handleSearch}
            searching={searching}
            searchResult={searchResult}
            searchError={searchError}
            onGenerate={handleGenerate}
            generating={generating}
            generationResult={generationResult}
            generationError={generationError}
            onRefillGeneration={handleRefillGeneration}
            onGoToBank={() => setActiveTab("bank")}
            onStartPractice={(mode) =>
              handleStartPractice(practicePool, mode, false)
            }
            onStartBatchPractice={(mode) =>
              handleStartPractice(generationBatch, mode, false)
            }
            onStartDiagnostic={handleStartDiagnostic}
            onReviewQuestion={handleReviewQuestion}
            reviewingId={reviewingId}
          />
        )}

        {activeTab === "diagnostic" && (
          <DiagnosticView
            course={selectedCourse}
            profile={profile}
            session={diagnosticSession}
            availableQuestions={practicePool.length}
            starting={diagnosticStarting}
            submitting={diagnosticSubmitting}
            profileLoading={profileLoading}
            error={diagnosticError}
            onStart={handleStartDiagnostic}
            onAnswer={handleAnswerDiagnostic}
            onPracticeRecommendation={handlePracticeRecommendation}
            onOpenWorkspace={() => setActiveTab("workspace")}
          />
        )}

        {activeTab === "bank" && (
          <QuestionBankView
            courseName={selectedCourse?.name || "Chưa chọn học phần"}
            questions={questions}
            loading={loadingQuestions}
            onReview={handleReviewQuestion}
            reviewingId={reviewingId}
            reviewError={reviewError}
            onInspectQuestion={(q) =>
              handleStartPractice([q], "adaptive", true)
            }
            onPracticeQuestions={(subset) =>
              handleStartPractice(subset, "adaptive", false)
            }
          />
        )}

        {activeTab === "mastery" && (
          <MasteryView
            courseId={selectedCourseId}
            courseName={selectedCourse?.name || "Tất cả học phần"}
            attempts={attempts}
            profile={profile}
            onPracticeWeakest={() =>
              handleStartPractice(practicePool, "remedial", false)
            }
            onClearHistory={handleClearHistory}
          />
        )}

        {activeTab === "history" && (
          <HistoryView
            courseId={selectedCourseId}
            attempts={attempts}
            questions={questions}
            onInspectQuestion={(q) =>
              handleStartPractice([q], "adaptive", true)
            }
            onClearHistory={handleClearHistory}
          />
        )}
      </AppShell>

      <CreateCourseModal
        open={createModalOpen}
        onClose={() => setCreateModalOpen(false)}
        onCreate={handleCreateCourse}
      />
    </>
  );
}
