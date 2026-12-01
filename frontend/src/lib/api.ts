import type {
  ApiEnvelope,
  Course,
  DocumentRecord,
  GenerateQuestionsRequest,
  GenerateQuestionsResponse,
  HealthData,
  QuestionStatus,
  RetrievalResult,
  TargetMCQuestion,
} from "./types.ts";

export class QuizForgeApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  hint: string;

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
    this.hint = getErrorHint(code, details);
  }
}

export function getErrorHint(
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
      return "Học phần không còn tồn tại (lưu ý backend MVP lưu danh mục trong RAM).";
    case "MODEL_NOT_CONFIGURED":
      return "Kiểm tra biến môi trường QUIZFORGE_LLM_PROVIDER=gemini, QUIZFORGE_LLM_MODEL và GEMINI_API_KEY trước khi khởi động backend.";
    case "MODEL_RATE_LIMIT":
      return "Gemini API đang giới hạn tốc độ (429). Đợi vài giây rồi thử lại hoặc giảm số câu/batch.";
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
        return "Pipeline RAG hiện dùng Ollama cho embedding (mặc định model embeddinggemma tại http://127.0.0.1:11434). Hãy bật Ollama và kéo model embeddinggemma.";
      }
      return "Chưa khởi tạo được embedding provider hoặc ChromaDB ở backend.";
    }
    case "DUPLICATE_QUESTION":
      return "Câu hỏi trùng với câu đã có trong học phần.";
    default:
      return "Vui lòng kiểm tra kết nối backend FastAPI tại cổng 8000.";
  }
}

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
  fetchImpl: typeof fetch = fetch
): Promise<T> {
  const baseUrl = resolveApiBaseUrl();
  const url = `${baseUrl}${path}`;

  let response: Response;
  try {
    response = await fetchImpl(url, init);
  } catch (err) {
    throw new QuizForgeApiError(
      0,
      "NETWORK_ERROR",
      err instanceof Error
        ? `Không kết nối được tới backend: ${err.message}`
        : "Không kết nối được tới backend FastAPI."
    );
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
        fetchImpl
      );
    },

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
        fetchImpl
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
  };
}

export const api = createQuizForgeClient();
