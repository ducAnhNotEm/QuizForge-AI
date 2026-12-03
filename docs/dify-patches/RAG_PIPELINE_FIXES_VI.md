# Tài liệu sửa lỗi pipeline RAG

## 0. Thông tin thay đổi

| Hạng mục | Giá trị |
|---|---|
| Repository | `D:\AI_sinh_cau_hoi\dify` |
| Upstream | `https://github.com/langgenius/dify.git` |
| Base commit | `5f64a161` |
| Phạm vi | Chunking, embedding cache, vector store, rerank |
| Trạng thái | Đã sửa code, đã thêm test, chưa commit |
| Code + test | 9 file, `+521 / -184` |
| Tài liệu | 1 file mới: `docs/RAG_PIPELINE_FIXES_VI.md` |
| Migration DB | Không cần |
| Thay đổi API | Không |
| Thay đổi hành vi chunk size | Không |

### Mục tiêu

Sửa các lỗi có thể làm **sai dữ liệu vector**, **mất nội dung khi chunk**, **sai điểm rerank**, hoặc làm **index chậm bất thường** mà không thay đổi semantics đang được test của Dify.

### Các invariant được bảo vệ

1. **I1 — Embedding alignment:** `embed_documents(texts)` trả về danh sách cùng độ dài với `texts`; phần tử thứ `i` thuộc về `texts[i]`, kể cả khi vector đó là `None`.
2. **I2 — Vector write alignment:** backend vector chỉ nhận hai danh sách `documents` và `embeddings` có cùng độ dài, không chứa `None`, và ghép đúng cặp.
3. **I3 — Chunking termination:** mọi cấu hình splitter hợp lệ phải kết thúc; cấu hình không thể tiến phải báo lỗi rõ ràng.
4. **I4 — Chunking fidelity:** separator là chuỗi literal, không bị diễn giải thành regex; không mất ký tự ngoài ý muốn.
5. **I5 — Rerank alignment:** điểm keyword, điểm vector và document được ghép đúng thứ tự.

---

## 1. Tóm tắt lỗi và cách sửa

| # | Khu vực | Mức độ | Triệu chứng | Cách sửa |
|---|---|---|---|---|
| 1 | `CacheEmbedding` | Cao | Index lớn chạy N+1 query cache | Truy vấn theo batch 500 hash |
| 2 | `CacheEmbedding` | Trung bình | Text trùng bị embed nhiều lần | Dedupe theo hash, fan-out kết quả |
| 3 | `CacheEmbedding` | Cao | Vector NaN/Inf làm lệch hoặc hỏng dữ liệu | Chuẩn hóa theo từng key, giữ `None` đúng vị trí |
| 4 | `Vector` | Cao | Backend nhận `None` hoặc lệch cặp document/vector | Lọc cặp document + vector trước khi ghi |
| 5 | Token splitter | Cao | `chunk_overlap >= tokens_per_chunk` gây vòng lặp vô hạn | Validate window và bước tiến |
| 6 | Fixed splitter | Cao | `". "` bị hiểu là regex, mất ký tự | Đệ quy bằng literal separator |
| 7 | Weight rerank | Cao | `metadata=None` làm lệch điểm các document sau | Luôn thêm một score slot cho mỗi document |
| 8 | Weight rerank | Trung bình | `score_threshold=0.0` bị bỏ qua | Kiểm tra `is not None` |
| 9 | Weight rerank | Trung bình | Vector thiếu/zero-norm gây crash hoặc NaN | Trả `0.0` khi không có hướng vector |

---

## 2. Sửa cache embedding

File: `api/core/rag/embedding/cached_embedding.py`

### 2.1. Lỗi N+1 khi đọc cache

#### Code trước

```python
with session_factory.create_session() as session:
    for i, text in enumerate(texts):
        hash = helper.generate_text_hash(text)
        embedding = session.scalar(
            select(Embedding)
            .where(
                Embedding.model_name == self._model_instance.model_name,
                Embedding.hash == hash,
                Embedding.provider_name == self._model_instance.provider,
            )
            .limit(1)
        )
        if embedding:
            text_embeddings[i] = embedding.get_embedding()
        else:
            embedding_queue_indices.append(i)
```

#### Vấn đề

Với `N` chunk, code phát sinh `N` round-trip DB. Khi index một tài liệu lớn hoặc batch nhiều tài liệu, chi phí này thường lớn hơn cả thời gian gọi provider embedding. Trường hợp cache hit toàn bộ vẫn rất chậm.

