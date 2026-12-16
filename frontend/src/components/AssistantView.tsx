"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Bot,
  FileText,
  History,
  Loader2,
  Lock,
  MessageCircle,
  Plus,
  Send,
  Sparkles,
  Trash2,
  User,
} from "lucide-react";
import { api, QuizForgeApiError } from "@/lib/api";
import {
  canSendAssistantMessage,
  citationLocation,
  isDocumentMissing,
  resolveRequestDocumentId,
  scopeLabel,
} from "@/lib/assistant";
import type {
  AssistantConversationDetail,
  AssistantConversationSummary,
  AssistantMessage,
  AssistantMode,
  Course,
  DocumentRecord,
  TutorCitation,
} from "@/lib/types";

interface AssistantViewProps {
  course: Course | null;
  documents: DocumentRecord[];
  learnerId: string;
  onOpenWorkspace: () => void;
}

const MODE_META: Array<{ id: AssistantMode; label: string; hint: string }> = [
  { id: "qa", label: "Hỏi đáp", hint: "Trả lời trực tiếp câu hỏi" },
  {
    id: "explain",
    label: "Giải thích",
    hint: "Giải thích từ đơn giản đến chi tiết",
  },
  { id: "summary", label: "Tóm tắt", hint: "Tóm tắt các ý chính của tài liệu" },
];

const STARTER_PROMPTS = [
  "Tóm tắt những ý chính của tài liệu này",
  "Giải thích khái niệm quan trọng nhất trong tài liệu",
  "Cho ví dụ thực tế về nội dung đang học",
];

function toQuizForgeError(err: unknown, fallback: string): QuizForgeApiError {
  if (err instanceof QuizForgeApiError) return err;
  return new QuizForgeApiError(500, "ASSISTANT_ERROR", fallback);
}

function formatTime(value: string): string {
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(value));
  } catch {
    return "";
  }
}

function CitationList({ citations }: { citations: TutorCitation[] }) {
  if (citations.length === 0) return null;
  return (
    <div className="mt-3 border-t border-outline-variant/30 pt-2">
      <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-outline">
        Nguồn trích dẫn
      </p>
      <div className="flex flex-wrap gap-1.5">
        {citations.map((citation) => (
          <details
            key={`${citation.chunk_id}-${citation.source_id}`}
            className="max-w-full"
          >
            <summary className="flex cursor-pointer list-none items-center gap-1 rounded-full border border-primary/25 bg-primary-fixed/40 px-2.5 py-1 text-[11px] font-medium text-primary">
              <FileText className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span className="truncate">
                [{citation.source_id}] {citation.file_name} ·{" "}
                {citationLocation(citation)}
              </span>
            </summary>
            <p className="mt-1 max-w-xl whitespace-pre-wrap rounded-lg border border-outline-variant/30 bg-surface-container-lowest p-2 text-[11px] leading-relaxed text-on-surface-variant">
              {citation.snippet}
            </p>
          </details>
        ))}
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: AssistantMessage }) {
  const isUser = message.role === "user";
  return (
    <div className={`flex gap-2.5 ${isUser ? "flex-row-reverse" : ""}`}>
      <div
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${
          isUser
            ? "bg-primary text-on-primary"
            : "bg-surface-container-high text-primary"
        }`}
        aria-hidden="true"
      >
        {isUser ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
      </div>
      <div
        className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
          isUser
            ? "bg-primary text-on-primary"
            : "bg-surface-container-low text-on-surface"
        }`}
      >
        <p className="whitespace-pre-wrap break-words">{message.content}</p>
        {!isUser && <CitationList citations={message.citations} />}
      </div>
    </div>
  );
}

