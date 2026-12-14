"use client";

import React, { useRef, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  BarChart3,
  BookOpenCheck,
  Brain,
  CheckCircle2,
  CloudUpload,
  FileText,
  FolderPlus,
  Layers,
  Loader2,
  Sparkles,
  Target,
  Trash2,
} from "lucide-react";
import type { QuizForgeApiError } from "@/lib/api";
import {
  BLOOM_META,
  MAX_UPLOAD_MB,
  type BloomLevel,
  type Course,
  type DocumentRecord,
  type ExamCoverage,
  type HealthData,
} from "@/lib/types";

interface WorkspaceViewProps {
  course: Course | null;
  health: HealthData | null;
  documents: DocumentRecord[];
  questionCount: number;
  hasProfile: boolean;
  onOpenCreateCourse: () => void;
  onUploadFile: (file: File) => Promise<void>;
  uploading: boolean;
  uploadError: QuizForgeApiError | null;
  uploadSuccess: string | null;
  onDeleteDocument: (docId: string) => Promise<void>;
  deletingDocId: string | null;
  onStartExam: () => Promise<void>;
  examStarting: boolean;
  examError: QuizForgeApiError | null;
  lastCoverage: ExamCoverage | null;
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

function estimateQuestionCount(documents: DocumentRecord[]): number {
  const chunks = documents.reduce((total, doc) => total + doc.chunk_count, 0);
  return Math.min(50, Math.max(10, chunks));
}

export function WorkspaceView({
  course,
  health,
  documents,
  questionCount,
  hasProfile,
  onOpenCreateCourse,
  onUploadFile,
  uploading,
  uploadError,
  uploadSuccess,
  onDeleteDocument,
  deletingDocId,
  onStartExam,
  examStarting,
  examError,
  lastCoverage,
  onOpenResults,
}: WorkspaceViewProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  const handleFilePick = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    await onUploadFile(files[0]);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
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
            Tải lên tài liệu PDF, DOCX hoặc TXT. Hệ thống tự tạo học phần, lập
            chỉ mục toàn bộ nội dung và sẵn sàng sinh đề từ dễ đến khó.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt"
            className="hidden"
            onChange={(event) => handleFilePick(event.target.files)}
          />

          <div
            role="button"
            tabIndex={0}
            onClick={() => fileInputRef.current?.click()}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            onDragOver={(event) => {
              event.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={async (event) => {
              event.preventDefault();
              setIsDragging(false);
              await handleFilePick(event.dataTransfer.files);
            }}
            className={`mt-6 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition-all ${
              isDragging
                ? "scale-[1.01] border-primary bg-primary-fixed/40"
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
              {uploading
                ? "Đang xử lý & lập chỉ mục tài liệu..."
                : "Kéo thả tài liệu vào đây hoặc click để chọn"}
            </p>
            <p className="mt-1 text-xs text-on-surface-variant">
              Hỗ trợ PDF, DOCX, TXT (tối đa {MAX_UPLOAD_MB}MB)
            </p>
          </div>

          <div className="mt-4 flex items-center justify-center gap-2 text-xs text-outline">
            <span>Hoặc</span>
            <button
              type="button"
              onClick={onOpenCreateCourse}
              className="cursor-pointer font-semibold text-primary hover:underline"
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

  const estimatedCount = estimateQuestionCount(documents);
  const totalChunks = documents.reduce((total, doc) => total + doc.chunk_count, 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-headline text-2xl font-bold tracking-tight text-on-surface">
              Không gian học
            </h1>
            <span className="inline-flex items-center rounded-full bg-secondary-container px-2.5 py-0.5 text-xs font-semibold text-on-secondary-container">
              {documents.length} tài liệu · {totalChunks} đoạn
            </span>
          </div>
          <p className="mt-0.5 text-sm text-on-surface-variant">
            {course.description ||
              "Tải tài liệu lên một lần, sau đó tạo đề kiểm tra trải đều trên nội dung (tối đa 50 câu)."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl bg-primary px-4 text-sm font-semibold text-on-primary shadow-sm transition-all hover:bg-primary-container disabled:opacity-60"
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
            onClick={onOpenResults}
            className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl bg-surface-container-high px-4 text-sm font-semibold text-primary transition-colors hover:bg-primary-fixed"
          >
            <BarChart3 className="h-4 w-4" />
            <span>Kết quả học tập</span>
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <div className="flex flex-col gap-6 lg:col-span-7">
          <section className="rounded-2xl bg-surface-container-lowest p-5 shadow-sm sm:p-6">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-on-surface">
                <Layers className="h-5 w-5 text-primary" />
                <h2 className="text-base font-bold">Tài liệu của học phần</h2>
              </div>
              <span className="text-xs font-medium text-on-surface-variant">
                Tối đa {MAX_UPLOAD_MB}MB · PDF, DOCX, TXT
              </span>
            </div>

            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt"
              className="hidden"
              onChange={(event) => handleFilePick(event.target.files)}
            />

            <div
              role="button"
              tabIndex={0}
              onClick={() => fileInputRef.current?.click()}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
              onDragOver={(event) => {
                event.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={async (event) => {
                event.preventDefault();
                setIsDragging(false);
                await handleFilePick(event.dataTransfer.files);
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
                Hệ thống kiểm tra trùng lặp và lập chỉ mục toàn bộ nội dung.
              </p>
            </div>

            {uploadSuccess && (
              <div className="mt-3 flex items-start gap-2.5 rounded-xl border border-secondary/20 bg-secondary-container/45 p-4 text-xs text-on-secondary-container">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />
                <div>
                  <p className="text-sm font-bold">Đã nạp tài liệu thành công</p>
                  <p className="mt-0.5 text-on-surface-variant">{uploadSuccess}</p>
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

            <div className="mt-4 space-y-2.5">
              <span className="text-xs font-bold uppercase tracking-wider text-outline">
                Đã lập chỉ mục ({documents.length})
              </span>

              {documents.length === 0 ? (
                <div className="rounded-xl bg-surface-container-low p-4 text-xs text-on-surface-variant">
                  Chưa có tài liệu nào. Hãy tải lên ít nhất một file để tạo đề.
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
                          {doc.page_count} trang · {doc.chunk_count} đoạn trích
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="inline-flex items-center gap-1 rounded-full bg-secondary-container px-2.5 py-1 text-xs font-semibold text-on-secondary-container">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Sẵn sàng
                      </span>
                      <button
                        type="button"
                        onClick={() => void onDeleteDocument(doc.doc_id)}
                        disabled={deletingDocId === doc.doc_id}
                        aria-label={`Xóa tài liệu ${doc.file_name}`}
                        title="Xóa tài liệu cùng nội dung đã lập chỉ mục"
                        className="cursor-pointer rounded-lg p-2 text-on-surface-variant transition hover:bg-error-container hover:text-on-error-container disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {deletingDocId === doc.doc_id ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <Trash2 className="h-4 w-4" />
                        )}
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </section>

          {lastCoverage && (
            <section className="rounded-2xl border border-secondary/20 bg-secondary-container/20 p-4 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-secondary" />
                  <span className="text-sm font-bold text-on-surface">
                    Đề gần nhất đã sẵn sàng
                  </span>
                </div>
                <button
                  type="button"
                  onClick={onOpenResults}
                  className="inline-flex cursor-pointer items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  <span>Xem kết quả</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
              <p className="mt-1 text-xs text-on-surface-variant">
                {lastCoverage.questions_total} câu · phủ{" "}
                {lastCoverage.chunks_used}/{lastCoverage.chunks_total} đoạn tài
                liệu · {lastCoverage.documents} tài liệu
                {lastCoverage.questions_reused > 0
                  ? ` · ${lastCoverage.questions_reused} câu tái sử dụng`
                  : ""}
              </p>
              {lastCoverage.chunks_sampled < lastCoverage.chunks_total && (
                <p className="mt-0.5 text-[11px] text-on-surface-variant">
                  Đề giới hạn số câu nên chỉ lấy mẫu{" "}
                  {lastCoverage.chunks_sampled}/{lastCoverage.chunks_total} đoạn.
                </p>
              )}
            </section>
          )}
        </div>

        <aside className="lg:col-span-5 lg:sticky lg:top-20">
          <section className="relative overflow-hidden rounded-2xl bg-surface-container-lowest p-5 shadow-lg sm:p-6">
            <div className="absolute left-0 right-0 top-0 h-1.5 bg-gradient-to-r from-primary via-primary-container to-secondary" />

            <div className="flex items-center justify-between pt-1">
              <div className="flex items-center gap-2">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary-fixed text-primary">
                  <Brain className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="font-headline text-lg font-bold text-on-surface">
                    Tạo đề kiểm tra
                  </h2>
                  <p className="text-[11px] text-on-surface-variant">
                    Tự động, không cần chọn mức Bloom
                  </p>
                </div>
              </div>
              <span className="rounded-full bg-primary-fixed px-2.5 py-0.5 text-[11px] font-bold text-on-primary-fixed">
                {health?.prompt_version || "mcq"}
              </span>
            </div>

            <p className="mt-4 text-sm leading-relaxed text-on-surface-variant">
              Một đề duy nhất đi từ câu dễ đến câu khó, trải đều câu hỏi trên tài
              liệu đã tải lên (tối đa 50 câu) thay vì chỉ vài câu trung bình.
            </p>

            <div className="mt-4 space-y-2">
              {BLOOM_ORDER.map((level) => {
                const meta = BLOOM_META[level];
                return (
                  <div
                    key={level}
                    className="flex items-center gap-2.5 rounded-xl bg-surface-container-low px-3 py-2"
                  >
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary-fixed text-[11px] font-bold text-primary">
                      {meta.order}
                    </span>
                    <div className="min-w-0">
                      <p className="text-xs font-bold text-on-surface">
                        {meta.label}
                      </p>
                      <p className="truncate text-[11px] text-on-surface-variant">
                        {meta.description}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="mt-4 rounded-xl bg-secondary-container/30 p-3 text-xs text-on-secondary-container">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">Độ dài dự kiến</span>
                <span className="font-bold">{estimatedCount} câu</span>
              </div>
              <p className="mt-1 text-[11px] text-on-surface-variant">
                Số câu co giãn theo lượng tài liệu (10–50 câu), không giới hạn ở
                6–8 câu.
              </p>
            </div>

            <button
              type="button"
              disabled={documents.length === 0 || examStarting}
              onClick={() => void onStartExam()}
              className="mt-4 flex h-12 w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-primary to-primary-container text-sm font-bold text-on-primary shadow-md transition-all hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {examStarting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Đang đọc tài liệu & sinh đề...</span>
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  <span>Tạo đề {estimatedCount} câu</span>
                </>
              )}
            </button>

            {documents.length === 0 && (
              <p className="mt-2 text-center text-[11px] text-outline">
                Cần tải ít nhất 1 tài liệu trước khi tạo đề.
              </p>
            )}

            {examStarting && (
              <div className="mt-3 space-y-2 rounded-xl bg-primary-fixed/25 p-3 text-xs text-primary">
                <p className="flex items-center gap-2 font-semibold">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Đang sinh đề theo 6 mức nhận thức
                </p>
                <p className="text-[11px] text-on-surface-variant">
                  Đề dài cần vài lượt gọi mô hình (tối đa 10 câu/lượt). Vui lòng
                  giữ trang mở trong khoảng 30–180 giây tùy độ dài tài liệu.
                </p>
              </div>
            )}

            {examError && (
              <div className="mt-3 rounded-xl bg-error-container p-3 text-xs text-on-error-container space-y-1">
                <p className="font-bold">
                  [{examError.code}] {examError.message}
                </p>
                <p>{examError.hint}</p>
              </div>
            )}

            <div className="mt-4 flex items-start gap-2 border-t border-outline-variant/25 pt-3 text-[11px] text-on-surface-variant">
              <BookOpenCheck className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />
              <span>
                Mỗi câu đều được kiểm tra nguồn trích dẫn trước khi đưa vào đề.
              </span>
            </div>
          </section>

          {questionCount > 0 && (
            <div className="mt-3 rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-on-surface-variant">
                  Ngân hàng câu hỏi
                </span>
                <span className="font-bold text-primary">{questionCount} câu</span>
              </div>
              <div className="mt-2 flex items-center gap-2 text-[11px] text-on-surface-variant">
                <Target className="h-3.5 w-3.5 text-primary" />
                <span>
                  {hasProfile
                    ? "Đã có dữ liệu nhận thức cho học phần này."
                    : "Làm đề đầu tiên để bắt đầu đánh giá nhận thức."}
                </span>
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