#### Code sau

```python
# Bounded ``IN (...)`` size keeps batched cache lookups below backend
# parameter limits (SQLite's historical default is 999) for large index jobs.
_CACHE_LOOKUP_BATCH_SIZE = 500

def _load_cached_vectors(self, hashes: list[str]) -> dict[str, list[float]]:
    """Load every cached vector for this model/provider in bounded queries.

    Preconditions: ``hashes`` are ``helper.generate_text_hash`` values for
    text, or attachment ids for multimodal lookups. They may repeat.
    Postconditions: the returned mapping contains only rows stored for the
    current model and provider. Lookup cost is one query per
    ``_CACHE_LOOKUP_BATCH_SIZE`` distinct hashes instead of one query per
    document, which dominated index time for large batches.
    """
    unique_hashes = list(dict.fromkeys(hashes))
    cached: dict[str, list[float]] = {}
    if not unique_hashes:
        return cached
    with session_factory.create_session() as session:
        for start in range(0, len(unique_hashes), self._CACHE_LOOKUP_BATCH_SIZE):
            batch = unique_hashes[start : start + self._CACHE_LOOKUP_BATCH_SIZE]
            rows = session.scalars(
                select(Embedding).where(
                    Embedding.model_name == self._model_instance.model_name,
                    Embedding.provider_name == self._model_instance.provider,
                    Embedding.hash.in_(batch),
                )
            ).all()
            for row in rows:
                cached.setdefault(row.hash, row.get_embedding())
    return cached
```

#### Phân tích

- `dict.fromkeys` vừa dedupe vừa giữ thứ tự xuất hiện.
- Batch 500 an toàn với giới hạn bind parameter phổ biến; câu query có thêm 2 tham số cố định nên vẫn dưới ngưỡng 999 của SQLite cũ.
- `setdefault` chống ghi đè nếu backend trả về nhiều row trùng hash. Unique constraint hiện tại đã ngăn trường hợp này, nhưng giữ code phòng thủ.
- Chi phí query giảm từ `O(N)` xuống `O(ceil(U / 500))`, với `U` là số hash distinct.

#### Test

`test_cache_lookup_is_batched_across_texts` tạo 501 text đã cache và assert:

- kết quả đủ 501 vector;
- provider không bị gọi;
- số câu `SELECT ... FROM embeddings` không vượt quá 2.

---

### 2.2. Text trùng bị embed nhiều lần

#### Code trước

Mỗi vị trí trong `texts` được đưa vào `embedding_queue_indices`, kể cả khi nhiều vị trí có cùng nội dung. Provider nhận cùng một text nhiều lần và cache cũng có thể ghi trùng.

#### Code sau

```python
def embed_documents(self, texts: list[str]) -> list[list[float]]:
    """Embed search docs, sharing one cache lookup and one vector per text.

    Preconditions: ``texts`` may contain duplicates and may be empty.
    Postconditions: returns a list aligned one-to-one with ``texts``; each
    entry is a cached or freshly normalized vector, or ``None`` when the
    provider returned an unusable vector for that exact text. Duplicate text
    is embedded and stored once per call.
    """
    hashes = [helper.generate_text_hash(text) for text in texts]
    vectors_by_hash = self._load_cached_vectors(hashes)
    missing_hashes = list(dict.fromkeys(h for h in hashes if h not in vectors_by_hash))
    if missing_hashes:
        text_by_hash = dict(zip(hashes, texts, strict=True))
        try:
            self._embed_uncached_texts(
                [text_by_hash[missing_hash] for missing_hash in missing_hashes],
                missing_hashes,
                vectors_by_hash,
            )
        except Exception as ex:
            logger.exception("Failed to embed documents")
            raise ex

    text_embeddings: list[Any] = [vectors_by_hash.get(text_hash) for text_hash in hashes]
    return text_embeddings
```

#### Phân tích

- Chỉ hash chưa có trong cache mới được gửi provider.
- Kết quả được fan-out lại theo danh sách hash ban đầu, nên thứ tự và số lượng không đổi.
- Nếu provider trả thiếu vector, `vectors_by_hash.get(...)` trả `None` đúng tại key bị thiếu, không đẩy vector của text sau lên.

#### Test

`test_duplicate_text_is_embedded_once` assert:

