#!/usr/bin/env python3
"""Kiểm nguồn văn bản của registry và sinh bảng ánh xạ điều khoản → đoạn văn bản.

Registry (`data/policies.yaml`) là nguồn sự thật. Script này kiểm ba thứ mà mắt
người sẽ bỏ sót khi corpus lớn lên, rồi sinh `data/policy_docs/_index.md`:

  1. Mọi `clause_code` có `source_doc` + `anchor_text`, và tệp nguồn tồn tại.
  2. `anchor_text` **định vị được** trong tệp, và định vị **duy nhất**.
  3. Với văn bản nội bộ: câu chữ nói với khách trong tệp khớp `citation_customer`.
     Hai bản của cùng một câu là hai bản sẽ lệch.

Chạy: make docs-policy
Cổng CI: chạy lại rồi `git diff --exit-code data/policy_docs/_index.md`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "data" / "policy_docs"
REGISTRY = ROOT / "data" / "policies.yaml"

#: Câu chữ nói với khách, nằm trong blockquote dưới mục "Nội dung thông báo".
CITATION = re.compile(r"^\*\*\d+\.\d+\. Nội dung thông báo cho khách hàng\.\*\*\n\n> (.+)$", re.M)
CLAUSE_MARK = re.compile(r"^\*\*Mã tra cứu:\*\* `([A-Z0-9-]+)`$", re.M)


def excerpt(text: str, anchor: str, limit: int = 400) -> str:
    """Đoạn văn bản bắt đầu từ anchor — đúng thứ truy hồi pha 1 trả về."""
    i = text.index(anchor)
    return text[i : i + limit].strip()


def main() -> int:
    pols = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    errors: list[str] = []
    rows: list[str] = []

    for pol in sorted(pols, key=lambda p: (p["source_type"], p["clause_code"])):
        code, doc, anchor = pol["clause_code"], pol.get("source_doc"), pol.get("anchor_text")
        if not doc or not anchor:
            errors.append(f"{code}: thiếu source_doc hoặc anchor_text")
            continue
        path = DOCS / doc
        if not path.exists():
            errors.append(f"{code}: không có tệp nguồn {doc}")
            continue
        text = path.read_text(encoding="utf-8")
        hits = text.count(anchor)
        if hits == 0:
            errors.append(f"{code}: anchor không định vị được trong {doc}\n      anchor: {anchor}")
            continue
        if hits > 1:
            errors.append(f"{code}: anchor xuất hiện {hits} lần trong {doc} — không định vị duy nhất")
            continue

        # Văn bản nội bộ: đối chiếu câu chữ cho khách.
        if pol["source_type"] != "phap_ly":
            found = None
            marks = [(m.start(), m.group(1)) for m in CLAUSE_MARK.finditer(text)]
            for m in CITATION.finditer(text):
                above = [c for pos, c in marks if pos < m.start()]
                if above and above[-1] == code:
                    found = m.group(1).strip()
            if found != pol["citation_customer"]:
                errors.append(
                    f"{code}: câu chữ cho khách lệch registry\n"
                    f"      registry: {pol['citation_customer']}\n"
                    f"      văn bản : {found or '(không tìm thấy)'}"
                )
                continue

        rows.append(
            f"| `{code}` | `{pol['source_type']}` | [`{doc}`]({doc}) | `{anchor[:64]}…` | "
            f"{pol['effective_from']} | {pol['outcome']} |"
        )

    if errors:
        print(f"❌ {len(errors)} lỗi nguồn văn bản:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    by_type: dict[str, int] = {}
    for p in pols:
        by_type[p["source_type"]] = by_type.get(p["source_type"], 0) + 1
    breakdown = " · ".join(f"{n} `{t}`" for t, n in sorted(by_type.items()))

    body = f"""<!-- TỆP SINH TỰ ĐỘNG bởi scripts/gen_policy_docs_index.py — sửa registry hoặc văn bản nguồn, đừng sửa đây -->

# Ánh xạ điều khoản → văn bản nguồn

{len(rows)}/{len(pols)} điều khoản định vị được về một đoạn cụ thể trong một văn bản có thật: {breakdown}.

| `clause_code` | `source_type` | `source_doc` | `anchor_text` | Hiệu lực từ | `outcome` |
|---|---|---|---|---|---|
{chr(10).join(rows)}

## Cách dùng

Truy hồi trích dẫn pha 1 đi từ `clause_code` → tra `source_doc` + `anchor_text` trong [`../policies.yaml`](../policies.yaml) → mở tệp → định vị bằng `anchor_text` → đọc phần thân điều đó. **Không có bước sinh nào**, nên không bịa được.

**Đổi tiêu đề điều = đổi anchor.** Chạy `make docs-policy`; nó fail nếu anchor không định vị được, định vị trùng, hoặc câu chữ cho khách lệch registry.
"""
    (DOCS / "_index.md").write_text(body, encoding="utf-8")
    print(f"✅ {len(rows)}/{len(pols)} điều khoản: anchor định vị duy nhất, câu chữ khớp registry")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
