import type {
  AnswerDiagnosticRequest,
  ApiEnvelope,
  Course,
  CreateExamRequest,
  DiagnosticSession,
  DocumentRecord,
  ExamCreated,
  GenerateQuestionsRequest,
  GenerateQuestionsResponse,
  HealthData,
  LearnerProfile,
  QuestionStatus,
  RetrievalResult,
  StartDiagnosticRequest,
  TargetMCQuestion,
} from "./types.ts";

export class QuizForgeApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  hint: string;
  requestId?: string;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {}
  ) {
    super(message);
    this.name = "QuizForgeApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId =
      typeof details.request_id === "string" && details.request_id.trim()
        ? details.request_id.trim()
        : undefined;
    this.hint = getErrorHint(code, details);
  }
}

function getBaseErrorHint(
  code: string,
  details: Record<string, unknown> = {}
): string {
  switch (code) {
    case "UNSUPPORTED_FILE_TYPE":
      return "Chỉ hỗ trợ tài liệu định dạng .pdf, .docx hoặc .txt.";
    case "EMPTY_DOCUMENT":
      return "File rỗng hoặc là PDF dạng ảnh scan chưa có lớp chữ (OCR).";
    case "FILE_TOO_LARGE":
      return "Dung lượng file vượt quá giới hạn 20 MB của backend.";
    case "DUPLICATE_DOCUMENT":
      return "Tài liệu có mã SHA-256 này đã tồn tại trong học phần.";
    case "COURSE_NOT_FOUND":
      return "Học phần không còn tồn tại hoặc đã bị xóa. Hãy tải lại danh sách học phần.";
    case "MODEL_NOT_CONFIGURED":
      return "Kiểm tra QUIZFORGE_LLM_PROVIDER (gemini | openai | ollama), QUIZFORGE_LLM_MODEL và API key tương ứng trước khi khởi động backend.";
    case "MODEL_RATE_LIMIT":
      return "Nhà cung cấp LLM đang giới hạn tốc độ (429). Đợi vài giây rồi thử lại hoặc giảm số câu/batch.";
    case "MODEL_TIMEOUT":
      return "Yêu cầu gọi LLM bị quá thời gian. Hãy thử lại hoặc giảm số câu hỏi mỗi lượt.";
    case "SCHEMA_VALIDATION_ERROR":
      return "Mô hình trả về JSON chưa đạt chuẩn Quality Gate. Thử bấm sinh lại hoặc thu hẹp chủ đề.";
    case "NO_CONTEXT":
      return "Chưa tìm thấy đoạn văn bản phù hợp trong tài liệu. Hãy tải tài liệu lên hoặc đổi từ khóa truy vấn.";
    case "SERVICE_UNAVAILABLE":
    case "EMBEDDING_ERROR": {
      const reason = typeof details.reason === "string" ? details.reason : "";
      if (reason.toLowerCase().includes("ollama") || code === "EMBEDDING_ERROR") {
        return "Không tạo được embedding. Mặc định dùng Ollama (embeddinggemma tại http://127.0.0.1:11434); có thể chọn Gemini/OpenAI qua QUIZFORGE_EMBEDDING_PROVIDER.";
      }
      return "Chưa khởi tạo được embedding provider hoặc ChromaDB ở backend.";
    }
    case "DUPLICATE_QUESTION":
      return "Câu hỏi trùng với câu đã có trong học phần.";
    case "DIAGNOSTIC_NOT_READY":
      return "Cần ít nhất 4 câu hỏi trong kho để tạo bài kiểm tra đầu vào. Hãy sinh thêm câu hỏi từ tài liệu trước.";
    case "DIAGNOSTIC_NOT_FOUND":
      return "Phiên kiểm tra không còn tồn tại hoặc đã hết hạn. Hãy làm lại bài kiểm tra.";
    case "DIAGNOSTIC_COMPLETED":
      return "Bài kiểm tra này đã hoàn thành. Hãy bắt đầu một bài kiểm tra mới.";
    case "DIAGNOSTIC_QUESTION_MISMATCH":
      return "Câu trả lời không khớp với câu hỏi đang hiển thị. Tải lại phiên kiểm tra rồi thử lại.";
    case "EXAM_GENERATION_FAILED":
      return "Đề chưa đủ 10 câu. Những câu đã sinh/tái sử dụng được lưu lại; bấm tạo đề lần nữa để dùng tiếp, hoặc kiểm tra tài liệu và kết nối LLM.";
    case "REQUEST_TIMEOUT":
      return "Backend phản hồi quá lâu. Kiểm tra kết nối LLM/embedding rồi thử lại.";
    case "RATE_LIMITED": {
      const retryAfter =
        typeof details.retry_after_seconds === "number"
          ? Math.ceil(details.retry_after_seconds)
          : 0;
      return retryAfter > 0
        ? `Thao tác quá nhanh. Hãy thử lại sau ${retryAfter} giây.`
        : "Thao tác quá nhanh; vui lòng thử lại sau ít giây.";
    }
    case "INTERNAL_ERROR":
      return "Máy chủ gặp lỗi không mong muốn. Xem log backend rồi thử lại.";
    case "NETWORK_ERROR":
      return "Không kết nối được backend FastAPI tại cổng 8000. Hãy kiểm tra backend đã chạy chưa.";
    default:
      return "Vui lòng kiểm tra kết nối backend FastAPI tại cổng 8000.";
  }
}