- ba kết quả bằng nhau;
- `invoke_text_embedding` chỉ được gọi một lần với `["repeat"]`;
- database chỉ có một row.

---

### 2.3. Chuẩn hóa vector và vector không hữu hạn

#### Code trước

```python
normalized_embedding = (vector / np.linalg.norm(vector)).tolist()
if np.isnan(normalized_embedding).any():
    logger.warning("Normalized embedding is nan: %s", normalized_embedding)
    continue
```

#### Vấn đề

- Chỉ kiểm tra `NaN`, chưa kiểm tra `Inf`.
- `continue` nằm trong vòng lặp xử lý vector; nếu sau đó có bước thu thập “các vector hợp lệ” rồi zip lại với danh sách index, mọi vector phía sau sẽ lệch một vị trí.

#### Code sau

```python
@staticmethod
def _normalize_vector(vector: Any) -> list[float] | None:
    """L2-normalize one provider vector, returning ``None`` when unusable.

    Preconditions: ``vector`` is the provider's numeric vector for one text.
    Postconditions: returns a finite unit-length Python list, or ``None``
    when normalization fails (NaN/inf components, zero norm, wrong type).
    Never raises; a failure is logged where it happened.
    """
    try:
        # FIXME: type ignore for numpy here
        normalized_embedding = (vector / np.linalg.norm(vector)).tolist()  # type: ignore
        # stackoverflow best way: https://stackoverflow.com/questions/20319813/how-to-check-list-containing-nan
        if not np.isfinite(normalized_embedding).all():
            # for issue #11827  float values are not json compliant
            logger.warning("Normalized embedding is nan or non-finite: %s", normalized_embedding)
            return None
        return normalized_embedding
    except Exception:
        logger.exception("Failed transform embedding")
        return None
```

#### Phân tích

- `np.isfinite` bao phủ cả `NaN`, `+Inf`, `-Inf`.
- Hàm trả `None` thay vì ném exception, để lỗi của một vector không làm hỏng cả batch.
- Vector zero-norm tạo ra `NaN` khi chia và bị loại tại đây.
- Kết quả `None` được giữ đúng index trong mapping key → vector.

#### Test

- `test_nan_vector_is_skipped_and_logged`
- `test_infinite_vector_is_skipped_and_logged`
- `test_nan_vector_does_not_shift_the_vectors_after_it`
- `test_nan_vector_does_not_shift_later_provider_batches`

---

### 2.4. Ghi cache và xử lý race condition

#### Code sau

```python
def _persist_vectors(self, vectors_by_hash: Mapping[str, list[float]], hashes: list[str]) -> None:
    """Persist newly produced vectors once per unique hash.

    Preconditions: ``hashes`` lists the keys produced by this call in
    first-seen order; ``vectors_by_hash`` holds their normalized vectors.
    Postconditions: at most one row per key is committed. A concurrent
    writer winning the unique constraint is tolerated: the transaction is
    rolled back while the already computed vectors stay available to the
    caller.
    """
    new_vectors = [(cache_key, vectors_by_hash[cache_key]) for cache_key in hashes if cache_key in vectors_by_hash]
    if not new_vectors:
        return
    with session_factory.create_session() as session:
        try:
            for cache_key, vector in new_vectors:
                embedding = Embedding(
                    model_name=self._model_instance.model_name,
                    hash=cache_key,
                    provider_name=self._model_instance.provider,
                )
                embedding.set_embedding(vector)
                session.add(embedding)
            session.commit()
        except IntegrityError:
            session.rollback()
```

#### Phân tích

- Dùng `Embedding.set_embedding` thay vì tự `pickle.dumps`, giữ một nơi duy nhất chịu trách nhiệm format lưu vector.
- Chỉ ghi key có vector; key lỗi không tạo row rác.
- Nếu một writer khác đã commit cùng `(model_name, hash, provider_name)`, transaction hiện tại rollback. Vector vẫn nằm trong `vectors_by_hash` và được trả về cho caller, nên lần embed hiện tại không thất bại.
- Đây là best-effort cache: mất cache không làm mất dữ liệu nghiệp vụ.

---

### 2.5. Multimodal

`embed_multimodal_documents` được refactor theo cùng mô hình:

