"""CLI: python scripts/build_policy_vector_index.py."""

# Khi chạy theo đường dẫn ``scripts/...``, Python chỉ thêm thư mục scripts vào
# sys.path. Thêm root để câu lệnh Docker được ghi trong README hoạt động nguyên
# văn, không bắt người dùng phải đặt PYTHONPATH thủ công.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.services.policy_index_service import build_policy_vector_index  # noqa: E402

if __name__ == "__main__":
    print(f"Indexed {build_policy_vector_index()} policy chunks.")
