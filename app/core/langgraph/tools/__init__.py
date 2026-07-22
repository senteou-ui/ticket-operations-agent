"""Business tools available to the ticket operations LangGraph agent."""

from langchain_core.tools.base import BaseTool

from .ask_human import ask_human
from .ticket_operations import (
    check_refund_eligibility,
    create_refund_draft,
    get_order_status,
    handoff_to_human,
    search_refund_policy,
)

tools: list[BaseTool] = [
    get_order_status,
    search_refund_policy,
    check_refund_eligibility,
    create_refund_draft,
    handoff_to_human,
    ask_human,
]