```python
file_ids = [multimodel_document["file_id"] for multimodel_document in multimodel_documents]
vectors_by_key = self._load_cached_vectors(file_ids)
missing_keys = list(dict.fromkeys(file_id for file_id in file_ids if file_id not in vectors_by_key))
if missing_keys:
    document_by_key = dict(zip(file_ids, multimodel_documents, strict=True))
    try:
        self._embed_uncached_multimodal_documents(
            [document_by_key[file_id] for file_id in missing_keys],
            missing_keys,
            vectors_by_key,
        )
    except Exception as ex:
        logger.exception("Failed to embed documents")
        raise ex

multimodel_embeddings: list[Any] = [vectors_by_key.get(file_id) for file_id in file_ids]
return multimodel_embeddings
```

Lợi ích:

- File được tham chiếu nhiều lần chỉ embed một lần.
- Cache lookup dùng batch.
- Vector lỗi của một file không làm lệch file kế tiếp.
- `file_id` là key cache, giữ nguyên semantics cũ.

Test: `test_multimodal_duplicate_file_is_embedded_once`.

---

## 3. Sửa alignment trước khi ghi vector store

File: `api/core/rag/datasource/vdb/vector_factory.py`

### 3.1. Vấn đề

`CacheEmbedding.embed_documents` có thể trả `None` cho một text không có vector usable. Code cũ chuyển nguyên `documents` và `embeddings` cho backend:

```python
self._vector_processor.create(texts=batch, embeddings=batch_embeddings, **kwargs)
```

Nhiều vector backend địa chỉ vector theo **vị trí trong list**. Nếu `batch_embeddings[i] is None`, backend có thể:

- crash vì không parse được `None`; hoặc
- bỏ qua vector nhưng vẫn ghi document, làm document không search được; hoặc
- ghi document thứ `i` với vector của document thứ `i + 1`.

Trường hợp cuối là lỗi dữ liệu im lặng, nguy hiểm hơn crash.

### 3.2. Code sửa

Thêm helper:

```python
@staticmethod
def _align_documents_and_embeddings(
    documents: list[Document], embeddings: list[list[float] | None]
) -> tuple[list[Document], list[list[float]]]:
    """Drop documents whose provider vector is missing.

    Preconditions: ``embeddings`` is aligned index-for-index with
    ``documents``; entries may be ``None`` when the embedding layer dropped
    an unusable (for example NaN) vector.
    Postconditions: returns equal-length lists containing only documents with
    a usable vector, so a backend that addresses vectors by list position
    can never bind a document to its neighbour's vector. Missing vectors are
    logged with the document id and skipped.
    """
    aligned_documents: list[Document] = []
    aligned_embeddings: list[list[float]] = []
    for document, embedding in zip(documents, embeddings, strict=False):
        if embedding is None:
            doc_id = (document.metadata or {}).get("doc_id")
            logger.warning("skip document %s because no usable embedding was produced", doc_id)
        else:
            aligned_documents.append(document)
            aligned_embeddings.append(embedding)
    skipped_count = len(documents) - len(aligned_documents)
    if skipped_count:
        logger.warning("skip %d documents without a usable embedding before vector write", skipped_count)
    return aligned_documents, aligned_embeddings
```

Áp dụng tại ba call site.

#### `create`

```python
batch_embeddings = self._embeddings.embed_documents([document.page_content for document in batch])
logger.info(
    "Embedding batch %s/%s took %s s", i // batch_size + 1, total_batches, time.time() - batch_start
)
aligned_batch, aligned_embeddings = self._align_documents_and_embeddings(batch, batch_embeddings)
if aligned_batch:
    self._vector_processor.create(texts=aligned_batch, embeddings=aligned_embeddings, **kwargs)
```

#### `add_texts`

```python
embeddings = self._embeddings.embed_documents([document.page_content for document in documents])
documents, embeddings = self._align_documents_and_embeddings(documents, embeddings)
if documents:
    self._vector_processor.create(texts=documents, embeddings=embeddings, **kwargs)
```

#### `create_multimodal`

```python
if file_base64_list:
    batch_embeddings = self._embeddings.embed_multimodal_documents(file_base64_list)
    logger.info(
        "Embedding batch %s/%s took %s s",
        i // batch_size + 1,
        total_batches,
        time.time() - batch_start,
    )
    real_batch, batch_embeddings = self._align_documents_and_embeddings(real_batch, batch_embeddings)
    backend_batch = [
        document.model_copy(
            update={
                "metadata": {
                    **document.metadata,
                    "document_id": str(document.metadata["doc_id"]),
                }
            }
        )
        for document in real_batch
    ]
    if backend_batch:
        self._vector_processor.create(texts=backend_batch, embeddings=batch_embeddings, **kwargs)
```

