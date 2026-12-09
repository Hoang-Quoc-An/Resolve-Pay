"""Dựng Chroma index và JSON chunk cache từ tài liệu chính sách Markdown & PDF (Doc 28 & R4).

Kết hợp 3 nguồn tài liệu chính thống:
1. Policy Registry (data/policies.yaml): Các điều khoản nghiệp vụ chuẩn có mã clause_code.
2. Tài liệu Markdown (data/policy_docs/**/*.md): Các thông tư, nghị định, SOP nội bộ.
3. Tài liệu PDF có Text Layer (data/policy_docs/**/*.pdf): Các quy định, tài liệu dạng PDF được phê duyệt.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, cast

from src.config import get_settings
from src.services.pdf_policy_loader import compute_content_hash, load_trusted_pdf_policies
from src.services.policy_service import get_policy_citation, get_policy_registry

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
POLICY_DOCS_DIR = ROOT / "data" / "policy_docs"
INDEX_CHUNKS_PATH = ROOT / "data" / "policy_index_chunks.json"
MANIFEST_PATH = ROOT / "data" / "policy_index_manifest.json"


def _chroma_dir() -> Path:
    return Path(get_settings().chroma_persist_dir)


def _sanitize_id(text: str) -> str:
    """Chuẩn hóa chuỗi tên đường dẫn làm ID chunk an toàn."""
    return re.sub(r"[^a-zA-Z0-9_\-]", "_", text).strip("_")


def parse_markdown_chunks(filepath: Path, base_dir: Path | None = None) -> list[dict[str, Any]]:
    """Phân tách 1 file markdown thành các Chunks an toàn, không trùng lặp ID."""
    root_base = base_dir or POLICY_DOCS_DIR
    try:
        rel_path = str(filepath.relative_to(root_base))
    except ValueError:
        rel_path = filepath.name

    clean_rel_path = _sanitize_id(rel_path)
    content = filepath.read_text(encoding="utf-8")
    raw_sections = re.split(r"(?=\n##\s+)", content)
    chunks: list[dict[str, Any]] = []

    doc_category = rel_path.split("/")[0] if "/" in rel_path else "general"

    for idx, sec in enumerate(raw_sections):
        sec = sec.strip()
        if not sec:
            continue

        heading_match = re.match(r"^##\s+(.+)$", sec, re.MULTILINE)
        heading = heading_match.group(1).strip() if heading_match else f"Mục {idx + 1}"

        clause_match = re.search(
            r"(?:Mã tra cứu|Ma tra cuu|clause_code|Mã điều khoản|Ma dieu khoan):\s*`?([A-Z0-9\-_]+)`?",
            sec[:1000],
            re.IGNORECASE,
        )
        clause_code = clause_match.group(1) if clause_match else None

        sec_hash = compute_content_hash(sec)
        # ID định danh an toàn chống va chạm 128-bit: thư mục + section + 32-hex hash
        chunk_id = f"md_{clean_rel_path}_s{idx + 1}_{sec_hash[:32]}"

        excerpt = sec.replace("\n", " ")
        if len(excerpt) > 250:
            excerpt = f"{excerpt[:247]}..."

        chunks.append(
            {
                "chunk_id": chunk_id,
                "doc_id": doc_category,
                "source_doc": rel_path,
                "source_type": doc_category,
                "clause_code": clause_code,
                "heading": heading,
                "page": None,
                "content_hash": sec_hash,
                "body": sec,
                "excerpt": excerpt,
                "citation_customer": f"{heading} ({rel_path})",
            }
        )

    return chunks


def collect_all_policy_chunks(
    docs_dir: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Thu thập toàn bộ chunks từ 3 nguồn: Registry, Markdown và PDF."""
    target_dir = docs_dir or POLICY_DOCS_DIR
    all_chunks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # 1. Registry Chunks (Ưu tiên cao nhất cho tra cứu điều khoản nghiệp vụ)
    for policy in get_policy_registry():
        clause_code = policy.clause_code
        if not clause_code:
            continue
        citation = get_policy_citation(clause_code)
        if citation is None:
            continue

        customer_citation = str(policy.citation_customer or "")
        excerpt = str(citation.get("excerpt", ""))
        text_body = f"{customer_citation}\n{excerpt}"
        chunk_hash = compute_content_hash(f"{clause_code}:{text_body}")

        chunk_id = clause_code
        seen_ids.add(chunk_id)
        all_chunks.append(
            {
                "chunk_id": chunk_id,
                "clause_code": clause_code,
                "source_doc": str(citation["source_doc"]),
                "source_type": str(citation.get("source_type", "registry")),
                "heading": str(citation.get("anchor_text", "")),
                "page": citation.get("page"),
                "content_hash": chunk_hash,
                "citation_customer": customer_citation,
                "body": text_body,
                "excerpt": excerpt[:250] + ("..." if len(excerpt) > 250 else ""),
            }
        )

    # 2. Markdown Files trong policy_docs/
    if target_dir.exists():
        for filepath in sorted(target_dir.rglob("*.md")):
            if filepath.name.startswith(("_", ".")) or filepath.name.startswith("README"):
                continue
            md_chunks = parse_markdown_chunks(filepath, base_dir=target_dir)
            for mc in md_chunks:
                if mc["chunk_id"] not in seen_ids:
                    seen_ids.add(mc["chunk_id"])
                    all_chunks.append(mc)

    # 3. PDF Files có Text Layer trong policy_docs/
    pdf_chunks, skipped_pdfs = load_trusted_pdf_policies(target_dir)
    for pc in pdf_chunks:
        if pc["chunk_id"] not in seen_ids:
            seen_ids.add(pc["chunk_id"])
            all_chunks.append(pc)

    return all_chunks, skipped_pdfs


