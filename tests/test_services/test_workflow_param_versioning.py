"""Đánh số bản tham số — bản nháp cũng chiếm số hiệu."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.models.workflow import WorkflowParamStatus
from src.services.db import init_db
from src.services.workflow_repository import WorkflowRepository


@pytest.fixture
def repo(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'param.db'}")
    init_db(engine)
    return WorkflowRepository(session_factory=sessionmaker(bind=engine))


PAYLOAD = {
    "tier_limits": {
        "L1": {"max_amount": 200000},
        "L2": {"max_amount": 500000},
        "L3": {"max_amount": 5000000},
        "L4": {"max_amount": None},
    },
    "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
    "duplicate_window_seconds": 600,
    "velocity_threshold": 3,
    "velocity_lookback_days": 30,
}


def test_registry_rong_thi_so_hieu_lon_nhat_la_khong(repo):
    assert repo.get_max_param_version() == 0


def test_ban_nhap_cung_chiem_so_hieu(repo):
    """Suy số hiệu từ bản ACTIVE là sai: nháp cũng nằm dưới ràng buộc unique."""
    repo.create_param(
        param_version_id="pv_1",
        version=1,
        payload=PAYLOAD,
        created_by="nv_editor",
        status=WorkflowParamStatus.DRAFT,
    )

    # Chưa có bản ACTIVE nào, nhưng số hiệu 1 đã bị bản nháp chiếm.
    assert repo.get_active_param() is None
    assert repo.get_max_param_version() == 1


def test_tao_nhieu_ban_nhap_lien_tiep_khong_dung_nhau(repo):
    """Đây là ca hỏng thật: bấm 'Tạo bản nháp' lần thứ hai trả 500."""
    created = []
    for _ in range(3):
        next_version = repo.get_max_param_version() + 1
        created.append(
            repo.create_param(
                param_version_id=f"pv_{next_version}",
                version=next_version,
                payload=PAYLOAD,
                created_by="nv_editor",
                status=WorkflowParamStatus.DRAFT,
            )
        )

    assert [item.version for item in created] == [1, 2, 3]
    assert repo.get_max_param_version() == 3
