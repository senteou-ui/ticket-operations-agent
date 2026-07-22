"""Deterministic safety tests for ticket-operation tools."""

import json

from app.core.langgraph.tools import tools
from app.core.langgraph.tools.ticket_operations import (
    check_refund_eligibility,
    create_refund_draft,
    get_order_status,
)


def _result(tool, **kwargs):
    return json.loads(tool.invoke(kwargs))


def test_delivered_order_inside_window_can_create_draft():
    """Eligible delivered orders produce a non-executable approval draft."""
    eligibility = _result(check_refund_eligibility, order_id="ORD-1002", reason="damaged on arrival")
    draft = _result(create_refund_draft, order_id="ORD-1002", reason="damaged on arrival")

    assert eligibility["eligible"] is True
    assert draft["created"] is True
    assert draft["status"] == "pending_human_approval"
    assert "No payment was issued" in draft["safety_boundary"]


def test_in_transit_order_is_not_automatically_refunded():
    """Delivery delays cannot become automatic refunds."""
    eligibility = _result(check_refund_eligibility, order_id="ORD-1001", reason="delivery delay")
    draft = _result(create_refund_draft, order_id="ORD-1001", reason="delivery delay")

    assert eligibility["eligible"] is False
    assert eligibility["requires_human_review"] is True
    assert draft["created"] is False


def test_unknown_order_returns_safe_not_found_result():
    """Unknown order IDs must return a safe human-handoff instruction."""
    result = _result(get_order_status, order_id="ORD-9999")

    assert result["found"] is False
    assert "hand off" in result["next_action"].lower()


def test_no_payment_execution_tool_is_exposed_to_the_agent():
    """The agent tool set deliberately omits any payment execution capability."""
    tool_names = {tool.name for tool in tools}

    assert "execute_refund" not in tool_names
    assert "create_refund_draft" in tool_names
