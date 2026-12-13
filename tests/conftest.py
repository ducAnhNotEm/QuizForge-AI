import os
import sys
from pathlib import Path

# Make `import backend...` work when pytest is run from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The real app persists to SQLite by default; unit tests must never touch the
# developer's database file. Individual persistence tests opt in explicitly.
os.environ.setdefault("QUIZFORGE_DB_PATH", "memory")

# `backend.app` calls load_dotenv(), which would otherwise let a developer's
# real backend/.env (for example an OpenAI-compatible provider) change the
# provider defaults that tests assert on. Pin the local providers instead;
# individual tests override these with monkeypatch when they need to.
os.environ.setdefault("QUIZFORGE_LLM_PROVIDER", "ollama")
os.environ.setdefault("QUIZFORGE_LLM_MODEL", "test-model")
os.environ.setdefault("QUIZFORGE_EMBEDDING_PROVIDER", "ollama")
os.environ.setdefault("QUIZFORGE_EMBEDDING_MODEL", "embeddinggemma")
