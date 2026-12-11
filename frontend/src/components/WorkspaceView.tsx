"use client";

import React, { useRef, useState } from "react";
import {
  AlertCircle,
  BookOpenCheck,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CloudUpload,
  Database,
  FileText,
  FolderPlus,
  HelpCircle,
  Layers,
  Loader2,
  Play,
  Plus,
  Search,
  Sparkles,
  Tag,
  Target,
  Timer,
  Trash2,
  XCircle,
  Zap,
} from "lucide-react";
import {
  BLOOM_META,
  DIFFICULTY_META,
  MAX_QUESTIONS_PER_BATCH,
  MAX_UPLOAD_MB,
  type BloomLevel,
  type Course,
  type DifficultyLevel,
  type DocumentRecord,
  type GenerateQuestionsRequest,
  type GenerateQuestionsResponse,
  type HealthData,
  type PracticeMode,
  type RetrievalResult,
  type TargetMCQuestion,
} from "@/lib/types";
import type { QuizForgeApiError } from "@/lib/api";
import {
  countBatchShortfall,
  usableQuestions,
} from "@/lib/generationBatch";

interface WorkspaceViewProps {
  course: Course | null;
  health: HealthData | null;
  documents: DocumentRecord[];
  questions: TargetMCQuestion[];
  /** Questions that may enter a practice session (rejected ones excluded). */
  practicePool: TargetMCQuestion[];
  /** Accepted questions returned by the generation the learner just ran. */
  generationBatch: TargetMCQuestion[];
  /** How many questions the learner asked for in that generation. */
  generationTarget: number;
  customTopics: string[];
  onAddCustomTopic: (topic: string) => void;
  onRemoveCustomTopic: (topic: string) => void;
  onOpenCreateCourse: () => void;
  onUploadFile: (file: File) => Promise<void>;
  uploading: boolean;
  uploadError: QuizForgeApiError | null;
  uploadSuccess: string | null;
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
  onSearch: (q: string) => Promise<void>;
  searching: boolean;
  searchResult: RetrievalResult | null;
  searchError: QuizForgeApiError | null;
  onGenerate: (req: GenerateQuestionsRequest) => Promise<void>;
  generating: boolean;
  generationResult: GenerateQuestionsResponse | null;
  generationError: QuizForgeApiError | null;
  onRefillGeneration: () => Promise<void>;
  onGoToBank: () => void;
  onStartPractice: (mode: PracticeMode) => void;
  onStartBatchPractice: (mode: PracticeMode) => void;
  onStartDiagnostic: () => void;
  onReviewQuestion?: (questionId: string, status: "accepted" | "rejected") => Promise<void>;
  reviewingId?: string | null;
}

const BLOOM_ORDER: BloomLevel[] = [
  "remember",
  "understand",
  "apply",
  "analyze",
  "evaluate",
  "create",
];

const DIFFICULTY_ORDER: DifficultyLevel[] = ["easy", "medium", "hard"];