### 3.3. Vì sao không lấp `None` bằng zero vector?

Zero vector không có hướng, sẽ tạo ra similarity bằng 0 với mọi query và làm nhiễu thống kê index. Nó cũng che giấu lỗi provider. Bỏ document lỗi và log `doc_id` là hành vi trung thực hơn; caller có thể retry hoặc re-index riêng.

### 3.4. Test

- `test_create_drops_documents_without_usable_embeddings`
- `test_add_texts_drops_documents_without_usable_embeddings`

Test dùng ba document, vector `[[0.1], None, [0.3]]`, và assert backend chỉ nhận document 1 + 3 với đúng vector.

---

## 4. Sửa vòng lặp vô hạn của token splitter

File: `api/core/rag/splitter/text_splitter.py`

### 4.1. Code trước

```python
splits: list[str] = []
input_ids = tokenizer.encode(text)
start_idx = 0
cur_idx = min(start_idx + tokenizer.tokens_per_chunk, len(input_ids))
chunk_ids = input_ids[start_idx:cur_idx]
while start_idx < len(input_ids):
    splits.append(tokenizer.decode(chunk_ids))
    start_idx += tokenizer.tokens_per_chunk - tokenizer.chunk_overlap
    cur_idx = min(start_idx + tokenizer.tokens_per_chunk, len(input_ids))
    chunk_ids = input_ids[start_idx:cur_idx]
return splits
```

### 4.2. Vấn đề

Nếu `chunk_overlap >= tokens_per_chunk`:

- `chunk_overlap == tokens_per_chunk`: bước tiến bằng 0, `start_idx` không đổi → vòng lặp vô hạn.
- `chunk_overlap > tokens_per_chunk`: bước tiến âm, `start_idx` lùi → vòng lặp vô hạn hoặc index âm.

Đây là lỗi treo worker, có thể làm đầy RAM vì `splits` tăng mãi.

### 4.3. Code sau

```python
def split_text_on_tokens(*, text: str, tokenizer: Tokenizer) -> list[str]:
    """Split incoming text and return chunks using tokenizer.

    Preconditions: ``tokenizer.tokens_per_chunk`` is positive and
    ``tokenizer.chunk_overlap`` is smaller than it.
    Postconditions: every returned chunk is decoded from at most
    ``tokens_per_chunk`` tokens and the window advances on every iteration, so
    the call always terminates.

    Raises:
        ValueError: when the window cannot advance. A zero step used to loop
            forever because ``start_idx`` never changed.
    """
    step = tokenizer.tokens_per_chunk - tokenizer.chunk_overlap
    if tokenizer.tokens_per_chunk <= 0:
        raise ValueError("tokens_per_chunk must be greater than 0")
    if step <= 0:
        raise ValueError(
            f"chunk_overlap ({tokenizer.chunk_overlap}) must be smaller than tokens_per_chunk "
            f"({tokenizer.tokens_per_chunk}) so token windows advance"
        )

    splits: list[str] = []
    input_ids = tokenizer.encode(text)
    start_idx = 0
    cur_idx = min(start_idx + tokenizer.tokens_per_chunk, len(input_ids))
    chunk_ids = input_ids[start_idx:cur_idx]
    while start_idx < len(input_ids):
        splits.append(tokenizer.decode(chunk_ids))
        start_idx += step
        cur_idx = min(start_idx + tokenizer.tokens_per_chunk, len(input_ids))
        chunk_ids = input_ids[start_idx:cur_idx]
    return splits
```

### 4.4. Test

- `test_token_splitting_rejects_zero_progress_window`
- `test_token_splitting_rejects_non_positive_window`

---

## 5. Sửa fixed splitter dùng regex ngoài ý muốn

File: `api/core/rag/splitter/fixed_text_splitter.py`

### 5.1. Code trước

```python
def recursive_split_text(self, text: str) -> list[str]:
    ...
    for i, _s in enumerate(self._separators):
        if _s == "":
            separator = _s
            break
        if _s in text:
            separator = _s
            new_separators = self._separators[i + 1 :]
            break
    ...
    if not new_separators:
        final_chunks.append(s)
    else:
        other_info = self._split_text(s, new_separators)
        final_chunks.extend(other_info)
```

