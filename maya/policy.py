from maya.schemas import CallerContext, ContextPlan

READ_TOOLS = frozenset({
    "list_policies", "get_policy", "search_knowledge_base", "search_hr_documents",
    "get_employee", "check_software_subscription", "list_onboarding_tasks",
    "check_asset_inventory", "list_employee_tickets"
})
# Not offered to the model: these tools don't know who is asking.
DOCUMENT_TOOLS = frozenset({
    "list_policies", "get_policy", "search_knowledge_base", "search_hr_documents"
})

LOADOUTS = {
    "policy_question": frozenset({"list_policies", "get_policy", "search_knowledge_base", "search_hr_documents"}),
    "ticket_status": frozenset({"get_employee", "list_employee_tickets"}),
    "employee_lookup": frozenset({"get_employee", "search_hr_documents"}),
    "onboarding_status": frozenset({
        "get_employee", "list_onboarding_tasks", "search_hr_documents",
        "check_asset_inventory", "list_policies", "get_policy",
        "check_software_subscription"
    }),
    "equipment_request": frozenset({
        "check_asset_inventory", "list_onboarding_tasks","list_policies", "get_policy", "search_hr_documents"
    }),
    "subscription_review": frozenset({
        "check_software_subscription", "search_hr_documents", "get_policy",
    }),
    "access_request": frozenset({
        "get_employee", "check_software_subscription", "search_hr_documents",
        "list_policies", "get_policy",
    }),
    "other": READ_TOOLS,
}

# the retry never adds a write tool
FALLBACK_TOOLS = READ_TOOLS

def select_tools(plan: ContextPlan) -> frozenset[str]:
    if not plan.needs_operational_reads:
        return frozenset() # recall turns get no tools
    return LOADOUTS[plan.current_intent]

class AccessDenied(Exception):
    """The caller may not see this employee's documents."""

def authorize(caller: CallerContext, subject_employee_id: str | None) -> None:
    if subject_employee_id is None:
        return                          # not about a specific person
    if caller.user_group == "UG_HR":
        return
    if caller.employee_id == subject_employee_id:
        return                          # their own documents
    raise AccessDenied("You don't have access to that employee's documents.")

def access_filter(caller: CallerContext) -> tuple[str, dict]:
    sql = (
        "(%(caller_group)s = ANY(audience)"
        " OR %(caller_id)s = ANY(subject_employee_ids))"
    )
    return sql, {"caller_group": caller.user_group, "caller_id": caller.employee_id}