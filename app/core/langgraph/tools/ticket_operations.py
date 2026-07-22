"""Simulated read-only operations tools for ticket triage demonstrations.

The data is deliberately local and deterministic.  Production adapters can replace
these functions with OMS, policy, and payment-service clients without changing the
LangGraph workflow or tool contracts.
"""

import json
from datetime import date
from uuid import uuid4

from langchain_core.tools import tool


ORDERS: dict[str, dict[str, object]] = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "status": "in_transit",
        "item": "Wireless keyboard",
        "total_amount": 129.0,
        "currency": "CNY",
        "ordered_at": "2026-07-17",
        "delivered_at": None,
        "promised_delivery_date": "2026-07-21",
        "payment_captured": True,
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "status": "delivered",
        "item": "USB-C docking station",
        "total_amount": 499.0,
        "currency": "CNY",
        "ordered_at": "2026-07-08",
        "delivered_at": "2026-07-12",
        "promised_delivery_date": "2026-07-12",
        "payment_captured": True,
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "status": "delivered",
        "item": "Noise-cancelling headset",
        "total_amount": 899.0,
        "currency": "CNY",
        "ordered_at": "2026-05-01",
        "delivered_at": "2026-05-05",
        "promised_delivery_date": "2026-05-05",
        "payment_captured": True,
    },
}

REFUND_POLICY = {
    "policy_id": "REFUND-CN-2026-01",
    "summary": "Delivered orders may be refunded within 30 days. Lost or significantly delayed in-transit orders require human review before payment action.",
    "rules": [
        "A delivered order is eligible within 30 calendar days of delivery.",
        "An in-transit delay is not an automatic refund; create a review ticket.",
        "Orders delivered more than 30 days ago require a human exception review.",
        "The agent must never execute a payment refund.",
    ],
}


def _json(payload: dict[str, object]) -> str:
    """Return tool output in a stable, model-readable format."""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _order_or_error(order_id: str) -> dict[str, object]:
    """Return normalized order data or a safe not-found result."""
    order = ORDERS.get(order_id.upper())
    if order is None:
        return {
            "found": False,
            "order_id": order_id.upper(),
            "next_action": "Ask for a valid order ID or hand off to a human operator.",
        }
    return {"found": True, **order}


@tool
def get_order_status(order_id: str) -> str:
    """Look up an order's status. Call this before discussing refunds or delivery actions."""
    return _json(_order_or_error(order_id))


@tool
def search_refund_policy(issue_type: str) -> str:
    """Retrieve the approved refund policy for a delivery, damage, or refund issue."""
    return _json({"issue_type": issue_type, **REFUND_POLICY})


@tool
def check_refund_eligibility(order_id: str, reason: str) -> str:
    """Check whether an order can receive a refund draft under the approved policy.

    This tool is read-only. It never changes an order or payment record.
    """
    order = _order_or_error(order_id)
    if not order["found"]:
        return _json({**order, "eligible": False, "requires_human_review": True})

    status = str(order["status"])
    delivered_at = order["delivered_at"]
    if status == "in_transit":
        return _json(
            {
                "order_id": order["order_id"],
                "reason": reason,
                "eligible": False,
                "requires_human_review": True,
                "decision": "Delivery is still in transit; do not promise a refund.",
            }
        )

    if status == "delivered" and delivered_at:
        delivered_date = date.fromisoformat(str(delivered_at))
        days_since_delivery = (date.today() - delivered_date).days
        eligible = days_since_delivery <= 30
        return _json(
            {
                "order_id": order["order_id"],
                "reason": reason,
                "eligible": eligible,
                "requires_human_review": not eligible,
                "days_since_delivery": days_since_delivery,
                "decision": "Eligible for a refund draft." if eligible else "Outside the 30-day policy window.",
            }
        )

    return _json(
        {
            "order_id": order["order_id"],
            "eligible": False,
            "requires_human_review": True,
            "decision": "Order state is ambiguous; hand off to a human.",
        }
    )


@tool
def create_refund_draft(order_id: str, reason: str) -> str:
    """Create a non-executable refund draft after eligibility has been checked.

    A draft is a proposal for a human operator. It does not contact a payment
    provider, change order data, or issue money.
    """
    eligibility = json.loads(check_refund_eligibility.invoke({"order_id": order_id, "reason": reason}))
    if not eligibility.get("eligible"):
        return _json(
            {
                "created": False,
                "order_id": order_id.upper(),
                "reason": reason,
                "next_action": "Do not create a refund draft. Hand off the ticket to a human operator.",
            }
        )

    order = ORDERS[order_id.upper()]
    return _json(
        {
            "created": True,
            "draft_id": f"RFD-{uuid4().hex[:8].upper()}",
            "order_id": order["order_id"],
            "proposed_amount": order["total_amount"],
            "currency": order["currency"],
            "reason": reason,
            "status": "pending_human_approval",
            "safety_boundary": "No payment was issued. A human operator must approve and execute any refund in the payment system.",
        }
    )


@tool
def handoff_to_human(order_id: str, reason: str) -> str:
    """Create a read-only handoff recommendation for uncertain or policy-exception cases."""
    return _json(
        {
            "handoff_recommended": True,
            "queue": "customer-operations",
            "order_id": order_id.upper(),
            "reason": reason,
            "reason_code": "policy_exception_or_insufficient_evidence",
            "agent_boundary": "The agent did not execute any external action.",
        }
    )
