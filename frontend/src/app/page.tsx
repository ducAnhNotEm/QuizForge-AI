"use client";

import React, { useCallback, useEffect, useState } from "react";
import { api, QuizForgeApiError } from "@/lib/api";
import {
  loadAttempts,
  loadCustomTopics,
  saveAttempts,
  saveCustomTopics,
} from "@/lib/telemetry";
import {
  BLOOM_META,
  type Course,
  type DocumentRecord,
  type GenerateQuestionsRequest,
  type GenerateQuestionsResponse,
  type HealthData,
  type LocalAttemptRecord,
  type PracticeMode,
  type RetrievalResult,
  type TargetMCQuestion,
} from "@/lib/types";
import { AppShell, type AppTab } from "@/components/AppShell";
import { CreateCourseModal } from "@/components/CreateCourseModal";
import {
  HistoryView,
  MasteryView,
} from "@/components/MasteryAndHistoryViews";
import { QuestionBankView } from "@/components/QuestionBankView";
import { QuizAndCitationView } from "@/components/QuizAndCitationView";
import { WorkspaceView } from "@/components/WorkspaceView";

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

  const [reviewingId, setReviewingId] = useState<string | null>(null);
  const [reviewError, setReviewError] = useState<QuizForgeApiError | null>(null);

  const [customTopics, setCustomTopics] = useState<string[]>([]);
  const [attempts, setAttempts] = useState<LocalAttemptRecord[]>([]);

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
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    if (!selectedCourseId) {
      setDocuments([]);
      setQuestions([]);
      setCustomTopics([]);
      return;
    }
    setCustomTopics(loadCustomTopics(selectedCourseId));
    setSearchResult(null);
    setGenerationResult(null);
    setUploadError(null);
    setUploadSuccess(null);
    void refreshCourseData(selectedCourseId);
  }, [selectedCourseId, refreshCourseData]);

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
    try {
      const res = await api.generateQuestions(selectedCourseId, req);
      setGenerationResult(res);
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

  const handleReviewQuestion = async (
    questionId: string,
    status: "accepted" | "rejected"
  ) => {
    setReviewingId(questionId);
    setReviewError(null);
    try {
      const updated = await api.reviewQuestion(questionId, status);
      setQuestions((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item))
      );
      setPracticeSession((prev) =>
        prev
          ? {
              ...prev,
              questions: prev.questions.map((item) =>
                item.id === updated.id ? updated : item
              ),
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
    if (subset.length === 0) return;
    let ordered = [...subset];
    if (mode === "remedial") {
      ordered.sort(
        (a, b) =>
          BLOOM_META[a.bloom_level].order - BLOOM_META[b.bloom_level].order
      );
    }
    setPracticeSession({ questions: ordered, mode, inspectOnly });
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
          handleStartPractice(questions, "adaptive", false)
        }
      >
        {activeTab === "workspace" && (
          <WorkspaceView
            course={selectedCourse}
            health={health}
            documents={documents}
            questions={questions}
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
            onGoToBank={() => setActiveTab("bank")}
            onStartPractice={(mode) =>
              handleStartPractice(questions, mode, false)
            }
            onReviewQuestion={handleReviewQuestion}
            reviewingId={reviewingId}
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
            onPracticeWeakest={() =>
              handleStartPractice(questions, "remedial", false)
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