export function WorkspaceView({
  course,
  health,
  documents,
  questions,
  practicePool,
  generationBatch,
  generationTarget,
  customTopics,
  onAddCustomTopic,
  onRemoveCustomTopic,
  onOpenCreateCourse,
  onUploadFile,
  uploading,
  uploadError,
  uploadSuccess,
  searchQuery,
  onSearchQueryChange,
  onSearch,
  searching,
  searchResult,
  searchError,
  onGenerate,
  generating,
  generationResult,
  generationError,
  onRefillGeneration,
  onGoToBank,
  onStartPractice,
  onStartBatchPractice,
  onStartDiagnostic,
  onReviewQuestion,
  reviewingId,
}: WorkspaceViewProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  // Generation parameters matching backend GenerateQuestionsRequest
  const [concept, setConcept] = useState("");
  const [queryOverride, setQueryOverride] = useState("");
  const [count, setCount] = useState<number>(3);
  const [bloomLevel, setBloomLevel] = useState<BloomLevel>("understand");
  const [difficulty, setDifficulty] = useState<DifficultyLevel>("medium");
  const [language, setLanguage] = useState<"vi" | "en">("vi");
  const [practiceMode, setPracticeMode] = useState<PracticeMode>("adaptive");
  const [newTopicInput, setNewTopicInput] = useState("");

  // Live interactive preview states for generated questions
  const [userAnswers, setUserAnswers] = useState<Record<string, string>>({});
  const [expandedEvidence, setExpandedEvidence] = useState<Record<string, boolean>>({});

  const handleFilePick = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    await onUploadFile(files[0]);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleGenerateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onGenerate({
      count,
      bloom_level: bloomLevel,
      difficulty,
      concept: concept.trim() || undefined,
      query: queryOverride.trim() || undefined,
      language,
    });
  };

  const handleAddTopic = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = newTopicInput.trim();
    if (!cleaned) return;
    onAddCustomTopic(cleaned);
    setConcept(cleaned);
    setNewTopicInput("");
  };

  if (!course) {
    return (
      <div className="mx-auto max-w-2xl space-y-6">
        <div className="rounded-2xl bg-surface-container-lowest p-8 text-center shadow-sm">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-primary-fixed text-primary">
            <CloudUpload className="h-7 w-7" />
          </div>
          <h1 className="font-headline text-2xl font-bold text-on-surface">
            Bắt đầu với QuizForge-AI
          </h1>
          <p className="mt-2 text-sm text-on-surface-variant">
            Tải lên tài liệu PDF, DOCX hoặc TXT. Hệ thống sẽ tự động tạo học phần,
            lập chỉ mục vector ngữ cảnh (RAG) và sẵn sàng sinh đề trắc nghiệm chuẩn hóa.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt"
            className="hidden"
            onChange={(e) => handleFilePick(e.target.files)}
          />

          <div
            role="button"
            tabIndex={0}
            onClick={() => fileInputRef.current?.click()}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={async (e) => {
              e.preventDefault();
              setIsDragging(false);
              await handleFilePick(e.dataTransfer.files);
            }}
            className={`mt-6 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition-all ${
              isDragging
                ? "border-primary bg-primary-fixed/40 scale-[1.01]"
                : "border-primary/40 bg-gradient-to-br from-surface-container-low to-surface-container-lowest hover:border-primary hover:bg-surface-container"
            }`}
          >
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-primary text-on-primary shadow-md">
              {uploading ? (
                <Loader2 className="h-6 w-6 animate-spin" />
              ) : (
                <CloudUpload className="h-6 w-6" />
              )}
            </div>
            <p className="text-base font-bold text-on-surface">
              {uploading ? "Đang xử lý & lập chỉ mục tài liệu..." : "Kéo thả tài liệu vào đây hoặc click để chọn"}
            </p>
            <p className="mt-1 text-xs text-on-surface-variant">
              Hỗ trợ tệp bài giảng slide PDF, giáo trình DOCX, TXT (tối đa {MAX_UPLOAD_MB}MB)
            </p>
            <button
              type="button"
              disabled={uploading}
              className="mt-4 inline-flex items-center gap-2 rounded-xl bg-primary px-5 py-2.5 text-xs font-bold text-on-primary shadow-sm hover:opacity-95 disabled:opacity-50 transition-all cursor-pointer"
            >
              <CloudUpload className="h-4 w-4" />
              <span>{uploading ? "Đang tải lên..." : "Chọn file từ máy tính"}</span>
            </button>
          </div>

          <div className="mt-4 flex items-center justify-center gap-2 text-xs text-outline">
            <span>Hoặc</span>
            <button
              type="button"
              onClick={onOpenCreateCourse}
              className="font-semibold text-primary hover:underline cursor-pointer"
            >
              Tạo học phần trống thủ công
            </button>
          </div>

          {uploadError && (
            <div className="mt-4 flex items-start gap-2.5 rounded-xl bg-error-container p-3.5 text-left text-xs text-on-error-container">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-error" />
              <div>
                <p className="font-bold">
                  [{uploadError.code}] {uploadError.message}
                </p>
                <p className="mt-0.5">{uploadError.hint}</p>
              </div>
            </div>
          )}
        </div>
      </div>
    );
  }

  const draftQuestionsCount = questions.filter((q) => q.status === "draft").length;
  const acceptedQuestionsCount = questions.filter(
    (q) => q.status === "accepted"
  ).length;
  const rejectedQuestionsCount = questions.filter(
    (q) => q.status === "rejected"
  ).length;
  const usableBatch = usableQuestions(generationBatch);
  const batchShortfall = countBatchShortfall(generationTarget, generationBatch);
  const usingGeneratedBatch = generationBatch.length > 0;
  // After a reload there is no in-memory batch, so fall back to the usable
  // bank instead of showing an empty preview.
  const previewQuestions = usableQuestions(
    usingGeneratedBatch ? generationBatch : questions
  );
  const requestedLabel =
    generationTarget > 0 ? generationTarget : generationBatch.length;

  return (
    <div className="space-y-6">
      {/* Top Studio Header */}
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-headline text-2xl font-bold tracking-tight text-on-surface">
              Không gian học tập
            </h1>
            <span className="inline-flex items-center rounded-full bg-secondary-container px-2.5 py-0.5 text-xs font-semibold text-on-secondary-container">
              Active Studio
            </span>
          </div>
          <p className="mt-0.5 text-sm text-on-surface-variant">
            {course.description ||
              "Tải tài liệu, truy xuất đoạn trích RAG và sinh câu hỏi trắc nghiệm chuẩn hóa Bloom."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="inline-flex h-10 items-center gap-2 rounded-xl bg-primary px-4 text-sm font-semibold text-on-primary shadow-sm hover:bg-primary-container disabled:opacity-60 transition-all cursor-pointer"
          >
            {uploading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <CloudUpload className="h-4 w-4" />
            )}
            <span>{uploading ? "Đang lập chỉ mục..." : "Tải tài liệu lên"}</span>
          </button>

          <button
            type="button"
            onClick={onStartDiagnostic}
            title="Làm bài kiểm tra thích ứng để xác định năng lực (tự sinh thêm câu hỏi nếu kho còn ít)"
            className="inline-flex h-10 items-center gap-2 rounded-xl bg-secondary-container px-4 text-sm font-semibold text-on-secondary-container shadow-sm hover:opacity-90 transition-all cursor-pointer"
          >
            <Target className="h-4 w-4" />
            <span>Kiểm tra đầu vào</span>
          </button>

          {questions.length > 0 && (
            <button
              type="button"
              onClick={onGoToBank}
              className="inline-flex h-10 items-center gap-2 rounded-xl bg-surface-container-high px-4 text-sm font-semibold text-primary hover:bg-primary-fixed transition-colors cursor-pointer"
            >
              <Layers className="h-4 w-4" />
              <span>Kho kiểm duyệt ({questions.length})</span>
            </button>
          )}
        </div>
      </div>

      {/* Main 65% / 35% Grid */}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        {/* LEFT COLUMN (8 cols) */}
        <div className="flex flex-col gap-6 lg:col-span-8">
          {/* A. Document Upload & Indexing */}
          <section className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm sm:p-6">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-on-surface">
                <Database className="h-5 w-5 text-primary" />
                <h2 className="text-base font-bold">
                  Nạp tri thức & Lập chỉ mục Vector (RAG)
                </h2>
              </div>
              <span className="text-xs font-medium text-on-surface-variant">
                Tối đa {MAX_UPLOAD_MB}MB · Hỗ trợ PDF, DOCX, TXT
              </span>
            </div>

            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt"
              className="hidden"
              onChange={(e) => handleFilePick(e.target.files)}
            />

            <div
              role="button"
              tabIndex={0}
              onClick={() => fileInputRef.current?.click()}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={async (e) => {
                e.preventDefault();
                setIsDragging(false);
                await handleFilePick(e.dataTransfer.files);
              }}
              className={`group flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed p-6 text-center transition-all ${
                isDragging
                  ? "border-primary bg-primary-fixed/40"
                  : "border-outline-variant/60 bg-gradient-to-br from-surface-container-low via-surface-container-lowest to-surface-container-low hover:border-primary/60 hover:bg-surface-container"
              }`}
            >
              <div className="mb-2.5 flex h-12 w-12 items-center justify-center rounded-full bg-primary-fixed text-primary transition-transform group-hover:scale-105">
                {uploading ? (
                  <Loader2 className="h-6 w-6 animate-spin" />
                ) : (
                  <CloudUpload className="h-6 w-6" />
                )}
              </div>
              <p className="text-sm font-semibold text-on-surface">
                Kéo thả file vào đây hoặc{" "}
                <span className="text-primary underline">chọn từ thiết bị</span>
              </p>
              <p className="mt-1 text-xs text-outline">
                Backend kiểm tra SHA-256 chống trùng, tách trang & băm chunk vào
                ChromaDB theo học phần
              </p>
            </div>

            {uploadSuccess && (
              <div className="mt-3 rounded-xl border border-secondary/20 bg-secondary-container/45 p-4 text-xs text-on-secondary-container space-y-2.5">
                <div className="flex items-start gap-2.5">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />
                  <div className="flex-1">
                    <p className="font-bold text-sm text-on-secondary-container">
                      Đã nạp tri thức tài liệu thành công!
                    </p>
                    <p className="mt-0.5 text-on-surface-variant">{uploadSuccess}</p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-secondary/15">
                  <button
                    type="button"
                    disabled={generating}
                    onClick={() => {
                      void onGenerate({
                        count: 3,
                        bloom_level: "understand",
                        difficulty: "medium",
                        language: "vi",
                      });
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3.5 py-1.5 text-xs font-bold text-on-primary shadow-xs hover:opacity-95 disabled:opacity-50 transition-all cursor-pointer"
                  >
                    {generating ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="h-3.5 w-3.5" />
                    )}
                    <span>Sinh ngay 3 câu hỏi trắc nghiệm từ tài liệu</span>
                  </button>
                  <span className="text-[11px] text-outline">
                    (Hoặc tùy chỉnh thang Bloom & độ khó ở khung bên phải)
                  </span>
                </div>
              </div>
            )}

            {uploadError && (
              <div className="mt-3 flex items-start gap-2.5 rounded-xl bg-error-container p-3.5 text-xs text-on-error-container">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-error" />
                <div className="space-y-1">
                  <p className="font-bold">
                    [{uploadError.code}] {uploadError.message}
                  </p>
                  <p className="opacity-90">{uploadError.hint}</p>
                </div>
              </div>
            )}

            {/* Uploaded Documents List */}
            <div className="mt-4 space-y-2.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-bold uppercase tracking-wider text-outline">
                  Tài liệu đã lập chỉ mục ({documents.length})
                </span>
              </div>

              {documents.length === 0 ? (
                <div className="rounded-xl bg-surface-container-low p-4 text-xs text-on-surface-variant">
                  Chưa có tài liệu nào trong học phần này. Hãy tải lên ít nhất 1
                  tài liệu `.pdf`, `.docx` hoặc `.txt` để tìm kiếm và sinh câu hỏi.
                </div>
              ) : (
                documents.map((doc) => (
                  <div
                    key={doc.doc_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-surface-container-low p-3.5"
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary-fixed text-primary">
                        <FileText className="h-5 w-5" />
                      </div>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-on-surface">
                          {doc.file_name}
                        </p>
                        <p className="text-xs text-on-surface-variant">
                          {doc.page_count} trang · {doc.chunk_count} đoạn trích ·
                          SHA {doc.sha256.slice(0, 8)}
                        </p>
                      </div>
                    </div>
                    <span className="inline-flex items-center gap-1 rounded-full bg-secondary-container px-2.5 py-1 text-xs font-semibold text-on-secondary-container">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Sẵn sàng RAG
                    </span>
                  </div>
                ))
              )}
            </div>
          </section>

          {/* B. Live RAG Chunk Search + Custom Concept Tags */}
          <section className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm sm:p-6 space-y-5">
            <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
              <div>
                <h2 className="font-headline text-lg font-bold text-on-surface">
                  Khám phá ngữ nghĩa & Chủ đề trọng tâm
                </h2>
                <p className="text-xs text-on-surface-variant">
                  Kiểm tra đoạn văn bản trích xuất từ ChromaDB trước khi sinh
                  câu hỏi (endpoint <code>/search</code>)
                </p>
              </div>
              <span className="self-start rounded-full bg-surface-container-high px-2.5 py-1 text-xs font-semibold text-on-surface-variant">
                {documents.length} nguồn
              </span>
            </div>

            {/* Search Input */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                onSearch(searchQuery);
              }}
              className="flex flex-col gap-2 sm:flex-row"
            >
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-outline" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => onSearchQueryChange(e.target.value)}
                  placeholder="Nhập khái niệm hoặc từ khóa muốn truy xuất (vd: thuật toán Raft, tìm kiếm nhị phân...)"
                  className="h-11 w-full rounded-xl bg-surface-container-low pl-10 pr-4 text-sm text-on-surface placeholder:text-outline outline-none focus:bg-surface-container-lowest focus:ring-2 focus:ring-primary"
                />
              </div>
              <button
                type="submit"
                disabled={searching || !searchQuery.trim()}
                className="inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-surface-container-highest px-5 text-sm font-semibold text-primary hover:bg-primary hover:text-on-primary disabled:opacity-50 transition-colors cursor-pointer"
              >
                {searching ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Search className="h-4 w-4" />
                )}
                <span>Truy xuất ngữ cảnh</span>
              </button>
            </form>

            {searchError && (
              <div className="flex items-start gap-2.5 rounded-xl bg-error-container p-3.5 text-xs text-on-error-container">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-error" />
                <div>
                  <p className="font-bold">
                    [{searchError.code}] {searchError.message}
                  </p>
                  <p className="mt-0.5">{searchError.hint}</p>
                </div>
              </div>
            )}

            {searchResult && (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-outline">
                    Kết quả truy xuất cho &ldquo;{searchResult.query}&rdquo; (
                    {searchResult.chunks.length} đoạn)
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setConcept(searchResult.query);
                      setQueryOverride(searchResult.query);
                    }}
                    className="text-xs font-semibold text-primary hover:underline cursor-pointer"
                  >
                    Dùng làm chủ đề sinh câu hỏi →
                  </button>
                </div>
                {searchResult.chunks.length === 0 ? (
                  <p className="rounded-xl bg-surface-container-low p-3 text-xs text-on-surface-variant">
                    Không tìm thấy đoạn văn bản nào khớp với truy vấn này.
                  </p>
                ) : (
                  <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                    {searchResult.chunks.map((chunk) => (
                      <div
                        key={chunk.chunk_id}
                        className="rounded-xl border border-outline-variant/30 bg-surface-container-low/70 p-3.5 space-y-1.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <span className="font-semibold text-primary">
                            {chunk.file_name}
                            {chunk.page !== null ? ` · Trang ${chunk.page}` : ""}
                          </span>
                          {chunk.score !== null && (
                            <span className="rounded-full bg-secondary-container/70 px-2 py-0.5 text-[11px] font-semibold text-on-secondary-container">
                              Độ tương đồng {(chunk.score * 100).toFixed(0)}%
                            </span>
                          )}
                        </div>
                        <p className="text-xs leading-relaxed text-on-surface-variant">
                          {chunk.content}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Concept Notebook (Preserved micro-concept organizer adapted cleanly) */}
            <div className="border-t border-outline-variant/25 pt-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <Tag className="h-4 w-4 text-primary" />
                  <span className="text-xs font-bold uppercase tracking-wider text-outline">
                    Sổ tay chủ đề nhanh (Click để điền vào khung sinh câu hỏi)
                  </span>
                </div>
                <span className="rounded-full bg-surface-container px-2 py-0.5 text-[10px] font-medium text-outline">
                  Lưu cục bộ trên trình duyệt
                </span>
              </div>

              <form onSubmit={handleAddTopic} className="flex gap-2">
                <input
                  type="text"
                  value={newTopicInput}
                  onChange={(e) => setNewTopicInput(e.target.value)}
                  placeholder="Thêm chủ đề ghi chú (vd: Định lý CAP, Hàng đợi ưu tiên...)"
                  className="h-9 flex-1 rounded-lg bg-surface-container-low px-3 text-xs text-on-surface placeholder:text-outline outline-none focus:ring-2 focus:ring-primary"
                />
                <button
                  type="submit"
                  className="inline-flex h-9 items-center gap-1 rounded-lg bg-surface-container-high px-3 text-xs font-semibold text-on-surface hover:bg-primary-fixed hover:text-primary transition-colors cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>Thêm</span>
                </button>
              </form>

              {customTopics.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {customTopics.map((topic) => {
                    const active = concept === topic;
                    return (
                      <div
                        key={topic}
                        className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                          active
                            ? "bg-primary text-on-primary"
                            : "bg-surface-container-low text-on-surface hover:bg-surface-container-high"
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => setConcept(topic)}
                          className="cursor-pointer"
                        >
                          {topic}
                        </button>
                        <button
                          type="button"
                          onClick={() => onRemoveCustomTopic(topic)}
                          aria-label={`Xóa ${topic}`}
                          className="opacity-70 hover:opacity-100 cursor-pointer"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </section>
        </div>

        {/* RIGHT COLUMN (4 cols) — Sticky AI Generation & Practice Panel */}
        <aside className="flex flex-col gap-4 lg:col-span-4 lg:sticky lg:top-20">
          <form
            onSubmit={handleGenerateSubmit}
            className="relative overflow-hidden rounded-2xl bg-surface-container-lowest p-5 shadow-lg space-y-4"
          >
            <div className="absolute left-0 right-0 top-0 h-1.5 bg-gradient-to-r from-primary via-primary-container to-secondary" />

            <div className="flex items-center justify-between pt-1">
              <div className="flex items-center gap-2">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary-fixed text-primary">
                  <Sparkles className="h-4 w-4" />
                </div>
                <h2 className="font-headline text-lg font-bold text-on-surface">
                  Sinh câu hỏi AI
                </h2>
              </div>
              <span className="rounded-full bg-primary-fixed px-2.5 py-0.5 text-[11px] font-bold text-on-primary-fixed">
                {health?.prompt_version || "mcq-v1.1"}
              </span>
            </div>

            {/* Concept & Query */}
            <div className="space-y-2.5">
              <div>
                <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Chủ đề / Khái niệm (Concept)
                </label>
                <input
                  type="text"
                  value={concept}
                  onChange={(e) => setConcept(e.target.value)}
                  placeholder={`Mặc định theo môn: ${course.name}`}
                  className="h-10 w-full rounded-xl bg-surface-container-low px-3 text-sm text-on-surface placeholder:text-outline outline-none focus:bg-surface-container-lowest focus:ring-2 focus:ring-primary"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Truy vấn tìm đoạn trích (Tùy chọn)
                </label>
                <input
                  type="text"
                  value={queryOverride}
                  onChange={(e) => setQueryOverride(e.target.value)}
                  placeholder="Để trống sẽ tự tìm theo chủ đề hoặc tên môn"
                  className="h-9 w-full rounded-xl bg-surface-container-low px-3 text-xs text-on-surface placeholder:text-outline outline-none focus:bg-surface-container-lowest focus:ring-2 focus:ring-primary"
                />
              </div>
            </div>

            {/* Count selector adapted strictly to MAX_QUESTIONS_PER_REQUEST = 10 */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Số câu mỗi batch
                </label>
                <span className="text-[11px] font-semibold text-secondary">
                  Giới hạn API: 1–{MAX_QUESTIONS_PER_BATCH} câu
                </span>
              </div>
              <div className="grid grid-cols-4 gap-2">
                {[1, 3, 5, 10].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setCount(n)}
                    className={`rounded-xl py-2 text-xs font-bold transition-all cursor-pointer ${
                      count === n
                        ? "bg-primary text-on-primary shadow-sm ring-2 ring-primary ring-offset-1"
                        : "bg-surface-container-low text-on-surface hover:bg-surface-container"
                    }`}
                  >
                    {n} câu
                  </button>
                ))}
              </div>
            </div>

            {/* Bloom Level (6 tiers from backend BloomLevel enum) */}
            <div className="space-y-1.5">
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-outline">
                Thang nhận thức Bloom (chọn 1/batch)
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                {BLOOM_ORDER.map((level) => {
                  const active = bloomLevel === level;
                  return (
                    <button
                      key={level}
                      type="button"
                      onClick={() => setBloomLevel(level)}
                      title={BLOOM_META[level].description}
                      className={`rounded-lg px-2.5 py-1.5 text-left text-xs font-semibold transition-all cursor-pointer ${
                        active
                          ? "bg-primary-fixed text-primary ring-1 ring-primary"
                          : "bg-surface-container-low text-on-surface-variant hover:bg-surface-container"
                      }`}
                    >
                      {BLOOM_META[level].shortLabel}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Difficulty & Language */}
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Độ khó
                </label>
                <div className="flex rounded-xl bg-surface-container-low p-1">
                  {DIFFICULTY_ORDER.map((diff) => (
                    <button
                      key={diff}
                      type="button"
                      onClick={() => setDifficulty(diff)}
                      className={`flex-1 rounded-lg py-1 text-[11px] font-semibold transition-all cursor-pointer ${
                        difficulty === diff
                          ? "bg-surface-container-lowest text-primary shadow-xs"
                          : "text-on-surface-variant"
                      }`}
                    >
                      {DIFFICULTY_META[diff].label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-outline">
                  Ngôn ngữ
                </label>
                <div className="flex rounded-xl bg-surface-container-low p-1">
                  {(["vi", "en"] as const).map((lang) => (
                    <button
                      key={lang}
                      type="button"
                      onClick={() => setLanguage(lang)}
                      className={`flex-1 rounded-lg py-1 text-[11px] font-semibold uppercase transition-all cursor-pointer ${
                        language === lang
                          ? "bg-surface-container-lowest text-primary shadow-xs"
                          : "text-on-surface-variant"
                      }`}
                    >
                      {lang}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Generate CTA */}
            <button
              type="submit"
              disabled={generating || documents.length === 0}
              className="flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-primary to-primary-container text-sm font-bold text-on-primary shadow-md hover:opacity-95 disabled:opacity-50 transition-all cursor-pointer"
            >
              {generating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Đang gọi LLM & Quality Gate...</span>
                </>
              ) : (
                <>
                  <Zap className="h-4 w-4" />
                  <span>Sinh {count} câu hỏi trắc nghiệm</span>
                </>
              )}
            </button>

            {documents.length === 0 && (
              <p className="text-center text-[11px] text-outline">
                Cần tải ít nhất 1 tài liệu trước khi sinh câu hỏi.
              </p>
            )}

            {generationError && (
              <div className="rounded-xl bg-error-container p-3 text-xs text-on-error-container space-y-1">
                <p className="font-bold">
                  [{generationError.code}] {generationError.message}
                </p>
                <p>{generationError.hint}</p>
              </div>
            )}

            {generationResult && (
              <div className="rounded-xl bg-secondary-container/40 p-3.5 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-1 font-bold text-on-secondary-container">
                  <span>
                    Yêu cầu {requestedLabel} — nhận {usableBatch.length}
                    {batchShortfall > 0 ? (
                      <span className="text-error"> — thiếu {batchShortfall}</span>
                    ) : (
                      <span className="text-emerald-700"> — đủ</span>
                    )}
                  </span>
                  <span className="font-medium">
                    {generationResult.generation.provider} /{" "}
                    {generationResult.generation.model}
                  </span>
                </div>
                {batchShortfall > 0 && (
                  <p className="text-[11px] text-on-surface-variant">
                    Bộ hiện tại còn thiếu {batchShortfall} câu so với yêu cầu.
                    {generationResult.rejected.length > 0
                      ? ` Quality Gate đã loại ${generationResult.rejected.length} câu ở lần sinh gần nhất.`
                      : ""}{" "}
                    Bấm &quot;Sinh bù&quot; để yêu cầu đúng số câu còn thiếu.
                  </p>
                )}
                {generationResult.rejected.length > 0 && (
                  <p className="text-[11px] text-on-surface-variant">
                    Lý do lần gần nhất:{" "}
                    {generationResult.rejected
                      .map((r) => `#${r.index + 1} (${r.reason})`)
                      .join(", ")}
                  </p>
                )}
                {generationResult.refusal_reason && (
                  <p className="text-[11px] text-error">
                    Ghi chú từ chối: {generationResult.refusal_reason}
                  </p>
                )}
                <div className="flex flex-wrap gap-2 pt-1">
                  {batchShortfall > 0 && (
                    <button
                      type="button"
                      disabled={generating}
                      onClick={() => void onRefillGeneration()}
                      className="flex-1 rounded-lg bg-primary py-1.5 font-semibold text-on-primary shadow-xs hover:opacity-95 disabled:opacity-50 cursor-pointer"
                    >
                      {generating ? "Đang sinh bù..." : `Sinh bù ${batchShortfall} câu`}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={onGoToBank}
                    className="flex-1 rounded-lg bg-surface-container-lowest py-1.5 font-semibold text-primary shadow-xs hover:bg-primary-fixed cursor-pointer"
                  >
                    Mở Kho kiểm duyệt
                  </button>
                  {usableBatch.length > 0 && (
                    <button
                      type="button"
                      onClick={() => onStartBatchPractice(practiceMode)}
                      className="flex-1 rounded-lg bg-secondary py-1.5 font-semibold text-on-secondary shadow-xs hover:opacity-90 cursor-pointer"
                    >
                      Làm thử ngay ({usableBatch.length})
                    </button>
                  )}
                </div>
              </div>
            )}
          </form>

          {/* Preserved Stitch Practice Launcher Card */}
          <div className="rounded-2xl bg-surface-container-lowest p-4 shadow-sm space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <BookOpenCheck className="h-4 w-4 text-secondary" />
                <span className="text-xs font-bold text-on-surface">
                  Chế độ Luyện tập (Preserved UI)
                </span>
              </div>
              <span className="rounded-full bg-surface-container px-2 py-0.5 text-[10px] font-medium text-outline">
                {acceptedQuestionsCount} đã duyệt · {draftQuestionsCount} nháp ·{" "}
                {rejectedQuestionsCount} đã loại
              </span>
            </div>

            <div className="space-y-1.5">
              {(
                [
                  {
                    id: "adaptive" as const,
                    title: "Luyện tập tương tác",
                    desc: "Chấm điểm tức thì + đối chiếu nguồn song song",
                    icon: <Sparkles className="h-3.5 w-3.5 text-primary" />,
                  },
                  {
                    id: "remedial" as const,
                    title: "Ưu tiên câu Bloom thấp / ôn lại",
                    desc: "Sắp xếp từ Nhớ → Thông hiểu để củng cố gốc",
                    icon: <Layers className="h-3.5 w-3.5 text-secondary" />,
                  },
                  {
                    id: "timed" as const,
                    title: "Mô phỏng thi tính giờ",
                    desc: "Ẩn gợi ý, bật đồng hồ đếm ngược 60s/câu",
                    icon: <Timer className="h-3.5 w-3.5 text-tertiary" />,
                  },
                ] as const
              ).map((mode) => (
                <label
                  key={mode.id}
                  className={`flex cursor-pointer items-start gap-2.5 rounded-xl p-2.5 transition-colors ${
                    practiceMode === mode.id
                      ? "bg-primary-fixed/50"
                      : "bg-surface-container-low hover:bg-surface-container"
                  }`}
                >
                  <input
                    type="radio"
                    name="practice-mode"
                    checked={practiceMode === mode.id}
                    onChange={() => setPracticeMode(mode.id)}
                    className="mt-1 accent-primary"
                  />
                  <div className="min-w-0">
                    <div className="flex items-center gap-1 text-xs font-bold text-on-surface">
                      {mode.icon}
                      <span>{mode.title}</span>
                    </div>
                    <p className="text-[11px] text-on-surface-variant">
                      {mode.desc}
                    </p>
                  </div>
                </label>
              ))}
            </div>

            <button
              type="button"
              disabled={
                (usingGeneratedBatch
                  ? usableBatch.length
                  : practicePool.length) === 0
              }
              onClick={() =>
                usingGeneratedBatch
                  ? onStartBatchPractice(practiceMode)
                  : onStartPractice(practiceMode)
              }
              className="flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-surface-container-highest text-xs font-bold text-primary hover:bg-primary hover:text-on-primary disabled:opacity-45 transition-colors cursor-pointer"
            >
              <Play className="h-3.5 w-3.5" />
              <span>
                {usingGeneratedBatch
                  ? `Luyện tập bộ vừa sinh (${usableBatch.length} câu)`
                  : `Bắt đầu phiên luyện tập (${practicePool.length} câu)`}
              </span>
            </button>
          </div>
        </aside>
      </div>

      {/* C. LIVE GENERATED QUESTIONS & INTERACTIVE PREVIEW SECTION */}
      <section className="rounded-2xl bg-surface-container-lowest p-5 sm:p-6 shadow-sm space-y-5 border border-outline-variant/30">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-outline-variant/20 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <Sparkles className="h-5 w-5 text-primary" />
              <h2 className="text-lg font-bold text-on-surface">
                {usingGeneratedBatch
                  ? "Bộ câu hỏi vừa sinh"
                  : "Đề trắc nghiệm sinh từ tài liệu"}{" "}
                ({previewQuestions.length} câu)
              </h2>
            </div>
            <p className="mt-0.5 text-xs text-on-surface-variant">
              {usingGeneratedBatch
                ? "Chỉ gồm các câu của lần sinh hiện tại, không trộn với câu cũ trong ngân hàng."
                : "Các câu hỏi do LLM cấu hình trên backend tạo ra, kèm trích dẫn trang tài liệu gốc và phân tích bẫy sai cho từng phương án."}
            </p>
          </div>

          <div className="flex items-center gap-2">
            {previewQuestions.length > 0 && (
              <button
                type="button"
                onClick={() =>
                  usingGeneratedBatch
                    ? onStartBatchPractice(practiceMode)
                    : onStartPractice(practiceMode)
                }
                className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-4 py-2 text-xs font-bold text-on-primary shadow-xs hover:opacity-95 transition-all cursor-pointer"
              >
                <Play className="h-3.5 w-3.5" />
                <span>Bắt đầu thi thử ({previewQuestions.length} câu)</span>
              </button>
            )}
            <button
              type="button"
              onClick={onGoToBank}
              className="inline-flex items-center gap-1.5 rounded-xl bg-surface-container-high px-3.5 py-2 text-xs font-semibold text-primary hover:bg-primary-fixed transition-colors cursor-pointer"
            >
              <Layers className="h-3.5 w-3.5" />
              <span>Xem toàn bộ kho ({questions.length})</span>
            </button>
          </div>
        </div>

        {/* Live Loading Stepper Widget when Generating */}
        {generating && (
          <div className="rounded-2xl border border-primary/20 bg-primary-fixed/20 p-5 space-y-3 animate-pulse">
            <div className="flex items-center gap-3">
              <Loader2 className="h-6 w-6 animate-spin text-primary" />
              <div>
                <p className="font-bold text-sm text-primary">
                  Hệ thống đang xử lý và sinh câu hỏi trắc nghiệm...
                </p>
                <p className="text-xs text-on-surface-variant">
                  Áp dụng mô hình LLM cấu hình trên backend kết hợp kiểm định chất lượng Quality Gate
                </p>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-2 text-xs">
              <div className="flex items-center gap-2 rounded-xl bg-surface-container-lowest/80 p-2.5">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                <span>1. Đọc & trích xuất văn bản</span>
              </div>
              <div className="flex items-center gap-2 rounded-xl bg-surface-container-lowest/80 p-2.5 text-primary font-semibold">
                <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                <span>2. RAG tìm đoạn trích phù hợp</span>
              </div>
              <div className="flex items-center gap-2 rounded-xl bg-surface-container-lowest/80 p-2.5 text-outline">
                <Zap className="h-4 w-4 shrink-0" />
                <span>3. Quality Gate lọc & sinh JSON</span>
              </div>
            </div>
          </div>
        )}

        {/* Empty State when no questions generated yet */}
        {!generating && previewQuestions.length === 0 && (
          <div className="rounded-2xl border border-dashed border-outline-variant/60 bg-surface-container-low/40 p-8 text-center space-y-3">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-surface-container-high text-outline">
              <HelpCircle className="h-6 w-6" />
            </div>
            <div>
              <p className="font-bold text-sm text-on-surface">
                {usingGeneratedBatch
                  ? "Bộ vừa sinh không còn câu dùng được"
                  : "Chưa có câu hỏi nào trong học phần này"}
              </p>
              <p className="mt-1 text-xs text-on-surface-variant max-w-md mx-auto">
                {usingGeneratedBatch
                  ? "Tất cả câu của lần sinh này đã bị loại. Mở Kho kiểm duyệt để duyệt lại, hoặc bấm \"Sinh bù\" ở khung bên phải."
                  : documents.length === 0
                    ? "Hãy tải lên file bài giảng slide PDF hoặc tài liệu Word ở khung trên để bắt đầu sinh câu hỏi."
                    : "Bấm nút \"Sinh câu hỏi trắc nghiệm\" ở khung bên phải để tạo bộ câu hỏi đầu tiên."}
              </p>
            </div>
            {documents.length > 0 && !usingGeneratedBatch && (
              <button
                type="button"
                onClick={() => {
                  void onGenerate({
                    count: 3,
                    bloom_level: "understand",
                    difficulty: "medium",
                    language: "vi",
                  });
                }}
                className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-xs font-bold text-on-primary shadow-xs hover:opacity-95 transition-all cursor-pointer"
              >
                <Sparkles className="h-4 w-4" />
                <span>Sinh ngay 3 câu hỏi mẫu từ tài liệu</span>
              </button>
            )}
          </div>
        )}

        {/* Question Cards List */}
        {previewQuestions.length > 0 && (
          <div className="space-y-4">
            {previewQuestions.map((q, idx) => {
              const selectedOptionId = userAnswers[q.id];
              const isAnswered = Boolean(selectedOptionId);
              const isCorrect = selectedOptionId === q.correct_option_id;
              const isExpandedCitation = Boolean(expandedEvidence[q.id]);
              const chosenRationale = q.distractor_rationales?.find(
                (dr) => dr.option_id === selectedOptionId
              );

              return (
                <div
                  key={q.id}
                  className="rounded-2xl border border-outline-variant/30 bg-surface-container-low/40 p-4 sm:p-5 space-y-4 transition-all hover:border-outline-variant/60"
                >
                  {/* Question Header Badges */}
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-primary">Câu {idx + 1}</span>
                      <span className="rounded-full bg-primary-fixed text-primary px-2.5 py-0.5 text-[11px] font-bold">
                        {BLOOM_META[q.bloom_level]?.shortLabel || q.bloom_level}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          DIFFICULTY_META[q.difficulty]?.badgeClass || "text-outline"
                        }`}
                      >
                        Độ khó: {DIFFICULTY_META[q.difficulty]?.label || q.difficulty}
                      </span>
                      {q.status === "accepted" ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 text-emerald-800 px-2 py-0.5 text-[11px] font-bold">
                          <Check className="h-3 w-3" /> Đã duyệt
                        </span>
                      ) : (
                        <span className="rounded-full bg-amber-100 text-amber-800 px-2 py-0.5 text-[11px] font-bold">
                          Bản nháp (Draft)
                        </span>
                      )}
                    </div>

                    {/* Review action */}
                    {onReviewQuestion && q.status === "draft" && (
                      <button
                        type="button"
                        disabled={reviewingId === q.id}
                        onClick={() => void onReviewQuestion(q.id, "accepted")}
                        className="inline-flex items-center gap-1 rounded-lg bg-surface-container-high px-2.5 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 transition-colors cursor-pointer disabled:opacity-50"
                      >
                        {reviewingId === q.id ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <Check className="h-3 w-3" />
                        )}
                        <span>Duyệt câu này</span>
                      </button>
                    )}
                  </div>

                  {/* Question Stem */}
                  <p className="text-sm sm:text-base font-bold text-on-surface leading-relaxed">
                    {q.question}
                  </p>

                  {/* Options List (Interactive) */}
                  <div className="space-y-2">
                    {q.options.map((opt) => {
                      const isChosen = selectedOptionId === opt.id;
                      const isTargetCorrect = opt.id === q.correct_option_id;

                      let buttonStyle = "border-outline-variant/40 bg-surface-container-lowest text-on-surface hover:bg-surface-container";
                      if (isAnswered) {
                        if (isTargetCorrect) {
                          buttonStyle = "border-emerald-500 bg-emerald-50/80 text-emerald-950 font-semibold shadow-xs ring-1 ring-emerald-500";
                        } else if (isChosen && !isCorrect) {
                          buttonStyle = "border-rose-400 bg-rose-50/80 text-rose-950 font-semibold shadow-xs ring-1 ring-rose-400";
                        } else {
                          buttonStyle = "opacity-60 border-outline-variant/20 bg-surface-container-lowest/60 text-on-surface-variant";
                        }
                      }

                      return (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => {
                            setUserAnswers((prev) => ({ ...prev, [q.id]: opt.id }));
                          }}
                          className={`flex w-full cursor-pointer items-start gap-3 rounded-xl border p-3 text-left text-xs sm:text-sm transition-all ${buttonStyle}`}
                        >
                          <span
                            className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-lg text-xs font-bold ${
                              isAnswered && isTargetCorrect
                                ? "bg-emerald-600 text-white"
                                : isAnswered && isChosen && !isCorrect
                                ? "bg-rose-600 text-white"
                                : "bg-surface-container text-on-surface"
                            }`}
                          >
                            {opt.id}
                          </span>
                          <span className="flex-1 pt-0.5 leading-relaxed">{opt.text}</span>
                          {isAnswered && isTargetCorrect && (
                            <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
                          )}
                          {isAnswered && isChosen && !isCorrect && (
                            <XCircle className="h-5 w-5 text-rose-600 shrink-0" />
                          )}
                        </button>
                      );
                    })}
                  </div>

                  {/* Immediate Pedagogical Explanation & Distractor Rationale */}
                  {isAnswered && (
                    <div
                      className={`rounded-xl p-3.5 text-xs sm:text-sm space-y-2 border ${
                        isCorrect
                          ? "bg-emerald-50/70 border-emerald-200 text-emerald-950"
                          : "bg-rose-50/70 border-rose-200 text-rose-950"
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-bold">
                        {isCorrect ? (
                          <>
                            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                            <span>Chính xác! Đáp án đúng là {q.correct_option_id}.</span>
                          </>
                        ) : (
                          <>
                            <XCircle className="h-4 w-4 text-rose-600" />
                            <span>Chưa chính xác. Đáp án đúng là {q.correct_option_id}.</span>
                          </>
                        )}
                      </div>

                      <p className="leading-relaxed text-on-surface">
                        <strong className="text-primary">Giải thích:</strong> {q.explanation}
                      </p>

                      {!isCorrect && chosenRationale && (
                        <div className="mt-2 rounded-lg bg-surface-container-lowest/90 p-2.5 border border-rose-200/60 text-xs text-on-surface">
                          <strong className="text-rose-700">
                            💡 Phân tích vì sao bạn chọn nhầm phương án {selectedOptionId}:
                          </strong>
                          <p className="mt-0.5 text-on-surface-variant leading-relaxed">
                            {chosenRationale.rationale}
                          </p>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Evidence Citation Accordion */}
                  <div className="border-t border-outline-variant/20 pt-2.5">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedEvidence((prev) => ({
                          ...prev,
                          [q.id]: !isExpandedCitation,
                        }))
                      }
                      className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline cursor-pointer"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      <span>
                        {isExpandedCitation
                          ? "Thu gọn trích dẫn nguồn"
                          : "Xem trích dẫn tài liệu gốc (Evidence Quote)"}
                      </span>
                      {isExpandedCitation ? (
                        <ChevronUp className="h-3 w-3" />
                      ) : (
                        <ChevronDown className="h-3 w-3" />
                      )}
                    </button>

                    {isExpandedCitation && (
                      <div className="mt-2 rounded-xl bg-surface-container-low p-3.5 text-xs text-on-surface-variant space-y-1.5 border border-outline-variant/20">
                        <div className="flex flex-wrap items-center justify-between gap-1 font-bold text-primary">
                          <span>Trích dẫn chứng minh:</span>
                          {q.source_refs.length > 0 && (
                            <span className="text-[11px] font-normal text-outline">
                              {q.source_refs.map((r) => r.doc_id).join(", ")}
                            </span>
                          )}
                        </div>
                        <p className="italic leading-relaxed text-on-surface bg-surface-container-lowest p-2.5 rounded-lg border-l-4 border-primary">
                          &ldquo;{q.evidence_quote || "Tài liệu gốc ghi nhận thông tin hỗ trợ câu hỏi này."}&rdquo;
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
