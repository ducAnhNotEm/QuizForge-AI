export type QuestionStatus = "draft" | "accepted" | "rejected";

export type BloomLevel =
  | "remember"
  | "understand"
  | "apply"
  | "analyze"
  | "evaluate"
  | "create";

export type DifficultyLevel = "easy" | "medium" | "hard";

export type OptionId = "A" | "B" | "C" | "D";

export interface HealthData {
  status: string;
  prompt_version: string;
  question_count: number;
}

export interface Course {
  id: string;
  name: string;
  description: string;
  created_at: string;
}

export interface DocumentRecord {
  doc_id: string;
  course_id: string;
  file_name: string;
  sha256: string;
  page_count: number;
  chunk_count: number;
  created_at: string;
  upload_bytes?: number;
}

export interface SourceReference {
  doc_id: string;
  file_name: string;
  page: number | null;
  snippet: string;
  chunk_id?: string | null;
}

export interface RetrievedChunk {
  chunk_id: string;
  doc_id: string;
  course_id: string;
  file_name: string;
  page: number | null;
  chunk_index: number;
  content: string;
  distance: number | null;
  score: number | null;
}

export interface RetrievalResult {
  course_id: string;
  query: string;
  matches: SourceReference[];
  chunks: RetrievedChunk[];
}

export interface OptionItem {
  id: OptionId;
  text: string;
}

export interface DistractorRationale {
  option_id: OptionId;
  rationale: string;
}

export interface TargetMCQuestion {
  id: string;
  course_id: string;
  type: "mcq";
  difficulty: DifficultyLevel;
  bloom_level: BloomLevel;
  question: string;
  options: OptionItem[];
  correct_option_id: OptionId;
  explanation: string;
  evidence_quote?: string | null;
  distractor_rationales?: DistractorRationale[];
  source_refs: SourceReference[];
  concept_ids?: string[];
  status: QuestionStatus;
}

export interface GenerateQuestionsRequest {
  count: number;
  bloom_level: BloomLevel;
  difficulty: DifficultyLevel;
  concept?: string;
  query?: string;
  concept_ids?: string[];
  language: "vi" | "en";
}

export interface RejectedCandidate {
  index: number;
  reason: string;
}

export interface GenerationMetadata {
  provider: string;
  model: string;
  prompt_version: string;
  source_count: number;
}

export interface GenerateQuestionsResponse {
  questions: TargetMCQuestion[];
  rejected: RejectedCandidate[];
  refusal_reason: string;
  generation: GenerationMetadata;
}

export interface ApiErrorDetail {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface ApiEnvelope<T> {
  success: boolean;
  data?: T;
  message?: string;
  error?: ApiErrorDetail;
}

/**
 * Local session telemetry aligned with backend/schemas.py AttemptRecord
 * for features preserved from Stitch while backend mastery routes are pending.
 */
export interface LocalAttemptRecord {
  id: string;
  course_id: string;
  question_id: string;
  topic: string;
  bloom_level: BloomLevel;
  difficulty: DifficultyLevel;
  selected_option_id: OptionId | null;
  correct_option_id: OptionId;
  is_correct: boolean;
  dont_know: boolean;
  hint_used: boolean;
  time_spent_seconds: number;
  answered_at: string;
  mode: PracticeMode;
}

export type PracticeMode = "adaptive" | "remedial" | "timed";

export interface TopicMasterySummary {
  topic: string;
  attempts: number;
  correct: number;
  accuracyPct: number;
  dominantBloom: BloomLevel;
  lastPracticedAt: string;
  status: "mastered" | "progressing" | "needs_review";
}

export const BLOOM_META: Record<
  BloomLevel,
  { label: string; shortLabel: string; order: number; description: string }
> = {
  remember: {
    label: "Nhận biết",
    shortLabel: "1. Nhớ",
    order: 1,
    description: "Nhắc lại định nghĩa, khái niệm, công thức cốt lõi",
  },
  understand: {
    label: "Thông hiểu",
    shortLabel: "2. Thông hiểu",
    order: 2,
    description: "Giải thích ý nghĩa, phân biệt và tóm tắt nguyên lý",
  },
  apply: {
    label: "Vận dụng",
    shortLabel: "3. Vận dụng",
    order: 3,
    description: "Áp dụng thuật toán, quy trình vào tình huống cụ thể",
  },
  analyze: {
    label: "Phân tích",
    shortLabel: "4. Phân tích",
    order: 4,
    description: "So sánh đánh đổi, tìm nguyên nhân và phân tích lỗi",
  },
  evaluate: {
    label: "Đánh giá",
    shortLabel: "5. Đánh giá",
    order: 5,
    description: "Phán đoán phương án tối ưu và phản biện giải pháp",
  },
  create: {
    label: "Sáng tạo",
    shortLabel: "6. Sáng tạo",
    order: 6,
    description: "Đề xuất thiết kế hoặc tổng hợp giải pháp mới",
  },
};

export const DIFFICULTY_META: Record<
  DifficultyLevel,
  { label: string; badgeClass: string }
> = {
  easy: {
    label: "Dễ",
    badgeClass: "bg-secondary-container/60 text-on-secondary-container",
  },
  medium: {
    label: "Trung bình",
    badgeClass: "bg-primary-fixed text-primary",
  },
  hard: {
    label: "Khó",
    badgeClass: "bg-tertiary-fixed text-on-tertiary-fixed",
  },
};

export const STATUS_META: Record<
  QuestionStatus,
  { label: string; badgeClass: string }
> = {
  draft: {
    label: "Chờ duyệt (Draft)",
    badgeClass: "bg-tertiary-fixed text-on-tertiary-fixed",
  },
  accepted: {
    label: "Đã duyệt (Accepted)",
    badgeClass: "bg-secondary-container text-on-secondary-container",
  },
  rejected: {
    label: "Đã loại (Rejected)",
    badgeClass: "bg-error-container text-on-error-container",
  },
};

export const MAX_UPLOAD_MB = 20;
export const MAX_QUESTIONS_PER_BATCH = 10;