export function getErrorHint(
  code: string,
  details: Record<string, unknown> = {}
): string {
  const hint = getBaseErrorHint(code, details);
  const requestId =
    typeof details.request_id === "string" && details.request_id.trim()
      ? details.request_id.trim()
      : "";
  return requestId ? `${hint} Mã yêu cầu: ${requestId}.` : hint;
}

const DEFAULT_TIMEOUT_MS = 60_000;
const UPLOAD_TIMEOUT_MS = 5 * 60_000;
const GENERATION_TIMEOUT_MS = 10 * 60_000;

export function resolveApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (!configured) {
    return "";
  }
  return configured.replace(/\/+$/, "");
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  fetchImpl: typeof fetch = fetch,
  timeoutMs: number = DEFAULT_TIMEOUT_MS
): Promise<T> {
  const baseUrl = resolveApiBaseUrl();
  const url = `${baseUrl}${path}`;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetchImpl(url, { ...init, signal: controller.signal });
  } catch (err) {
    if (controller.signal.aborted) {
      throw new QuizForgeApiError(
        0,
        "REQUEST_TIMEOUT",
        `Không nhận được phản hồi sau ${Math.round(timeoutMs / 1000)} giây.`
      );
    }
    throw new QuizForgeApiError(
      0,
      "NETWORK_ERROR",
      err instanceof Error
        ? `Không kết nối được tới backend: ${err.message}`
        : "Không kết nối được tới backend FastAPI."
    );
  } finally {
    clearTimeout(timer);
  }

  let payload: ApiEnvelope<T> | null = null;
  try {
    payload = (await response.json()) as ApiEnvelope<T>;
  } catch {
    throw new QuizForgeApiError(
      response.status,
      "INVALID_RESPONSE",
      `Backend trả về HTTP ${response.status} nhưng không phải JSON hợp lệ.`
    );
  }

  if (!response.ok || !payload.success) {
    const code = payload.error?.code || "HTTP_ERROR";
    const message =
      payload.error?.message || `Yêu cầu thất bại (HTTP ${response.status})`;
    const details = payload.error?.details || {};
    throw new QuizForgeApiError(response.status, code, message, details);
  }

  return payload.data as T;
}

