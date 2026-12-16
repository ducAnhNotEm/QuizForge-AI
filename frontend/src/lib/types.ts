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

// --------------------------------------------------------------------------- //
// Adaptive diagnostic + learner profile (backend/learning.py)
// --------------------------------------------------------------------------- //

export type LearnerLevel =
  | "unknown"
  | "needs_support"
  | "foundational"
  | "proficient"
  | "advanced";

export type RecommendationAction =
  | "start_diagnostic"
  | "practice_topic"
  | "review"
  | "advance";

export interface DiagnosticQuestion {
  id: string;
  course_id: string;
  type: "mcq";
  difficulty: DifficultyLevel;
  bloom_level: BloomLevel;
  question: string;
  options: OptionItem[];
  concept_ids: string[];
}

export interface DiagnosticProgress {
  answered: number;
  total_planned: number;
  min_questions: number;
}

export interface DiagnosticFeedback {
  question_id: string;
  is_correct: boolean;
  selected_option_id: OptionId | null;
  correct_option_id: OptionId;
  correct_option_text?: string | null;
  selected_option_text?: string | null;
  explanation: string;
  evidence_quote?: string | null;
  difficulty: DifficultyLevel;
  bloom_level: BloomLevel;
  topic_id: string;
  topic_name: string;
}

export interface TopicMastery {
  topic_id: string;
  name: string;
  mastery: number;
  attempts: number;
  correct: number;
  level: LearnerLevel;
  last_practiced_at?: string | null;
}

export interface Recommendation {
  action: RecommendationAction;
  title: string;
  reason: string;
  topic_id?: string | null;
  topic_name?: string | null;
  question_ids: string[];
}

export interface CognitiveMastery {
  bloom_level: BloomLevel;
  name: string;
  attempts: number;
  correct: number;
  mastery: number;
  level: LearnerLevel;
}

export interface BloomGate {
  unlocked_level: BloomLevel;
  next_level: BloomLevel | null;
  threshold: number;
  min_attempts: number;
  current_attempts: number;
  current_correct: number;
  current_mastery: number;
  newly_unlocked: BloomLevel[];
  message: string;
}

export interface DiagnosticResult {
  session_id: string;
  course_id: string;
  learner_id: string;
  status: "completed";
  ability: number;
  confidence: number;
  answered: number;
  correct: number;
  level: LearnerLevel;
  topics: TopicMastery[];
  cognitive: CognitiveMastery[];
  cognitive_level: BloomLevel | null;
  bloom_gate: BloomGate;
  weakest_topic: TopicMastery | null;
  recommendation: Recommendation;
  completed_at: string;
}

export interface DiagnosticSession {
  session_id: string;
  course_id: string;
  learner_id: string;
  status: "in_progress" | "completed";
  question: DiagnosticQuestion | null;
  feedback?: DiagnosticFeedback | null;
  progress: DiagnosticProgress;
  result: DiagnosticResult | null;
}

export interface LearnerProfile {
  course_id: string;
  learner_id: string;
  assessed: boolean;
  overall_mastery: number;
  level: LearnerLevel;
  confidence: number;
  sessions: number;
  answered: number;
  topics: TopicMastery[];
  cognitive: CognitiveMastery[];
  cognitive_level: BloomLevel | null;
  bloom_gate: BloomGate;
  weakest_topic: TopicMastery | null;
  recommendation: Recommendation;
  updated_at?: string | null;
}

export interface StartDiagnosticRequest {
  learner_id?: string;
  question_count?: number;
}

export interface AnswerDiagnosticRequest {
  question_id: string;
  selected_option_id: OptionId | null;
}

// --------------------------------------------------------------------------- //
// Full-coverage exam (backend/exam_plan.py + POST /courses/{id}/exams)
// --------------------------------------------------------------------------- //

export interface CreateExamRequest {
  learner_id?: string;
  question_count?: number;
  language?: "vi" | "en";
}

export interface ExamBlueprintItem {
  bloom_level: BloomLevel;
  difficulty: DifficultyLevel;
  count: number;
}

export interface ExamCoverage {
  documents: number;
  chunks_total: number;
  chunks_sampled: number;
  chunks_planned: number;
  chunks_used: number;
  questions_planned: number;
  questions_generated: number;
  questions_reused: number;
  questions_fallback: number;
  questions_total: number;
  rejected: number;
  failed_batches: number;
  retried_slots: number;
  recovered_slots: number;
}

export interface ExamGenerationMeta {
  provider?: string;
  model?: string;
  prompt_version?: string;
}

export interface BloomAccess {
  placement: boolean;
  max_bloom_level: BloomLevel;
  gate: BloomGate;
}

export interface ExamCreated {
  session: DiagnosticSession;
  blueprint: ExamBlueprintItem[];
  access: BloomAccess;
  coverage: ExamCoverage;
  generation: ExamGenerationMeta;
}

// --------------------------------------------------------------------------- //
// Document tutor (backend/tutor.py + /courses/{id}/assistant/*)
// --------------------------------------------------------------------------- //

export type AssistantMode = "qa" | "explain" | "summary";

export interface TutorCitation {
  source_id: string;
  doc_id: string;
  file_name: string;
  page: number | null;
  chunk_index: number;
  chunk_id: string;
  snippet: string;
}

export interface AssistantAnswer {
  conversation_id: string;
  message_id: string;
  answer: string;
  citations: TutorCitation[];
  suggested_questions: string[];
  mode: AssistantMode;
  refused: boolean;
  prompt_version: string;
  created_at: string;
}

export interface AssistantMessage {
  message_id: string;
  role: "user" | "assistant";
  content: string;
  citations: TutorCitation[];
  created_at: string;
}

export interface AssistantConversationSummary {
  conversation_id: string;
  course_id: string;
  learner_id: string;
  document_id: string | null;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface AssistantConversationDetail
  extends AssistantConversationSummary {
  messages: AssistantMessage[];
}

export interface AssistantChatRequest {
  learner_id?: string;
  document_id?: string | null;
  conversation_id?: string | null;
  message: string;
  mode?: AssistantMode;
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

export const LEARNER_LEVEL_META: Record<
  LearnerLevel,
  { label: string; description: string; badgeClass: string; barClass: string }
> = {
  unknown: {
    label: "Chưa đủ dữ liệu",
    description: "Chưa làm bài kiểm tra đầu vào cho học phần này",
    badgeClass: "bg-surface-container-high text-on-surface-variant",
    barClass: "bg-outline-variant",
  },
  needs_support: {
    label: "Cần củng cố",
    description: "Nên ôn lại kiến thức nền trước khi làm câu khó",
    badgeClass: "bg-error-container text-on-error-container",
    barClass: "bg-error",
  },
  foundational: {
    label: "Cơ bản",
    description: "Nắm được kiến thức nền, cần luyện thêm để vững hơn",
    badgeClass: "bg-tertiary-fixed text-on-tertiary-fixed",
    barClass: "bg-tertiary",
  },
  proficient: {
    label: "Khá",
    description: "Vận dụng được phần lớn nội dung, sẵn sàng nâng độ khó",
    badgeClass: "bg-primary-fixed text-primary",
    barClass: "bg-primary",
  },
  advanced: {
    label: "Thành thạo",
    description: "Làm chủ nội dung, phù hợp với câu hỏi phân tích và đánh giá",
    badgeClass: "bg-secondary-container text-on-secondary-container",
    barClass: "bg-secondary",
  },
};

export const MAX_UPLOAD_MB = 20;
export const MAX_QUESTIONS_PER_BATCH = 10;