### 5.2. Vấn đề

`self._split_text` của `RecursiveCharacterTextSplitter` dùng `re.split(separator, text)`. Vì vậy separator literal `". "` bị hiểu là regex:

- `.` khớp **mọi ký tự**;
- chuỗi `". "` khớp “một ký tự bất kỳ + dấu cách”.

Ví dụ:

```text
中文。word0 word1 word2
```

Khi nhánh đệ quy chọn separator `". "`, `re.split` có thể ăn ký tự cuối của `word0`, làm mất nội dung. Đây là lỗi im lặng: chunk vẫn được tạo, nhưng text đã bị biến dạng.

### 5.3. Code sau

```python
class FixedRecursiveCharacterTextSplitter(EnhanceRecursiveCharacterTextSplitter):
    """Split on a user-chosen literal separator before recursing.

    Preconditions: ``fixed_separator`` and ``separators`` are literal strings,
    not regular expressions.
    Postconditions: nested splitting only ever uses the configured literal
    separators, so content is never consumed by an unintended regex match such
    as ``". "`` matching any character that precedes a space.
    """

    ...

    def recursive_split_text(self, text: str, separators: list[str] | None = None) -> list[str]:
        """Split ``text`` recursively using literal separators.

        Preconditions: ``separators`` (default: the configured list) is ordered
        from coarsest to finest and may end with ``""`` for character splitting.
        Unlike :meth:`RecursiveCharacterTextSplitter._split_text`, separators are
        matched and split literally.
        Postconditions: every finer separator is tried in order before falling
        back to character splitting, and separator characters are never consumed
        by regex metacharacters.
        """
        active_separators = self._separators if separators is None else separators
        if not active_separators:
            return [text]

        final_chunks = []
        separator = active_separators[-1]
        new_separators = []

        for i, _s in enumerate(active_separators):
            if _s == "":
                separator = _s
                break
            if _s in text:
                separator = _s
                new_separators = active_separators[i + 1 :]
                break

        if separator:
            splits = re.split(r" +", text) if separator == " " else text.split(separator)
            if self._keep_separator:
                splits = [s + separator for s in splits[:-1]] + splits[-1:]
        else:
            splits = list(text)
        ...
        if not new_separators:
            final_chunks.append(s)
        else:
            other_info = self.recursive_split_text(s, new_separators)
            final_chunks.extend(other_info)
```

### 5.4. Phân tích

- `text.split(separator)` là literal cho mọi separator, trừ `" "`.
- `" "` vẫn dùng `re.split(r" +", text)` để gộp nhiều dấu cách liên tiếp, giữ hành vi cũ.
- `active_separators` rỗng trả `[text]` thay vì `IndexError`.
- `keep_separator` được xử lý giống nhánh cũ.
- Không thay đổi default separators hay cách đo chunk size.

### 5.5. Test

- `test_recursive_fallback_treats_separators_literally`: tạo text `中文。` + 40 từ, split với `chunk_size=40`; assert mọi `wordN` còn nguyên.
- `test_recursive_split_with_empty_separator_list_returns_text`: separator list rỗng trả nguyên text.

---

## 6. Sửa rerank

File: `api/core/rag/rerank/weight_rerank.py`

### 6.1. Lệch điểm keyword khi `metadata=None`

#### Code trước

```python
documents_keywords = []
for document in documents:
    document_keywords = keyword_table_handler.extract_keywords(document.page_content, None)
    if document.metadata is not None:
        document.metadata["keywords"] = document_keywords
        documents_keywords.append(document_keywords)
```

#### Vấn đề

Nếu document thứ `i` có `metadata=None`, nó không được thêm vào `documents_keywords`. Khi `_calculate_keyword_score` trả list ngắn hơn `documents`, `zip(documents, query_scores, query_vector_scores)` trong `run` ghép document `i + 1` với score của document `i`. Toàn bộ điểm phía sau lệch một slot.

#### Code sau

```python
documents_keywords = []
for document in documents:
    # Keep one keyword list per document, even when metadata is absent,
    # so TF-IDF scores stay aligned with `documents` when they are
    # zipped together in `run`. Dropping an entry here used to shift
    # every later document's keyword score onto its neighbour.
    document_keywords = keyword_table_handler.extract_keywords(document.page_content, None)
    if document.metadata is not None:
        document.metadata["keywords"] = document_keywords
    documents_keywords.append(document_keywords)
```