export function createQuizForgeClient(fetchImpl: typeof fetch = fetch) {
  return {
    getHealth: () => requestJson<HealthData>("/api/health", {}, fetchImpl),

    listCourses: () => requestJson<Course[]>("/api/courses", {}, fetchImpl),

    createCourse: (name: string, description = "") =>
      requestJson<Course>(
        "/api/courses",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, description }),
        },
        fetchImpl
      ),

    listDocuments: (courseId: string) =>
      requestJson<DocumentRecord[]>(
        `/api/courses/${encodeURIComponent(courseId)}/documents`,
        {},
        fetchImpl
      ),

    uploadDocument: (courseId: string, file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      return requestJson<DocumentRecord>(
        `/api/courses/${encodeURIComponent(courseId)}/documents`,
        {
          method: "POST",
          body: formData,
        },
        fetchImpl,
        UPLOAD_TIMEOUT_MS
      );
    },

    deleteDocument: (courseId: string, docId: string) =>
      requestJson<
        DocumentRecord & { vectors_deleted: boolean; questions_deleted: number }
      >(
        `/api/courses/${encodeURIComponent(courseId)}/documents/${encodeURIComponent(docId)}`,
        { method: "DELETE" },
        fetchImpl
      ),

    searchCourse: (
      courseId: string,
      query: string,
      topK = 5,
      neighborWindow = 1
    ) => {
      const params = new URLSearchParams({
        q: query,
        top_k: String(topK),
        neighbor_window: String(neighborWindow),
      });
      return requestJson<RetrievalResult>(
        `/api/courses/${encodeURIComponent(courseId)}/search?${params.toString()}`,
        {},
        fetchImpl
      );
    },

    generateQuestions: (
      courseId: string,
      body: GenerateQuestionsRequest
    ) =>
      requestJson<GenerateQuestionsResponse>(
        `/api/courses/${encodeURIComponent(courseId)}/questions/generate`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
        fetchImpl,
        GENERATION_TIMEOUT_MS
      ),
    listQuestions: (courseId: string, status?: QuestionStatus) => {
      const query = status ? `?status=${encodeURIComponent(status)}` : "";
      return requestJson<TargetMCQuestion[]>(
        `/api/courses/${encodeURIComponent(courseId)}/questions${query}`,
        {},
        fetchImpl
      );
    },

    getQuestion: (questionId: string) =>
      requestJson<TargetMCQuestion>(
        `/api/questions/${encodeURIComponent(questionId)}`,
        {},
        fetchImpl
      ),

    reviewQuestion: (questionId: string, status: "accepted" | "rejected") =>
      requestJson<TargetMCQuestion>(
        `/api/questions/${encodeURIComponent(questionId)}/review`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status }),
        },
        fetchImpl
      ),

    startDiagnostic: (courseId: string, body: StartDiagnosticRequest = {}) =>
      requestJson<DiagnosticSession>(
        `/api/courses/${encodeURIComponent(courseId)}/diagnostics`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
        fetchImpl
      ),

    createExam: (courseId: string, body: CreateExamRequest = {}) =>
      requestJson<ExamCreated>(
        `/api/courses/${encodeURIComponent(courseId)}/exams`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
        fetchImpl,
        GENERATION_TIMEOUT_MS
      ),
    getDiagnostic: (sessionId: string) =>
      requestJson<DiagnosticSession>(
        `/api/diagnostics/${encodeURIComponent(sessionId)}`,
        {},
        fetchImpl
      ),

    answerDiagnostic: (sessionId: string, body: AnswerDiagnosticRequest) =>
      requestJson<DiagnosticSession>(
        `/api/diagnostics/${encodeURIComponent(sessionId)}/answers`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
        fetchImpl
      ),

    getLearnerProfile: (courseId: string, learnerId = "local-learner") => {
      const params = new URLSearchParams({ learner_id: learnerId });
      return requestJson<LearnerProfile>(
        `/api/courses/${encodeURIComponent(courseId)}/profile?${params.toString()}`,
        {},
        fetchImpl
      );
    },
  };
}

export const api = createQuizForgeClient();
