import assert from "node:assert/strict";
import test from "node:test";
import {
  canSendAssistantMessage,
  citationLocation,
  isDocumentMissing,
  resolveRequestDocumentId,
  scopeLabel,
} from "../assistant.ts";
import type { DocumentRecord } from "../types.ts";

const documents: DocumentRecord[] = [
  {
    doc_id: "doc_1",
    course_id: "course_1",
    file_name: "bai-giang.pdf",
    sha256: "abc",
    page_count: 10,
    chunk_count: 7,
    created_at: "2026-12-15T10:00:00Z",
  },
  {
    doc_id: "doc_2",
    course_id: "course_1",
    file_name: "bai-tap.docx",
    sha256: "def",
    page_count: 3,
    chunk_count: 4,
    created_at: "2026-12-15T11:00:00Z",
  },
];

test("scope label prefers the document file name and falls back safely", () => {
  assert.equal(scopeLabel(null, documents), "Toàn học phần");
  assert.equal(scopeLabel("", documents), "Toàn học phần");
  assert.equal(scopeLabel("doc_1", documents), "bai-giang.pdf");
  assert.equal(scopeLabel("doc_missing", documents), "doc_missing");
});

test("citation location uses page when available and chunk index otherwise", () => {
  assert.equal(citationLocation({ page: 2, chunk_index: 0 }), "Trang 2");
  assert.equal(citationLocation({ page: null, chunk_index: 4 }), "Đoạn 5");
});

test("an existing conversation keeps its document scope until a new one starts", () => {
  assert.equal(
    resolveRequestDocumentId({ document_id: "doc_1" }, "doc_2"),
    "doc_1"
  );
  assert.equal(resolveRequestDocumentId({ document_id: "doc_1" }, null), "doc_1");
  assert.equal(
    resolveRequestDocumentId({ document_id: null }, "doc_2"),
    null
  );
});

test("a new conversation uses the selected scope, or the whole course", () => {
  assert.equal(resolveRequestDocumentId(null, "doc_2"), "doc_2");
  assert.equal(resolveRequestDocumentId(null, "  doc_2  "), "doc_2");
  assert.equal(resolveRequestDocumentId(null, ""), null);
  assert.equal(resolveRequestDocumentId(null, null), null);
});

test("send is blocked without a course, while sending, or for empty drafts", () => {
  assert.equal(
    canSendAssistantMessage({ courseId: null, draft: "hỏi", sending: false }),
    false
  );
  assert.equal(
    canSendAssistantMessage({
      courseId: "course_1",
      draft: "   ",
      sending: false,
    }),
    false
  );
  assert.equal(
    canSendAssistantMessage({
      courseId: "course_1",
      draft: "hỏi",
      sending: true,
    }),
    false
  );
  assert.equal(
    canSendAssistantMessage({
      courseId: "course_1",
      draft: "hỏi",
      sending: false,
    }),
    true
  );
  assert.equal(
    canSendAssistantMessage({
      courseId: "course_1",
      draft: "123456",
      sending: false,
      maxLength: 5,
    }),
    false
  );
});

test("isDocumentMissing detects a document deleted from the course", () => {
  assert.equal(isDocumentMissing(null, documents), false);
  assert.equal(isDocumentMissing("", documents), false);
  assert.equal(isDocumentMissing("doc_1", documents), false);
  assert.equal(isDocumentMissing("doc_deleted", documents), true);
});
