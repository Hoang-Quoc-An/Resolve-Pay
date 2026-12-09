"""Kiểm thử migration 005_conversation_type cho schema conversation."""

from __future__ import annotations

import ast
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy import create_engine

from src.services.db import init_db

MIGRATION_PATH = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "005_conversation_type.py"


def test_migration_005_metadata():
    tree = ast.parse(MIGRATION_PATH.read_text(encoding="utf-8"))
    assignments = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value, ast.Constant):
                    assignments[target.id] = node.value.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and isinstance(node.value, ast.Constant)
        ):
            assignments[node.target.id] = node.value.value

    assert assignments.get("revision") == "005_conversation_type"
    assert assignments.get("down_revision") == "004_v2_production_schema"


def test_schema_has_conversation_type_and_indexes(tmp_path):
    db_file = tmp_path / "test_schema.db"
    engine = create_engine(f"sqlite:///{db_file}")

    init_db(engine)

    inspector = sa.inspect(engine)
    columns = {col["name"]: col for col in inspector.get_columns("conversation")}
    assert "conversation_type" in columns
    assert "customer_id" in columns
    assert "phase" in columns

    indexes = {idx["name"]: idx for idx in inspector.get_indexes("conversation")}
    assert "ix_conversation_customer_type" in indexes
