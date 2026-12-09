"""Guard the Alembic graph against PostgreSQL version-table failures."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]
MAX_VERSION_NUM_LENGTH = 32


def _script_directory() -> ScriptDirectory:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return ScriptDirectory.from_config(config)


def test_revision_ids_fit_default_alembic_version_column() -> None:
    """PostgreSQL's default ``alembic_version.version_num`` is VARCHAR(32)."""
    revisions = list(_script_directory().walk_revisions())
    too_long = [revision.revision for revision in revisions if len(revision.revision) > MAX_VERSION_NUM_LENGTH]

    assert too_long == []


def test_conversation_and_intake_branches_have_one_merge_head() -> None:
    scripts = _script_directory()
    merge_revision = scripts.get_revision("006_merge_conv_intake")

    assert scripts.get_heads() == ["006_merge_conv_intake"]
    assert merge_revision is not None
    assert merge_revision.down_revision == ("005_conversation_type", "005_intake_session")
