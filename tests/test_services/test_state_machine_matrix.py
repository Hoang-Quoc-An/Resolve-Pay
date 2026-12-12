"""Kiểm thử ma trận chuyển đổi trạng thái State Machine toàn diện (Exhaustive Matrix & Invariants)."""

import pytest

from src.agents.state import AgentState, TicketState
from src.services.state_machine import VALID_TRANSITIONS, is_valid_transition, transition_state


def test_lifecycle_has_exactly_26_states():
    assert len(TicketState) == 26
    assert set(VALID_TRANSITIONS) == set(TicketState)


def test_all_valid_transitions_in_matrix():
    """Kiểm tra 100% tất cả các cặp chuyển trạng thái được khai báo trong VALID_TRANSITIONS."""
    for current_state, allowed_next_states in VALID_TRANSITIONS.items():
        for next_state in allowed_next_states:
            assert is_valid_transition(current_state.value, next_state.value) is True

            # Kiểm tra hàm transition_state thực thi không báo lỗi
            dummy_state: AgentState = {"state": current_state.value, "activity_logs": []}
            res = transition_state(dummy_state, next_state, actor="TEST_ACTOR", reason="Testing valid transition")
            assert res["state"] == next_state.value
            assert len(res["activity_logs"]) == 1
            assert res["activity_logs"][0]["from_state"] == current_state.value
            assert res["activity_logs"][0]["to_state"] == next_state.value


def test_exhaustive_invalid_transitions_matrix():
    """Duyệt qua toàn bộ ma trận NxN (13x13 trạng thái), đảm bảo các cặp không cho phép đều bị ném ValueError."""
    all_states = list(TicketState)

    for state_a in all_states:
        allowed_next = set(VALID_TRANSITIONS.get(state_a, []))
        for state_b in all_states:
            if state_b not in allowed_next:
                # Phải trả về False
                assert is_valid_transition(state_a.value, state_b.value) is False

                # Phải quăng lỗi ValueError khi thực hiện transition_state
                dummy_state: AgentState = {"state": state_a.value, "activity_logs": []}
                with pytest.raises(ValueError, match="Chuyển trạng thái KHÔNG HỢP LỆ"):
                    transition_state(dummy_state, state_b)


def test_terminal_state_closed_is_immutable():
    """Đảm bảo trạng thái CLOSED là trạng thái kết thúc (terminal) và không thể chuyển đi đâu."""
    closed_allowed = VALID_TRANSITIONS.get(TicketState.CLOSED, [])
    assert len(closed_allowed) == 0

    for any_state in TicketState:
        assert is_valid_transition(TicketState.CLOSED.value, any_state.value) is False
