import pytest
import yaml
from pydantic import ValidationError

from src.models.workflow import WorkflowParamsPayload


def load_fixture() -> dict:
    with open("data/workflow/params.yaml", encoding="utf-8") as file:
        return yaml.safe_load(file)["params"]


def test_params_fixture_is_valid():
    params = WorkflowParamsPayload.model_validate(load_fixture())
    assert params.tier_limits["L4"].max_amount is None
    assert params.duplicate_window_seconds == 600
    assert params.partner_reconcile_sla_business_days == 30
    assert params.hold_expiry_minutes == 30


@pytest.mark.parametrize(
    "mutator",
    [
        lambda value: value["tier_limits"].update(L2={"max_amount": 100000}),
        lambda value: value["tier_limits"].update(L4={"max_amount": 6000000}),
        lambda value: value["approval_sla_business_hours"].update(L3=0),
    ],
)
def test_params_reject_invalid_values(mutator):
    value = load_fixture()
    mutator(value)
    with pytest.raises(ValidationError):
        WorkflowParamsPayload.model_validate(value)
