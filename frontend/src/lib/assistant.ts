import type {
  AssistantConversationSummary,
  DocumentRecord,
  TutorCitation,
} from "./types.ts";

/** File name for a document id, or null when the course has no such document. */
export function findDocumentName(
  documentId: string | null | undefined,
  documents: DocumentRecord[]
): string | null {
  if (!documentId) return null;
  return (
    documents.find((document) => document.doc_id === documentId)?.file_name ??
    null
  );
}

/** Human label for the retrieval scope shown in the chat header. */
export function scopeLabel(
  documentId: string | null | undefined,
  documents: DocumentRecord[]
): string {
  if (!documentId) return "Toàn học phần";
  return findDocumentName(documentId, documents) ?? documentId;
}

/** "Trang 42" when the chunk has a page, otherwise "Đoạn 7". */
export function citationLocation(
  citation: Pick<TutorCitation, "page" | "chunk_index">
): string {
  if (citation.page != null) return `Trang ${citation.page}`;
  return `Đoạn ${citation.chunk_index + 1}`;
}

/**
 * A conversation fixes its retrieval scope at creation time. Until the learner
 * starts a new conversation, requests must keep using that document even if
 * the scope selector was changed; a new conversation may use the new choice.
 */
export function resolveRequestDocumentId(
  conversation: Pick<AssistantConversationSummary, "document_id"> | null,
  selectedDocumentId: string | null
): string | null {
  if (conversation) return conversation.document_id;
  const trimmed = (selectedDocumentId ?? "").trim();
  return trimmed ? trimmed : null;
}

export function canSendAssistantMessage(args: {
  courseId: string | null;
  draft: string;
  sending: boolean;
  maxLength?: number;
}): boolean {
  const message = args.draft.trim();
  if (!args.courseId || args.sending || !message) return false;
  const limit = args.maxLength ?? 10_000;
  return message.length <= limit;
}

/**
 * True when a non-empty document id is no longer in the course document list,
 * for example because it was deleted from the workspace while the chat is open.
 */
export function isDocumentMissing(
  documentId: string | null | undefined,
  documents: DocumentRecord[]
): boolean {
  if (!documentId) return false;
  return !documents.some((document) => document.doc_id === documentId);
}
