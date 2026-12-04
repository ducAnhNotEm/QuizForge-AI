# Tích hợp kỹ thuật RAG từ Dify vào QuizForge

Tài liệu này ghi lại **những kỹ thuật cụ thể đã lấy từ Dify** và cách chúng
được viết lại cho pipeline của QuizForge. Mục tiêu là học từ Dify, không phải
đưa repo Dify vào dự án.

## 1. Nguyên tắc

- Chỉ port **ý tưởng + bất biến** đã kiểm chứng, viết lại theo code và test
  hiện có của QuizForge.
- Không thêm dependency mới, không đổi schema API hay response envelope.
- Mỗi kỹ thuật phải có test hồi quy bảo vệ đúng bất biến mà nó mang lại.

## 2. Đã tích hợp

### 2.1. Dedupe văn bản trước khi gọi embedding provider

**Nguồn ý tưởng:** `CacheEmbedding` của Dify dedupe text theo hash trước khi
gọi provider và fan-out vector về đúng vị trí.

**Vấn đề trong tài liệu môn học:** heading, footer, caption hình, câu mở đầu
chương thường lặp y nguyên ở nhiều trang. Nếu embed từng chunk, provider bị
gọi lại cho cùng một nội dung, làm chậm index và tốn quota.

**Cách áp dụng:** `backend/embeddings.py`

- `_unique_with_positions(values)` trả về danh sách giá trị duy nhất (giữ thứ
  tự xuất hiện) và vị trí của từng input gốc.
- `OllamaEmbeddingProvider._embed` và `GeminiEmbeddingProvider.embed_documents`
  chỉ gửi văn bản duy nhất tới provider, sau đó fan-out vector về đúng vị trí.
- Kết quả vẫn **có đúng một vector cho mỗi chunk**, kể cả khi chunk trùng nhau.

**Test:** `tests/test_embeddings.py`

- `test_duplicate_document_texts_are_embedded_once_and_fanned_back_out`
- `test_duplicate_texts_do_not_consume_extra_provider_batches`
- `test_unique_with_positions_preserves_alignment`

### 2.2. Hybrid weighted rerank (vector + từ khóa)

**Nguồn ý tưởng:** `WeightRerank` của Dify trộn điểm keyword với điểm vector,
kèm các bất biến:

- mỗi document có đúng một score slot;
- `score_threshold=0.0` vẫn là threshold thật (`is not None`);
- vector thiếu/zero-norm đóng góp `0.0`, không tạo NaN hay lệch vị trí.

**Vấn đề:** tìm kiếm thuần vector có thể bỏ sót thuật ngữ kỹ thuật chính xác
(ví dụ "nhị phân", "O(log n)") khi embedding model ưu tiên ngữ nghĩa.

**Cách áp dụng:** `backend/retrieval.py`

- `keyword_overlap_score(query, text)`: tỷ lệ token truy vấn xuất hiện trong
  chunk, tokenize Unicode-aware nên giữ được tiếng Việt.
- `weighted_rerank(hits, query, keyword_weight)`:
  `score = (1-w) * vector_score + w * keyword_score`.
- `CourseRetriever.retrieve` và `retrieve_context` nhận `keyword_weight`:
  - `None` = tắt, giữ hành vi cũ;
  - `0.0` = chỉ vector;
  - `1.0` = chỉ từ khóa.
- `min_score` được áp dụng **sau** rerank, trên điểm cuối cùng. `0.0` không bị
  coi là "không đặt" như bug cũ của Dify.
- `distance` giữ nguyên nghĩa khoảng cách vector gốc; chỉ `score` trở thành
  điểm hybrid.

**Mặc định:** `DEFAULT_KEYWORD_WEIGHT = 0.25` trong `backend/app.py`, đủ để
từ khóa phá thế hòa mà không lấn át tín hiệu vector.

**Test:** `tests/test_retrieval.py`

- `test_keyword_overlap_score_matches_whole_terms_case_insensitively`
- `test_weighted_rerank_promotes_exact_terms_and_keeps_one_score_per_hit`
- `test_weighted_rerank_treats_missing_vector_score_as_zero`
- `test_weighted_rerank_rejects_invalid_weight`
- `test_retrieve_with_keyword_weight_can_beat_a_higher_vector_score`
- `test_retrieve_rejects_invalid_keyword_weight`
- `test_min_score_zero_is_a_real_threshold_not_unset`

## 3. Bất biến Dify đã có sẵn trong QuizForge

Ba lỗi Dify sửa không cần port vì QuizForge đã chặn từ trước; test được thêm
để khóa hành vi.

| Bất biến Dify | QuizForge đã làm gì | Test |
|---|---|---|
| I3 — chunking luôn tiến | `chunk_document` từ chối `overlap >= chunk_size`; `_split_page` có guard `next_start > start` | `test_overlap_must_be_smaller_than_chunk_size` |
| I2 — không ghi document lệch vector | `_validated_embeddings` từ chối sai số lượng, vector rỗng, NaN/Inf trước khi ghi | `test_mismatched_embedding_count_is_rejected_before_write`, `test_non_finite_embeddings_are_rejected_before_write` |
| I5 — threshold `0.0` | `retrieval` dùng `is not None` | `test_min_score_zero_is_a_real_threshold_not_unset` |

**I4 — literal separator:** không áp dụng. Chunker của QuizForge dùng biểu
thức chính quy **có chủ đích** để cắt theo đoạn/câu/dòng, không nhận
separator literal từ người dùng, nên không có bug `". "` bị hiểu là regex.

## 4. Chưa tích hợp (và lý do)

| Kỹ thuật Dify | Lý do chưa lấy |
|---|---|
| Cache embedding bền vững theo DB | QuizForge chưa có DB; cần đo cache hit ratio và chốt nơi lưu trước |
| Token-aware chunk sizing | Đổi cách đo chunk sẽ đổi toàn bộ vector đã index; cần re-index + đo recall trước/sau |
| Contextual retrieval (prepend tiêu đề mục) | Tăng chi phí embedding; cần bộ câu hỏi ground truth để chứng minh có lợi |
| Rerank bằng model cross-encoder | Cần thêm model/dependency và latency budget; keyword rerank đã giải quyết phần lớn ca phổ biến |
| Multimodal embedding | QuizForge hiện chỉ nhận PDF/DOCX/TXT có lớp chữ |

## 5. Cách dùng

```http
GET /api/courses/{course_id}/search?q=...&keyword_weight=0.25
```

- Bỏ `keyword_weight` để dùng mặc định của server (`AppServices.keyword_weight`).
- Đặt `keyword_weight=0` để tắt hybrid trên từng request.

Trong code:

```python
retrieve_context(
    query="tìm kiếm nhị phân",
    course_id=course_id,
    embedder=embedder,
    vector_store=store,
    keyword_weight=0.25,
)
```

## 6. Liên hệ với Dify

`dify/` chỉ là nguồn tham khảo trong lúc nghiên cứu, **không phải một phần của
QuizForge-AI** và chưa từng nằm trong git. Sau khi các kỹ thuật trên được port
kèm test, clone đã được xóa khỏi máy.

Các sửa RAG gốc trong Dify được lưu lại dưới dạng patch nhỏ để tra cứu:

- `docs/dify-patches/dify-rag-fixes.patch` (base commit `5f64a161`)
- `docs/dify-patches/RAG_PIPELINE_FIXES_VI.md`

Đây là tư liệu tham khảo, không được import vào runtime.
