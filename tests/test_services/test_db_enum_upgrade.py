"""Nâng cấp schema: giá trị enum mới phải vào được kiểu đã tồn tại."""

from sqlalchemy import create_engine, inspect

from src.models.transaction import AccountType
from src.services.db import _sync_postgres_enum_values, init_db


def test_account_type_co_gia_tri_system():
    """Tài khoản nghiệp vụ cần `system`; thiếu nó thì seed chết ngay từ đầu."""
    assert AccountType.SYSTEM.value == "system"
    assert {member.value for member in AccountType} == {"personal", "merchant", "system"}


def test_dong_bo_enum_bo_qua_sqlite(tmp_path):
    """SQLite lưu enum dạng chuỗi nên không có gì để đồng bộ — và không được nổ."""
    engine = create_engine(f"sqlite:///{tmp_path / 'enum.db'}")
    init_db(engine)

    _sync_postgres_enum_values(engine)

    assert "account" in inspect(engine).get_table_names()


def test_khoi_tao_lai_tren_db_da_co_khong_hong(tmp_path):
    """`init_db` chạy lại nhiều lần là chuyện bình thường lúc khởi động."""
    engine = create_engine(f"sqlite:///{tmp_path / 'twice.db'}")

    init_db(engine)
    init_db(engine)

    tables = set(inspect(engine).get_table_names())
    assert {"account", "transaction", "ledger_entry", "activity_log"} <= tables