### 6.2. `score_threshold=0.0` bị bỏ qua

#### Code trước

```python
if score_threshold and score < score_threshold:
    continue
```

#### Vấn đề

`0.0` là falsy. Người dùng đặt threshold `0.0` để loại điểm âm, nhưng điều kiện không chạy.

#### Code sau

```python
if score_threshold is not None and score < score_threshold:
    continue
```

### 6.3. Cosine với vector thiếu hoặc zero-norm

#### Code trước

```python
if document.metadata and "score" in document.metadata:
    query_vector_scores.append(document.metadata["score"])
else:
    ...
    cosine_sim = dot_product / (norm_vec1 * norm_vec2)
    query_vector_scores.append(cosine_sim)
```

#### Vấn đề

- `document.vector is None` vẫn đi vào nhánh tính toán; `np.array(None)` tạo object array và `np.dot` có thể lỗi.
- `norm_vec1 * norm_vec2 == 0` gây chia cho 0, sinh `inf`/`NaN` hoặc warning.

#### Code sau

```python
if document.metadata and "score" in document.metadata:
    query_vector_scores.append(document.metadata["score"])
elif document.vector is None:
    # A hit without a stored vector cannot contribute a similarity;
    # score it at zero instead of building a numpy object array.
    query_vector_scores.append(0.0)
else:
    ...
    # calculate cosine similarity; a zero/NaN norm has no direction
    denominator = norm_vec1 * norm_vec2
    cosine_sim = float(dot_product / denominator) if denominator > 0 else 0.0
    query_vector_scores.append(cosine_sim)
```

### 6.4. Test

- `test_keyword_scores_stay_aligned_when_metadata_is_missing`
- `test_cosine_treats_missing_and_zero_vectors_as_zero`

---

## 7. Test đã thêm

| File | Test | Bảo vệ |
|---|---|---|
| `api/tests/unit_tests/core/rag/embedding/test_cached_embedding.py` | `test_cache_lookup_is_batched_across_texts` | I1, hiệu năng cache |
| | `test_duplicate_text_is_embedded_once` | I1, dedupe |
| | `test_multimodal_duplicate_file_is_embedded_once` | I1, multimodal |
| | `test_infinite_vector_is_skipped_and_logged` | I1, vector hữu hạn |
| `api/tests/unit_tests/core/rag/datasource/vdb/test_vector_factory.py` | `test_create_drops_documents_without_usable_embeddings` | I2 |
| | `test_add_texts_drops_documents_without_usable_embeddings` | I2 |
| `api/tests/unit_tests/core/rag/splitter/test_text_splitter.py` | `test_token_splitting_rejects_zero_progress_window` | I3 |
| | `test_token_splitting_rejects_non_positive_window` | I3 |
| | `test_recursive_fallback_treats_separators_literally` | I4 |
| | `test_recursive_split_with_empty_separator_list_returns_text` | I4 |
| `api/tests/unit_tests/core/rag/rerank/test_rerank_model.py` | `test_keyword_scores_stay_aligned_when_metadata_is_missing` | I5 |
| | `test_cosine_treats_missing_and_zero_vectors_as_zero` | I5 |

Lệnh chạy khi có môi trường chuẩn:

```bash
make test TARGET_TESTS=./api/tests/unit_tests/core/rag/embedding/test_cached_embedding.py
make test TARGET_TESTS=./api/tests/unit_tests/core/rag/datasource/vdb/test_vector_factory.py
make test TARGET_TESTS=./api/tests/unit_tests/core/rag/splitter/test_text_splitter.py
make test TARGET_TESTS=./api/tests/unit_tests/core/rag/rerank/test_rerank_model.py
```

---

## 8. Kiểm chứng đã thực hiện

### 8.1. Compile

```bash
python -m py_compile \
  api/core/rag/embedding/cached_embedding.py \
  api/core/rag/datasource/vdb/vector_factory.py \
  api/core/rag/splitter/fixed_text_splitter.py \
  api/core/rag/splitter/text_splitter.py \
  api/core/rag/rerank/weight_rerank.py
```

Kết quả: pass.

### 8.2. Standalone harness

Do API yêu cầu Python `~=3.13.0` trong khi máy hiện có Python 3.12 và chưa cài `uv`, các harness độc lập được dùng để kiểm tra logic đã sửa.

