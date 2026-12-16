"use client";

import React, { useCallback, useEffect, useState } from "react";
import { api, QuizForgeApiError } from "@/lib/api";
import { getOrCreateLearnerId } from "@/lib/telemetry";
import {
  type BloomAccess,
  type Course,
  type DiagnosticResult,
  type DiagnosticSession,
  type DocumentRecord,
  type ExamBlueprintItem,
  type ExamCoverage,
  type HealthData,
  type LearnerProfile,
  type OptionId,
  type TargetMCQuestion,
} from "@/lib/types";
import { AppShell, type AppTab } from "@/components/AppShell";
import { AssistantView } from "@/components/AssistantView";
import { CreateCourseModal } from "@/components/CreateCourseModal";
import { ExamView } from "@/components/ExamView";
import { ResultsView } from "@/components/ResultsView";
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

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<QuizForgeApiError | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);
  const [deletingDocId, setDeletingDocId] = useState<string | null>(null);

  const [learnerId, setLearnerId] = useState("local-learner");
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [profileLoading, setProfileLoading] = useState(false);

  const [examSession, setExamSession] = useState<DiagnosticSession | null>(null);
  const [examStarting, setExamStarting] = useState(false);
  const [examSubmitting, setExamSubmitting] = useState(false);
  const [examError, setExamError] = useState<QuizForgeApiError | null>(null);
  const [examCoverage, setExamCoverage] = useState<ExamCoverage | null>(null);
  const [examBlueprint, setExamBlueprint] = useState<ExamBlueprintItem[]>([]);
  const [examAccess, setExamAccess] = useState<BloomAccess | null>(null);
  const [examResult, setExamResult] = useState<DiagnosticResult | null>(null);

  const refreshCourseData = useCallback(async (courseId: string) => {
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
          prev && cs.some((course) => course.id === prev) ? prev : cs[0].id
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
    setLearnerId(getOrCreateLearnerId());
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    if (!selectedCourseId) {
      setDocuments([]);
      setQuestions([]);
      setProfile(null);
      setExamSession(null);
      setExamResult(null);
      setExamError(null);
      setExamCoverage(null);
      setExamBlueprint([]);
      setExamAccess(null);
      return;
    }
    setExamSession(null);
    setExamResult(null);
    setExamError(null);
    setExamCoverage(null);
    setExamBlueprint([]);
    setExamAccess(null);
    setUploadError(null);
    setUploadSuccess(null);
    void refreshCourseData(selectedCourseId);
    void refreshProfile(selectedCourseId, learnerId);
  }, [selectedCourseId, learnerId, refreshCourseData, refreshProfile]);

  const selectedCourse =
    courses.find((course) => course.id === selectedCourseId) || null;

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

  const handleDeleteDocument = async (docId: string) => {
    if (!selectedCourseId) return;
    const target = documents.find((doc) => doc.doc_id === docId);
    const label = target?.file_name ?? docId;
    const confirmed =
      typeof window === "undefined" ||
      window.confirm(
        `Xóa tài liệu "${label}"? Nội dung đã lập chỉ mục và các câu hỏi sinh từ tài liệu này cũng bị xóa; bạn sẽ cần tải lại file nếu muốn dùng tiếp.`
      );
    if (!confirmed) return;

    setDeletingDocId(docId);
    setUploadError(null);
    setUploadSuccess(null);
    try {
      const result = await api.deleteDocument(selectedCourseId, docId);
      setDocuments((prev) => prev.filter((doc) => doc.doc_id !== docId));
      setUploadSuccess(
        result.questions_deleted > 0
          ? `Đã xóa "${label}" khỏi học phần và dọn ${result.questions_deleted} câu hỏi liên quan.`
          : `Đã xóa "${label}" khỏi học phần.`
      );
      void refreshCourseData(selectedCourseId);
    } catch (err) {
      setUploadError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(500, "DELETE_ERROR", "Lỗi khi xóa tài liệu.")
      );
    } finally {
      setDeletingDocId(null);
    }
  };

  const handleStartExam = async () => {
    const courseId = selectedCourseId;
    if (!courseId) return;
    setExamStarting(true);
    setExamError(null);
    setExamSession(null);
    setExamResult(null);
    setExamCoverage(null);
    setExamBlueprint([]);
    setExamAccess(null);
    try {
      const created = await api.createExam(courseId, {
        learner_id: learnerId,
      });
      setExamSession(created.session);
      setExamCoverage(created.coverage);
      setExamBlueprint(created.blueprint);
      setExamAccess(created.access);
      setActiveTab("exam");
      // Secondary refreshes must not surface as "cannot create exam" errors
      // after the exam session already exists.
      void Promise.allSettled([
        api.listQuestions(courseId),
        api.getHealth(),
      ]).then(([questionsResult, healthResult]) => {
        if (questionsResult.status === "fulfilled") {
          setQuestions(questionsResult.value);
        }
        if (healthResult.status === "fulfilled") {
          setHealth(healthResult.value);
        }
      });
      void refreshProfile(courseId, learnerId);
    } catch (err) {
      setExamError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(
              500,
              "EXAM_ERROR",
              "Không thể tạo đề kiểm tra."
            )
      );
      setActiveTab("exam");
    } finally {
      setExamStarting(false);
    }
  };

  const handleAnswerExam = async (
    questionId: string,
    optionId: OptionId | null
  ) => {
    if (!examSession) return;
    setExamSubmitting(true);
    setExamError(null);
    try {
      const updated = await api.answerDiagnostic(examSession.session_id, {
        question_id: questionId,
        selected_option_id: optionId,
      });
      setExamSession(updated);
      if (updated.result) {
        setExamResult(updated.result);
        if (selectedCourseId) {
          void refreshProfile(selectedCourseId, learnerId);
          void refreshCourseData(selectedCourseId);
        }
      }
    } catch (err) {
      setExamError(
        err instanceof QuizForgeApiError
          ? err
          : new QuizForgeApiError(
              500,
              "DIAGNOSTIC_ERROR",
              "Không thể ghi nhận câu trả lời."
            )
      );
    } finally {
      setExamSubmitting(false);
    }
  };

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
        questionCount={questions.length}
      >
        {activeTab === "workspace" && (
          <WorkspaceView
            course={selectedCourse}
            health={health}
            documents={documents}
            questionCount={questions.length}
            profile={profile}
            onOpenCreateCourse={() => setCreateModalOpen(true)}
            onUploadFile={handleUploadFile}
            uploading={uploading}
            uploadError={uploadError}
            uploadSuccess={uploadSuccess}
            onDeleteDocument={handleDeleteDocument}
            deletingDocId={deletingDocId}
            onStartExam={handleStartExam}
            examStarting={examStarting}
            examError={examError}
            lastCoverage={examCoverage}
            onOpenResults={() => setActiveTab("results")}
          />
        )}

        {activeTab === "exam" && (
          <ExamView
            course={selectedCourse}
            profile={profile}
            session={examSession}
            coverage={examCoverage}
            blueprint={examBlueprint}
            access={examAccess}
            starting={examStarting}
            submitting={examSubmitting}
            profileLoading={profileLoading}
            error={examError}
            onStart={handleStartExam}
            onAnswer={handleAnswerExam}
            onOpenWorkspace={() => setActiveTab("workspace")}
            onOpenResults={() => setActiveTab("results")}
          />
        )}

        {activeTab === "results" && (
          <ResultsView
            course={selectedCourse}
            profile={profile}
            latestResult={examResult}
            loading={profileLoading}
            startingExam={examStarting}
            onStartExam={handleStartExam}
            onOpenWorkspace={() => setActiveTab("workspace")}
            onOpenExam={() => setActiveTab("exam")}
          />
        )}

        {activeTab === "assistant" && (
          <AssistantView
            course={selectedCourse}
            documents={documents}
            learnerId={learnerId}
            onOpenWorkspace={() => setActiveTab("workspace")}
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
