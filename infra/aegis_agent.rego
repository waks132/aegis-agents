package aegis.agent

import future.keywords.in

default allow = false

allow {
  not blocked_tool
  role_can_use_tool
  workspace_plan_allows
}

blocked_tool {
  input.tool.risk_level == "critical"
  not input.approval.human_approved
}

role_can_use_tool {
  input.user.role in ["owner", "admin", "developer"]
  input.tool.risk_level in ["low", "medium"]
}

role_can_use_tool {
  input.user.role in ["owner", "admin"]
  input.tool.risk_level == "high"
}

role_can_use_tool {
  input.user.role in ["owner", "admin"]
  input.tool.risk_level == "critical"
  input.approval.human_approved
}

workspace_plan_allows {
  input.workspace.plan in ["pro", "enterprise"]
}

workspace_plan_allows {
  input.workspace.plan in ["free", "starter"]
  input.tool.risk_level == "low"
}