export function AssistantView({
  course,
  documents,
  learnerId,
  onOpenWorkspace,
}: AssistantViewProps) {
  const courseId = course?.id ?? null;

  const [conversations, setConversations] = useState<
    AssistantConversationSummary[]
  >([]);
  const [activeConversation, setActiveConversation] =
    useState<AssistantConversationDetail | null>(null);
  const [scopeDocumentId, setScopeDocumentId] = useState("");
  const [mode, setMode] = useState<AssistantMode>("qa");
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [pendingUser, setPendingUser] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<QuizForgeApiError | null>(
    null
  );
  const [sendError, setSendError] = useState<QuizForgeApiError | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const requestSeqRef = useRef(0);
  const courseIdRef = useRef<string | null>(courseId);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    courseIdRef.current = courseId;
  }, [courseId]);

  const loadConversations = useCallback(
    async (targetCourseId: string) => {
      setHistoryLoading(true);
      setHistoryError(null);
      try {
        const items = await api.listConversations(targetCourseId, learnerId);
        if (courseIdRef.current !== targetCourseId) return;
        setConversations(items);
      } catch (err) {
        if (courseIdRef.current !== targetCourseId) return;
        setHistoryError(
          toQuizForgeError(err, "Không tải được lịch sử hội thoại.")
        );
      } finally {
        if (courseIdRef.current === targetCourseId) {
          setHistoryLoading(false);
        }
      }
    },
    [learnerId]
  );

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    requestSeqRef.current += 1;
    setActiveConversation(null);
    setPendingUser(null);
    setSendError(null);
    setHistoryError(null);
    setDraft("");
    setMode("qa");
    setScopeDocumentId("");
    setConversations([]);
    setSending(false);
    setOpeningId(null);
    if (!courseId) return;
    void loadConversations(courseId);
  }, [courseId, learnerId, loadConversations]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // A document can be deleted from the workspace while the chat is open. For
  // a not-yet-started conversation, fall back to the whole course instead of
  // sending a stale document_id; a conversation already bound to the missing
  // document shows a notice and blocks sending until a new chat starts.
  useEffect(() => {
    if (activeConversation) return;
    if (scopeDocumentId && isDocumentMissing(scopeDocumentId, documents)) {
      setScopeDocumentId("");
    }
  }, [activeConversation, documents, scopeDocumentId]);

  const messageCount = activeConversation?.messages.length ?? 0;
  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messageCount, pendingUser, sending]);

  const startNewConversation = useCallback(() => {
    requestSeqRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    setActiveConversation(null);
    setPendingUser(null);
    setSendError(null);
    setDraft("");
    setScopeDocumentId("");
    setMode("qa");
    setSending(false);
  }, []);

  const sendMessage = async (raw: string) => {
    const targetCourseId = courseIdRef.current;
    const text = raw.trim();
    if (
      !targetCourseId ||
      !canSendAssistantMessage({
        courseId: targetCourseId,
        draft: text,
        sending,
      })
    ) {
      return;
    }

    const seq = requestSeqRef.current + 1;
    requestSeqRef.current = seq;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    const requestDocumentId = resolveRequestDocumentId(
      activeConversation,
      scopeDocumentId
    );
    setSending(true);
    setSendError(null);
    setPendingUser(text);
    setDraft("");

    try {
      const answer = await api.assistantChat(
        targetCourseId,
        {
          learner_id: learnerId,
          document_id: requestDocumentId,
          conversation_id: activeConversation?.conversation_id ?? null,
          message: text,
          mode,
        },
        { signal: controller.signal }
      );
      if (requestSeqRef.current !== seq) return;

      const conversationDocumentId = activeConversation
        ? activeConversation.document_id
        : requestDocumentId;
      setActiveConversation((previous) => {
        const messages = previous?.messages ?? [];
        return {
          conversation_id: answer.conversation_id,
          course_id: targetCourseId,
          learner_id: learnerId,
          document_id: previous
            ? previous.document_id
            : conversationDocumentId,
          created_at: previous?.created_at ?? answer.created_at,
          updated_at: answer.created_at,
          message_count: messages.length + 2,
          messages: [
            ...messages,
            {
              message_id: `local-user-${answer.message_id}`,
              role: "user",
              content: text,
              citations: [],
              created_at: answer.created_at,
            },
            {
              message_id: answer.message_id,
              role: "assistant",
              content: answer.answer,
              citations: answer.citations,
              created_at: answer.created_at,
            },
          ],
        };
      });
      setScopeDocumentId(conversationDocumentId ?? "");
      setPendingUser(null);
      void loadConversations(targetCourseId);
    } catch (err) {
      if (requestSeqRef.current !== seq) return;
      if (err instanceof QuizForgeApiError && err.code === "REQUEST_ABORTED") {
        return;
      }
      setSendError(
        toQuizForgeError(err, "Không gửi được câu hỏi cho trợ lý.")
      );
      setPendingUser(null);
      setDraft(text);
    } finally {
      if (requestSeqRef.current === seq) {
        setSending(false);
        abortRef.current = null;
      }
    }
  };

  const openConversation = async (conversationId: string) => {
    const targetCourseId = courseIdRef.current;
    if (!targetCourseId) return;
    const seq = requestSeqRef.current + 1;
    requestSeqRef.current = seq;
    abortRef.current?.abort();
    abortRef.current = null;
    setOpeningId(conversationId);
    setSendError(null);
    setHistoryError(null);
    setPendingUser(null);
    try {
      const detail = await api.getConversation(
        targetCourseId,
        conversationId,
        learnerId
      );
      if (requestSeqRef.current !== seq) return;
      setActiveConversation(detail);
      setScopeDocumentId(detail.document_id ?? "");
    } catch (err) {
      if (requestSeqRef.current !== seq) return;
      setHistoryError(toQuizForgeError(err, "Không mở được hội thoại."));
    } finally {
      if (requestSeqRef.current === seq) setOpeningId(null);
    }
  };

  const removeConversation = async (item: AssistantConversationSummary) => {
    const targetCourseId = courseIdRef.current;
    if (!targetCourseId) return;
    const label = scopeLabel(item.document_id, documents);
    const confirmed =
      typeof window === "undefined" ||
      window.confirm(`Xóa hội thoại “${label}”? Nội dung hỏi đáp sẽ bị xóa.`);
    if (!confirmed) return;

    setDeletingId(item.conversation_id);
    setHistoryError(null);
    try {
      await api.deleteConversation(
        targetCourseId,
        item.conversation_id,
        learnerId
      );
      setConversations((previous) =>
        previous.filter(
          (conversation) =>
            conversation.conversation_id !== item.conversation_id
        )
      );
      if (
        activeConversation?.conversation_id === item.conversation_id
      ) {
        startNewConversation();
      }
    } catch (err) {
      setHistoryError(toQuizForgeError(err, "Không xóa được hội thoại."));
    } finally {
      setDeletingId(null);
    }
  };

  const historyList = (() => {
    if (historyLoading) {
      return (
        <div className="flex items-center gap-2 px-1 py-3 text-xs text-on-surface-variant">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          Đang tải lịch sử...
        </div>
      );
    }
    if (historyError) {
      return (
        <div
          role="alert"
          className="rounded-xl bg-error-container/60 px-2.5 py-2 text-[11px] text-on-error-container"
        >
          <p className="font-semibold">{historyError.message}</p>
          <p className="mt-0.5">{historyError.hint}</p>
        </div>
      );
    }
    if (conversations.length === 0) {
      return (
        <p className="px-1 py-3 text-[11px] leading-relaxed text-on-surface-variant">
          Chưa có hội thoại nào. Câu hỏi đầu tiên sẽ tự tạo hội thoại mới.
        </p>
      );
    }
    return (
      <ul className="space-y-1">
        {conversations.map((item) => {
          const isActive =
            activeConversation?.conversation_id === item.conversation_id;
          return (
            <li key={item.conversation_id}>
              <div
                className={`flex items-start gap-1 rounded-xl px-2 py-2 ${
                  isActive
                    ? "bg-primary-fixed/60"
                    : "hover:bg-surface-container"
                }`}
              >
                <button
                  type="button"
                  onClick={() => void openConversation(item.conversation_id)}
                  aria-current={isActive ? "true" : undefined}
                  className="min-w-0 flex-1 cursor-pointer text-left"
                >
                  <span className="flex items-center gap-1 text-xs font-semibold text-on-surface">
                    {openingId === item.conversation_id ? (
                      <Loader2
                        className="h-3 w-3 shrink-0 animate-spin"
                        aria-hidden="true"
                      />
                    ) : null}
                    <span className="truncate">
                      {scopeLabel(item.document_id, documents)}
                    </span>
                  </span>
                  <span className="mt-0.5 block truncate text-[11px] text-on-surface-variant">
                    {item.message_count} tin nhắn · {formatTime(item.updated_at)}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => void removeConversation(item)}
                  disabled={deletingId === item.conversation_id}
                  aria-label={`Xóa hội thoại ${scopeLabel(
                    item.document_id,
                    documents
                  )}`}
                  className="cursor-pointer rounded-lg p-1 text-outline transition-colors hover:bg-error-container/60 hover:text-error disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {deletingId === item.conversation_id ? (
                    <Loader2
                      className="h-3.5 w-3.5 animate-spin"
                      aria-hidden="true"
                    />
                  ) : (
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    );
  })();

  if (!course) {
    return (
      <div className="mx-auto max-w-2xl rounded-2xl bg-surface-container-lowest p-8 text-center shadow-sm">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-primary-fixed text-primary">
          <MessageCircle className="h-7 w-7" />
        </div>
        <h1 className="font-headline text-2xl font-bold text-on-surface">
          Trợ lý học tập
        </h1>
        <p className="mt-2 text-sm text-on-surface-variant">
          Chọn hoặc tạo một học phần có tài liệu để bắt đầu hỏi đáp. Trợ lý chỉ
          trả lời dựa trên nội dung tài liệu và luôn kèm trích dẫn nguồn.
        </p>
        <button
          type="button"
          onClick={onOpenWorkspace}
          className="mt-5 cursor-pointer rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-on-primary transition-colors hover:bg-primary-container"
        >
          Mở không gian học
        </button>
      </div>
    );
  }

  const activeDocumentId = activeConversation
    ? activeConversation.document_id ?? ""
    : scopeDocumentId;
  const activeDocumentMissing = isDocumentMissing(
    activeDocumentId,
    documents
  );
  const boundDocumentMissing =
    Boolean(activeConversation) && activeDocumentMissing;
  const canSend =
    !boundDocumentMissing &&
    canSendAssistantMessage({
      courseId,
      draft,
      sending,
    });
  const messages = activeConversation?.messages ?? [];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-surface-container-lowest p-4 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-primary to-primary-container text-on-primary shadow-sm">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="font-headline text-lg font-bold text-on-surface">
              Trợ lý học tập
            </h1>
            <p className="text-xs text-on-surface-variant">
              Hỏi đáp dựa trên tài liệu của học phần, có trích dẫn nguồn
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={startNewConversation}
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-primary px-3.5 py-2 text-xs font-semibold text-on-primary transition-colors hover:bg-primary-container"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          Hội thoại mới
        </button>
      </div>

      <div className="grid gap-4 lg:h-[calc(100dvh-15rem)] lg:min-h-[560px] lg:grid-cols-[280px_1fr]">
        <aside className="hidden min-h-0 flex-col rounded-2xl bg-surface-container-lowest p-3 shadow-sm lg:flex">
          <div className="mb-2 flex items-center justify-between px-1">
            <span className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-outline">
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              Lịch sử
            </span>
            <span className="rounded-full bg-surface-container px-2 py-0.5 text-[10px] font-semibold text-on-surface-variant">
              {conversations.length}
            </span>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">{historyList}</div>
        </aside>

        <details className="rounded-2xl bg-surface-container-lowest p-3 shadow-sm lg:hidden">
          <summary className="flex cursor-pointer list-none items-center justify-between text-xs font-bold text-on-surface">
            <span className="flex items-center gap-1.5">
              <History className="h-4 w-4" aria-hidden="true" />
              Lịch sử hội thoại ({conversations.length})
            </span>
            <span className="text-[11px] font-medium text-primary">
              Mở / đóng
            </span>
          </summary>
          <div className="mt-2 max-h-60 overflow-y-auto">{historyList}</div>
        </details>

        <section className="flex min-h-[520px] min-w-0 flex-col overflow-hidden rounded-2xl bg-surface-container-lowest shadow-sm lg:min-h-0">
          <div className="border-b border-outline-variant/25 px-4 py-3">
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex min-w-[180px] flex-1 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wide text-outline">
                Phạm vi
                <select
                  aria-label="Phạm vi tài liệu"
                  value={activeDocumentId}
                  onChange={(event) => setScopeDocumentId(event.target.value)}
                  disabled={Boolean(activeConversation) || sending}
                  className="rounded-lg border border-outline-variant/40 bg-surface-container-lowest px-2.5 py-1.5 text-xs font-semibold normal-case tracking-normal text-on-surface outline-none focus:ring-2 focus:ring-primary disabled:cursor-not-allowed disabled:opacity-70"
                >
                  <option value="">Toàn học phần</option>
                  {activeDocumentMissing ? (
                    <option value={activeDocumentId}>
                      {activeDocumentId}
                    </option>
                  ) : null}
                  {documents.map((document) => (
                    <option key={document.doc_id} value={document.doc_id}>
                      {document.file_name}
                    </option>
                  ))}
                </select>
              </label>

              <div className="flex flex-col gap-1">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-outline">
                  Chế độ
                </span>
                <div
                  role="group"
                  aria-label="Chế độ trả lời"
                  className="flex rounded-lg bg-surface-container p-0.5"
                >
                  {MODE_META.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      title={item.hint}
                      aria-pressed={mode === item.id}
                      onClick={() => setMode(item.id)}
                      disabled={sending}
                      className={`cursor-pointer rounded-md px-2.5 py-1 text-[11px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                        mode === item.id
                          ? "bg-surface-container-lowest text-primary shadow-xs"
                          : "text-on-surface-variant hover:text-on-surface"
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <p className="mt-2 flex items-center gap-1 text-[11px] text-on-surface-variant">
              <Lock className="h-3 w-3 shrink-0" aria-hidden="true" />
              {activeConversation
                ? "Phạm vi cố định cho hội thoại này. Bấm “Hội thoại mới” để đổi phạm vi."
                : `Đang hỏi trong: ${scopeLabel(activeDocumentId, documents)}`}
            </p>
          </div>

          {boundDocumentMissing ? (
            <div
              role="alert"
              className="flex items-start gap-2 border-b border-error/20 bg-error-container/50 px-4 py-2.5 text-xs text-on-error-container"
            >
              <AlertCircle
                className="mt-0.5 h-4 w-4 shrink-0"
                aria-hidden="true"
              />
              <div>
                <p className="font-semibold">
                  Tài liệu của hội thoại này đã bị xóa khỏi học phần.
                </p>
                <p className="mt-0.5">
                  Câu trả lời cũ vẫn được giữ trong lịch sử. Tạo hội thoại mới
                  để hỏi tiếp trên phạm vi khác.
                </p>
                <button
                  type="button"
                  onClick={startNewConversation}
                  className="mt-1.5 cursor-pointer rounded-lg bg-primary px-2.5 py-1 text-[11px] font-semibold text-on-primary transition-colors hover:bg-primary-container"
                >
                  Tạo hội thoại mới
                </button>
              </div>
            </div>
          ) : null}

          <div
            ref={scrollRef}
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            aria-label="Nội dung hội thoại"
            className="flex-1 space-y-4 overflow-y-auto px-4 py-4"
          >
            {messages.length === 0 && !pendingUser ? (
              <div className="flex min-h-[280px] flex-col items-center justify-center text-center">
                <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-primary-fixed text-primary">
                  <MessageCircle className="h-6 w-6" aria-hidden="true" />
                </div>
                <h2 className="font-headline text-base font-bold text-on-surface">
                  Hỏi bất cứ điều gì từ tài liệu
                </h2>
                <p className="mt-1 max-w-md text-xs leading-relaxed text-on-surface-variant">
                  Trợ lý chỉ dùng nội dung tài liệu của học phần. Nếu tài liệu
                  không có thông tin, trợ lý sẽ nói rõ thay vì suy đoán.
                </p>
                {documents.length === 0 ? (
                  <p className="mt-3 text-xs text-on-surface-variant">
                    Học phần chưa có tài liệu.{" "}
                    <button
                      type="button"
                      onClick={onOpenWorkspace}
                      className="cursor-pointer font-semibold text-primary hover:underline"
                    >
                      Tải tài liệu lên
                    </button>{" "}
                    để có nguồn trả lời.
                  </p>
                ) : null}
                <div className="mt-4 flex max-w-xl flex-wrap justify-center gap-2">
                  {STARTER_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => void sendMessage(prompt)}
                      disabled={sending}
                      className="cursor-pointer rounded-full border border-primary/25 bg-primary-fixed/30 px-3 py-1.5 text-[11px] font-medium text-primary transition-colors hover:bg-primary-fixed/60 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <>
                {messages.map((message) => (
                  <MessageBubble key={message.message_id} message={message} />
                ))}
                {pendingUser ? (
                  <div className="flex flex-row-reverse gap-2.5">
                    <div
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-on-primary"
                      aria-hidden="true"
                    >
                      <User className="h-4 w-4" />
                    </div>
                    <div className="max-w-[85%] rounded-2xl bg-primary px-3.5 py-2.5 text-sm leading-relaxed text-on-primary">
                      <p className="whitespace-pre-wrap break-words">
                        {pendingUser}
                      </p>
                    </div>
                  </div>
                ) : null}
                {sending ? (
                  <div
                    role="status"
                    className="flex items-center gap-2 pl-10 text-xs text-on-surface-variant"
                  >
                    <Loader2
                      className="h-3.5 w-3.5 animate-spin"
                      aria-hidden="true"
                    />
                    Trợ lý đang đọc tài liệu và soạn câu trả lời...
                  </div>
                ) : null}
              </>
            )}
          </div>

          <div className="border-t border-outline-variant/25 px-3 py-3">
            {sendError ? (
              <div
                role="alert"
                className="mb-2 flex items-start gap-2 rounded-xl bg-error-container/60 px-3 py-2 text-xs text-on-error-container"
              >
                <AlertCircle
                  className="mt-0.5 h-4 w-4 shrink-0"
                  aria-hidden="true"
                />
                <div>
                  <p className="font-semibold">{sendError.message}</p>
                  <p className="mt-0.5">{sendError.hint}</p>
                </div>
              </div>
            ) : null}

            <div className="flex items-end gap-2">
              <textarea
                aria-label="Câu hỏi cho trợ lý"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void sendMessage(draft);
                  }
                }}
                rows={2}
                maxLength={10_000}
                placeholder="Hỏi về nội dung tài liệu..."
                className="max-h-32 min-h-[46px] flex-1 resize-none rounded-xl border border-outline-variant/40 bg-surface-container-lowest px-3 py-2.5 text-sm text-on-surface outline-none placeholder:text-outline focus:ring-2 focus:ring-primary"
              />
              <button
                type="button"
                onClick={() => void sendMessage(draft)}
                disabled={!canSend}
                aria-label="Gửi câu hỏi"
                className="flex h-[46px] w-[46px] shrink-0 cursor-pointer items-center justify-center rounded-xl bg-primary text-on-primary transition-colors hover:bg-primary-container disabled:cursor-not-allowed disabled:opacity-50"
              >
                {sending ? (
                  <Loader2
                    className="h-5 w-5 animate-spin"
                    aria-hidden="true"
                  />
                ) : (
                  <Send className="h-5 w-5" aria-hidden="true" />
                )}
              </button>
            </div>
            <p className="mt-1 text-[10px] text-outline">
              Enter để gửi · Shift+Enter xuống dòng · Trợ lý có thể bỏ sót, hãy
              kiểm tra trích dẫn.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}