| Harness | Kết quả |
|---|---|
| `verify_splitters.py` | PASS token guard, fixed splitter fidelity, literal `". "`, empty separators |
| `verify_cached_embedding.py` | PASS batching, dedupe, NaN alignment, provider batching, multimodal |
| `verify_vector_rerank.py` | PASS vector alignment, metadata `None`, missing/zero vector |

### 8.3. Chưa chạy

- Full pytest của repo.
- `make lint`, `make type-check`.
- Integration test cần Docker/DB thật.

Các bước này cần Python 3.13 + `uv` và môi trường CI tương ứng.

---

## 9. Ảnh hưởng và rollback

### Ảnh hưởng tích cực

- Index giảm số query cache từ `N` xuống `ceil(U / 500)`.
- Không ghi document với vector sai.
- Không treo worker khi cấu hình token splitter sai.
- Không mất ký tự khi separator chứa regex metacharacter.
- Rerank không lệch điểm khi metadata thiếu.

### Ảnh hưởng cần lưu ý

- Document có vector lỗi sẽ **không được ghi** thay vì ghi với vector `None`/sai. Đây là thay đổi có chủ đích; cần theo dõi warning `skip document ...`.
- Cache embedding vẫn là best-effort. Nếu commit cache thất bại do race, vector hiện tại vẫn dùng được nhưng không được lưu cho lần sau.
- Không thay đổi chunk size semantics. Việc chuyển sang token-aware chunking vẫn là thay đổi riêng, cần config và test hồi quy.

### Dữ liệu cũ

Không cần migration schema. Tuy nhiên, nếu trước đây đã index tài liệu gặp vector `None`/NaN, có thể tồn tại segment bị gắn sai vector. Nên:

1. Tìm warning `skip document` hoặc lỗi provider trong log cũ.
2. Re-index các dataset từng gặp lỗi embedding.
3. Kiểm tra retrieval quality trước/sau trên một tập câu hỏi đại diện.

### Rollback

Các thay đổi không có migration. Có thể rollback bằng:

```bash
git checkout -- \
  api/core/rag/embedding/cached_embedding.py \
  api/core/rag/datasource/vdb/vector_factory.py \
  api/core/rag/splitter/fixed_text_splitter.py \
  api/core/rag/splitter/text_splitter.py \
  api/core/rag/rerank/weight_rerank.py \
  api/tests/unit_tests/core/rag/embedding/test_cached_embedding.py \
  api/tests/unit_tests/core/rag/datasource/vdb/test_vector_factory.py \
  api/tests/unit_tests/core/rag/splitter/test_text_splitter.py \
  api/tests/unit_tests/core/rag/rerank/test_rerank_model.py
```

---

## 10. Đề xuất giai đoạn tiếp theo

1. **Token-aware chunk sizing**
   - Hiện `EnhanceRecursiveCharacterTextSplitter` cố ý đo bằng ký tự.
   - Chuyển sang token cần config riêng, migration/rollout theo dataset, và test lại toàn bộ splitter.
2. **Contextual retrieval**
   - Prepend tiêu đề tài liệu/mục vào text trước khi embed.
   - Cần đo recall trước/sau vì làm tăng chi phí embedding.
3. **Retrieval evaluation**
   - Xây bộ câu hỏi + ground truth.
   - Đo recall@k, nDCG@k, latency trước khi thay đổi chunking hay model.
4. **Upsert cache embedding**
   - Cân nhắc `INSERT ... ON CONFLICT DO NOTHING` để tránh rollback toàn batch khi có ghi đồng thời.
5. **Quan sát vận hành**
   - Metric: cache hit ratio, số vector bị skip, thời gian index theo batch, tỷ lệ query lỗi.

---

## 11. File thay đổi

```text
api/core/rag/embedding/cached_embedding.py
api/core/rag/datasource/vdb/vector_factory.py
api/core/rag/splitter/fixed_text_splitter.py
api/core/rag/splitter/text_splitter.py
api/core/rag/rerank/weight_rerank.py
api/tests/unit_tests/core/rag/embedding/test_cached_embedding.py
api/tests/unit_tests/core/rag/datasource/vdb/test_vector_factory.py
api/tests/unit_tests/core/rag/splitter/test_text_splitter.py
api/tests/unit_tests/core/rag/rerank/test_rerank_model.py
docs/RAG_PIPELINE_FIXES_VI.md
```
