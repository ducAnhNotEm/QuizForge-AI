# Patch RAG Dify (lưu trữ tham khảo)

Thư mục này lưu lại các sửa lỗi RAG đã thực hiện trong bản clone Dify
(`langgenius/dify`, base commit `5f64a161`) trước khi xóa clone khỏi máy.

Đây **không phải** một phần runtime của QuizForge. Các ý tưởng đã được viết
lại trong `backend/embeddings.py` và `backend/retrieval.py`; patch chỉ để tra
cứu hoặc gửi upstream.

## Nội dung

- `dify-rag-fixes.patch`: diff cho 5 file code + 4 file test.
- `RAG_PIPELINE_FIXES_VI.md`: giải thích chi tiết từng lỗi và cách sửa.

## Cách áp dụng lại (nếu cần)

```bash
git clone https://github.com/langgenius/dify.git
cd dify
git checkout 5f64a161
git apply /path/to/dify-rag-fixes.patch
```

Patch chỉ chạm pipeline RAG (chunking, embedding cache, vector write, rerank),
không đổi schema DB hay API.
