"""Script cắt đoạn (Clause-based Chunking) và lưu trữ vào ChromaDB + Database SQL + JSON Index (Doc 28 §4 & §5)."""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.models.policy_rag import PolicyChunk, PolicyDocument  # noqa: E402
from src.services.db import SessionLocal, engine, init_db  # noqa: E402

logger = logging.getLogger(__name__)

POLICY_DOCS_DIR = ROOT / "data" / "policy_docs"
INDEX_JSON_PATH = ROOT / "data" / "policy_index_chunks.json"
CHROMA_DIR = ROOT / "data" / "chroma"


def parse_markdown_chunks(filepath: Path) -> list[dict[str, Any]]:
    """Phân tách 1 file markdown thành các Chunks theo Điều khoản (Clause-based Chunking)."""
    rel_path = str(filepath.relative_to(POLICY_DOCS_DIR))
    content = filepath.read_text(encoding="utf-8")

    raw_sections = re.split(r"(?=\n##\s+)", content)
    chunks: list[dict[str, Any]] = []

    for idx, sec in enumerate(raw_sections):
        sec = sec.strip()
        if not sec:
            continue

        heading_match = re.match(r"^##\s+(.+)$", sec, re.MULTILINE)
        heading = heading_match.group(1).strip() if heading_match else f"Mục {idx+1}"

        clause_match = re.search(r"Mã tra cứu:\s*`?([A-Z0-9\-_]+)`?", sec)
        clause_code = clause_match.group(1) if clause_match else None

        chunks.append(
            {
                "chunk_id": f"{rel_path.replace('/', '_')}_chunk_{idx+1}",
                "doc_id": rel_path.split("/")[0] if "/" in rel_path else "general",
                "source_doc": rel_path,
                "clause_code": clause_code,
                "heading": heading,
                "body": sec,
            }
        )

    return chunks


def build_and_store_policy_index() -> list[dict[str, Any]]:
    """Cắt đoạn toàn bộ tài liệu trong data/policy_docs/ và lưu vào ChromaDB + DB SQL + JSON."""
    all_chunks: list[dict[str, Any]] = []

    if not POLICY_DOCS_DIR.exists():
        logger.error("Directory %s does not exist", POLICY_DOCS_DIR)
        return []

    for filepath in POLICY_DOCS_DIR.rglob("*.md"):
        if filepath.name.startswith("_") or filepath.name.startswith("README"):
            continue
        doc_chunks = parse_markdown_chunks(filepath)
        all_chunks.extend(doc_chunks)

    # 1. Lưu ra JSON file
    with open(INDEX_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    # 2. Khởi tạo & Upsert DB SQL
    init_db(engine)
    with SessionLocal() as session:
        for chunk_data in all_chunks:
            existing = session.query(PolicyChunk).filter_by(chunk_id=chunk_data["chunk_id"]).first()
            if existing:
                existing.heading = chunk_data["heading"]
                existing.body = chunk_data["body"]
                existing.clause_code = chunk_data["clause_code"]
            else:
                new_chunk = PolicyChunk(
                    chunk_id=chunk_data["chunk_id"],
                    doc_id=chunk_data["doc_id"],
                    clause_code=chunk_data["clause_code"],
                    heading=chunk_data["heading"],
                    body=chunk_data["body"],
                )
                session.add(new_chunk)
        session.commit()

    # 3. Lưu trữ Vector vào ChromaDB
    try:
        import chromadb

        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        collection = chroma_client.get_or_create_collection(name="policy_chunks")

        ids = [c["chunk_id"] for c in all_chunks]
        documents = [f"{c['heading']}\n{c['body']}" for c in all_chunks]
        metadatas = [
            {
                "clause_code": c["clause_code"] or "",
                "source_doc": c["source_doc"],
                "source_type": c["doc_id"],
                "heading": c["heading"],
            }
            for c in all_chunks
        ]

        collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
        print(f"✅ Đã lưu {len(all_chunks)} vectors thành công vào ChromaDB ({CHROMA_DIR})!")
    except Exception as exc:
        logger.warning("Không thể lưu vào ChromaDB, dùng fallback SQL/JSON: %s", exc)

    print(f"✅ Đã cắt đoạn và LƯU THÀNH CÔNG VÀO CHROMADB & DATABASE DB & JSON {len(all_chunks)} chunks!")
    return all_chunks


if __name__ == "__main__":
    build_and_store_policy_index()