def load_manifest() -> dict[str, str]:
    """Tải manifest băm nội dung để phục vụ index incremental."""
    if MANIFEST_PATH.exists():
        try:
            return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_manifest(manifest: dict[str, str]) -> None:
    """Lưu manifest băm nội dung sau khi index thành công."""
    try:
        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("Không thể lưu manifest index: %s", exc)


def build_policy_vector_index(
    docs_dir: Path | None = None,
    force_rebuild: bool = False,
) -> int:
    """Tạo hoặc cập nhật incremental ChromaDB vector store và JSON chunk index.

    Hỗ trợ:
    - Incremental Indexing: Chỉ embedding lại chunk mới hoặc bị sửa đổi.
    - Orphan Clean-up: Tự động xóa các chunk cũ / mồ côi khi tài liệu bị xóa hoặc đổi tên.
    """
    all_chunks, skipped_pdfs = collect_all_policy_chunks(docs_dir)

    # 1. Lưu ra JSON file để BM25 & Static Fallback sử dụng
    INDEX_CHUNKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(INDEX_CHUNKS_PATH, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    # 2. Xây dựng Vector Index trong ChromaDB
    try:
        import chromadb

        persist_dir = _chroma_dir()
        persist_dir.mkdir(parents=True, exist_ok=True)

        chroma_client = chromadb.PersistentClient(path=str(persist_dir))

        manifest = {} if force_rebuild else load_manifest()
        new_manifest: dict[str, str] = {}

        chunks_to_upsert: list[dict[str, Any]] = []
        for c in all_chunks:
            cid = c["chunk_id"]
            chash = c.get("content_hash", "")
            new_manifest[cid] = chash
            if force_rebuild or manifest.get(cid) != chash:
                chunks_to_upsert.append(c)

        if force_rebuild:
            try:
                chroma_client.delete_collection("policy_chunks")
            except Exception:
                pass

        collection = chroma_client.get_or_create_collection(
            name="policy_chunks", metadata={"embedding_provider": "chroma-default"}
        )

        # Xóa các chunk mồ côi (Orphaned entries cleanup) khi file bị xóa hoặc đổi tên
        active_ids = set(new_manifest.keys())
        orphaned_ids = [old_id for old_id in manifest.keys() if old_id not in active_ids]
        if orphaned_ids:
            try:
                collection.delete(ids=orphaned_ids)
                logger.info("Đã dọn dẹp %d chunk mồ côi khỏi ChromaDB", len(orphaned_ids))
            except Exception as exc:
                logger.debug("Lỗi khi xóa chunk mồ côi: %s", exc)

        if chunks_to_upsert:
            ids = [c["chunk_id"] for c in chunks_to_upsert]
            documents = [
                f"{c.get('clause_code') or ''}\n{c.get('citation_customer') or ''}\n{c.get('heading') or ''}\n{c.get('body') or ''}"
                for c in chunks_to_upsert
            ]
            # Giá trị được dựng ở đây đều là scalar Chroma hợp lệ. Stub của
            # Chroma 1.x dùng union có ``SparseVector`` riêng và mypy không
            # thu hẹp được ``list`` invariant từ dict scalar; cast chỉ nằm ở
            # biên SDK, không làm lỏng dữ liệu nội bộ.
            metadatas = [
                {
                    "clause_code": str(c.get("clause_code") or ""),
                    "source_doc": str(c.get("source_doc") or ""),
                    "source_type": str(c.get("source_type") or ""),
                    "heading": str(c.get("heading") or ""),
                    "page": str(c.get("page") or ""),
                    "content_hash": str(c.get("content_hash") or ""),
                }
                for c in chunks_to_upsert
            ]

            batch_size = 100
            for i in range(0, len(ids), batch_size):
                collection.upsert(
                    ids=ids[i : i + batch_size],
                    documents=documents[i : i + batch_size],
                    metadatas=cast(Any, metadatas[i : i + batch_size]),
                )
            logger.info("Đã upsert %d/%d chunks vào ChromaDB", len(chunks_to_upsert), len(all_chunks))
        else:
            logger.info("Chính sách không thay đổi, giữ nguyên index ChromaDB (%d chunks)", len(all_chunks))

        save_manifest(new_manifest)

    except Exception as exc:
        logger.warning("Không thể lưu vào ChromaDB, hệ thống vẫn hoạt động bằng JSON/BM25: %s", exc)

    if skipped_pdfs:
        for sk in skipped_pdfs:
            logger.info("PDF bỏ qua: %s (%s)", sk["file"], sk["reason"])

    return len(all_chunks)


if __name__ == "__main__":
    count = build_policy_vector_index()
    print(f"Indexed {count} policy chunks.")
