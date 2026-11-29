"use client";

import React, { useRef, useState } from "react";
import {
  AlertCircle,
  BookOpenCheck,
  CheckCircle2,
  CloudUpload,
  Database,
  FileText,
  FolderPlus,
  Layers,
  Loader2,
  Play,
  Plus,
  Search,
  Sparkles,
  Tag,
  Timer,
  Trash2,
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

interface WorkspaceViewProps {
  course: Course | null;
  health: HealthData | null;
  documents: DocumentRecord[];
  questions: TargetMCQuestion[];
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
  onGoToBank: () => void;
  onStartPractice: (mode: PracticeMode) => void;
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
  onGoToBank,
  onStartPractice,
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
      <div className="mx-auto max-w-2xl rounded-2xl bg-surface-container-lowest p-8 text-center shadow-sm">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-primary-fixed text-primary">
          <FolderPlus className="h-7 w-7" />
        </div>
        <h1 className="font-headline text-2xl font-bold text-on-surface">
          Chào mừng đến với QuizForge-AI
        </h1>
        <p className="mt-2 text-sm text-on-surface-variant">
          Backend lưu trữ dữ liệu theo từng <strong>Học phần (Course)</strong>.
          Hãy tạo một học phần đầu tiên để tải tài liệu PDF/DOCX/TXT, tìm kiếm
          RAG và sinh câu hỏi trắc nghiệm bằng Gemini.
        </p>
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            onClick={onOpenCreateCourse}
            className="inline-flex items-center gap-2 rounded-xl bg-primary px-5 py-3 text-sm font-semibold text-on-primary shadow-md hover:bg-primary-container transition-all cursor-pointer"
          >
            <Plus className="h-4 w-4" />
            <span>Tạo học phần mới</span>
          </button>
        </div>
      </div>
    );
  }

  const draftQuestionsCount = questions.filter((q) => q.status === "draft").length;
  const acceptedQuestionsCount = questions.filter(
    (q) => q.status === "accepted"
  ).length;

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
              <div className="mt-3 flex items-start gap-2 rounded-xl bg-secondary-container/45 p-3 text-xs text-on-secondary-container">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />
                <span className="font-medium">{uploadSuccess}</span>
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
                <div className="flex items-center justify-between font-bold text-on-secondary-container">
                  <span>
                    Đã tạo {generationResult.questions.length} câu (Draft)
                  </span>
                  <span>
                    {generationResult.generation.provider} /{" "}
                    {generationResult.generation.model}
                  </span>
                </div>
                {generationResult.rejected.length > 0 && (
                  <p className="text-[11px] text-on-surface-variant">
                    Quality Gate lọc bỏ {generationResult.rejected.length} câu:{" "}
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
                <div className="flex gap-2 pt-1">
                  <button
                    type="button"
                    onClick={onGoToBank}
                    className="flex-1 rounded-lg bg-surface-container-lowest py-1.5 font-semibold text-primary shadow-xs hover:bg-primary-fixed cursor-pointer"
                  >
                    Mở Kho kiểm duyệt
                  </button>
                  {generationResult.questions.length > 0 && (
                    <button
                      type="button"
                      onClick={() => onStartPractice(practiceMode)}
                      className="flex-1 rounded-lg bg-secondary py-1.5 font-semibold text-on-secondary shadow-xs hover:opacity-90 cursor-pointer"
                    >
                      Làm thử ngay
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
                {acceptedQuestionsCount} đã duyệt · {draftQuestionsCount} nháp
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
              disabled={questions.length === 0}
              onClick={() => onStartPractice(practiceMode)}
              className="flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-surface-container-highest text-xs font-bold text-primary hover:bg-primary hover:text-on-primary disabled:opacity-45 transition-colors cursor-pointer"
            >
              <Play className="h-3.5 w-3.5" />
              <span>Bắt đầu phiên luyện tập ({questions.length} câu)</span>
            </button>
          </div>
        </aside>
      </div>
    </div>
  );
}
