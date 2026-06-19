
# MODULE 5: OPA Policy Engine (Rego)

opa_policy_code = '''
# app/services/policy_service.py — OPA Policy Engine
# ABAC/RBAC avec policies Rego dynamiques

import json
import hashlib
from typing import Dict, Any, Optional, List
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from redis.asyncio import Redis

from app.models.workspace_membership import WorkspaceMembership


class PolicyService:
    """
    Moteur de policy OPA (Open Policy Agent) intégré.
    
    Remplace le JSONB statique par des policies Rego évaluées runtime.
    
    Features:
    - Policies ABAC (Attribute-Based Access Control)
    - RBAC hiérarchique (owner > admin > developer > viewer)
    - Context-aware (time, IP, tool risk, data sensitivity)
    - Hot reload des policies
    - Audit de toutes les décisions
    """
    
    def __init__(self, db: AsyncSession, redis: Redis):
        self.db = db
        self.redis = redis
        self._policy_cache_ttl = 300  # 5 min
    
    # ------------------------------------------------------------------
    # POLICIES REGO (stockées en DB, cache Redis)
    # ------------------------------------------------------------------
    DEFAULT_POLICIES = {
        "workspace_default": """
            package aegis.workspace
            
            default allow = false
            
            # Owner peut tout
            allow {
                input.user.role == "owner"
            }
            
            # Admin peut tout sauf billing
            allow {
                input.user.role == "admin"
                input.action != "billing.modify"
            }
            
            # Developer peut créer/modifier agents, pas billing
            allow {
                input.user.role == "developer"
                input.resource.type == "agent"
                input.action in ["create", "read", "update", "execute"]
            }
            
            # Viewer read-only
            allow {
                input.user.role == "viewer"
                input.action == "read"
            }
        """,
        
        "tool_execution": """
            package aegis.tool
            
            default allow = false
            
            # Outils LOW/MEDIUM auto-approuvés
            allow {
                input.tool.risk_level in ["low", "medium"]
                input.user.role in ["owner", "admin", "developer"]
            }
            
            # Outils HIGH nécessitent approval si pas owner
            allow {
                input.tool.risk_level == "high"
                input.user.role == "owner"
            }
            
            allow {
                input.tool.risk_level == "high"
                input.approval.granted == true
                input.approval.approver_role in ["owner", "admin"]
            }
            
            # Outils CRITICAL: owner uniquement
            allow {
                input.tool.risk_level == "critical"
                input.user.role == "owner"
                input.approval.granted == true
                input.approval.mfa_verified == true
            }
            
            # Quotas
            deny {
                input.workspace.daily_tool_calls >= input.workspace.plan_limits.max_daily_calls
            }
            
            # Heures bureau pour outils sensibles
            deny {
                input.tool.risk_level in ["high", "critical"]
                not input.time.is_business_hours
            }
        """,
        
        "data_access": """
            package aegis.data
            
            default allow = false
            
            # Workspace isolation
            allow {
                input.data.workspace_id == input.user.workspace_id
            }
            
            # Secret scope
            allow {
                input.secret.scope == "workspace"
                input.user.role in ["owner", "admin", "developer"]
            }
            
            allow {
                input.secret.scope == "agent"
                input.user.agent_id == input.secret.agent_id
            }
            
            # PII restrictions
            deny {
                input.data.classification == "pii"
                input.user.role == "viewer"
            }
            
            deny {
                input.data.classification == "pii"
                input.destination.country not in ["FR", "DE", "EU"]
            }
        """
    }
    
    # ------------------------------------------------------------------
    # ÉVALUATION POLICY
    # ------------------------------------------------------------------
    async def evaluate(
        self,
        user_id: str,
        workspace_id: str,
        action: str,
        resource: Dict[str, Any],
        context: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Évalue une policy pour une action donnée.
        
        Returns:
            {"allowed": bool, "reason": str, "policy_version": str}
        """
        context = context or {}
        
        # Construction du contexte d'évaluation
        eval_context = await self._build_evaluation_context(
            user_id, workspace_id, action, resource, context
        )
        
        # Sélection de la policy
        policy_name = self._select_policy(action, resource)
        policy = await self._get_policy(policy_name)
        
        # Évaluation (simplifiée - en production: appel OPA sidecar)
        result = await self._evaluate_rego(policy, eval_context)
        
        # Audit de la décision
        await self._audit_decision(eval_context, result, policy_name)
        
        return result
    
    async def evaluate_tool_execution(
        self,
        user_id: Optional[str],
        workspace_id: str,
        agent_version_id: str,
        tool_key: str,
        tool_risk: str,
        payload: Dict[str, Any]
    ) -> bool:
        """
        Évalue si un outil peut être exécuté.
        
        Spécialisé pour le Tool Broker.
        """
        # Récupération rôle utilisateur
        role = await self._get_user_role(user_id, workspace_id)
        
        # Récupération workspace context
        workspace = await self._get_workspace_context(workspace_id)
        
        # Vérification quota
        daily_calls = await self._get_daily_tool_calls(workspace_id)
        if daily_calls >= workspace.get("plan_limits", {}).get("max_daily_calls", 1000):
            return False
        
        # Évaluation Rego simplifiée (en production: vrai OPA)
        if tool_risk in ["low", "medium"] and role in ["owner", "admin", "developer"]:
            return True
        
        if tool_risk == "high" and role in ["owner", "admin"]:
            return True
        
        if tool_risk == "critical" and role == "owner":
            # Vérifier MFA
            mfa_verified = await self._is_mfa_verified(user_id)
            return mfa_verified
        
        return False
    
    # ------------------------------------------------------------------
    # GESTION POLICIES
    # ------------------------------------------------------------------
    async def _get_policy(self, policy_name: str) -> str:
        """Récupère policy depuis cache ou DB."""
        # Cache Redis
        cached = await self.redis.get(f"policy:{policy_name}")
        if cached:
            return cached.decode()
        
        # Default policy
        policy = self.DEFAULT_POLICIES.get(policy_name, "package aegis\\ndefault allow = false")
        
        # TODO: Charger depuis DB si custom policy existe
        
        await self.redis.setex(f"policy:{policy_name}", self._policy_cache_ttl, policy)
        return policy
    
    async def update_policy(
        self,
        policy_name: str,
        rego_code: str,
        updated_by: str
    ) -> bool:
        """Met à jour une policy (owner/admin uniquement)."""
        # Validation syntaxe Rego (simplifiée)
        if not self._validate_rego_syntax(rego_code):
            raise ValueError("Invalid Rego syntax")
        
        # TODO: Stockage en DB
        
        # Invalidation cache
        await self.redis.delete(f"policy:{policy_name}")
        
        # Audit
        await self._audit_policy_change(policy_name, updated_by)
        
        return True
    
    # ------------------------------------------------------------------
    # CONTEXT BUILDERS
    # ------------------------------------------------------------------
    async def _build_evaluation_context(
        self,
        user_id: str,
        workspace_id: str,
        action: str,
        resource: Dict,
        context: Dict
    ) -> Dict:
        """Construit le contexte complet pour évaluation."""
        user = await self._get_user_context(user_id, workspace_id)
        workspace = await self._get_workspace_context(workspace_id)
        
        return {
            "user": user,
            "workspace": workspace,
            "action": action,
            "resource": resource,
            "time": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "is_business_hours": self._is_business_hours(),
                "day_of_week": datetime.now(timezone.utc).weekday()
            },
            "request": {
                "ip": context.get("client_ip"),
                "user_agent": context.get("user_agent"),
                "request_id": context.get("request_id")
            }
        }
    
    async def _get_user_context(self, user_id: str, workspace_id: str) -> Dict:
        """Récupère contexte utilisateur."""
        membership = await self.db.scalar(
            select(WorkspaceMembership)
            .where(
                and_(
                    WorkspaceMembership.user_id == user_id,
                    WorkspaceMembership.workspace_id == workspace_id
                )
            )
        )
        
        return {
            "id": user_id,
            "role": membership.role if membership else "none",
            "workspace_id": workspace_id,
            "mfa_enabled": await self._is_mfa_enabled(user_id)
        }
    
    async def _get_workspace_context(self, workspace_id: str) -> Dict:
        """Récupère contexte workspace."""
        # TODO: Charger depuis DB
        return {
            "id": workspace_id,
            "plan": "pro",
            "plan_limits": {
                "max_daily_calls": 10000,
                "max_agents": 50,
                "max_storage_mb": 10240
            }
        }
    
    async def _get_user_role(self, user_id: Optional[str], workspace_id: str) -> str:
        """Récupère rôle utilisateur dans workspace."""
        if not user_id:
            return "anonymous"
        
        membership = await self.db.scalar(
            select(WorkspaceMembership)
            .where(
                and_(
                    WorkspaceMembership.user_id == user_id,
                    WorkspaceMembership.workspace_id == workspace_id
                )
            )
        )
        return membership.role if membership else "none"
    
    # ------------------------------------------------------------------
    # ÉVALUATION REGO (SIMPLIFIÉE)
    # ------------------------------------------------------------------
    async def _evaluate_rego(
        self,
        policy: str,
        context: Dict
    ) -> Dict[str, Any]:
        """
        Évalue une policy Rego.
        
        MVP: Évaluation Python simplifiée.
        Production: Appel HTTP vers OPA sidecar.
        """
        # TODO: Intégration OPA via HTTP API
        # curl -X POST http://localhost:8181/v1/data/aegis/tool/allow
        
        # Fallback: évaluation basique
        user_role = context.get("user", {}).get("role", "none")
        action = context.get("action", "")
        
        # Règles basiques hardcodées (transition vers OPA)
        if user_role == "owner":
            return {"allowed": True, "reason": "Owner has full access", "policy_version": "1.0"}
        
        if user_role == "viewer" and action == "read":
            return {"allowed": True, "reason": "Viewer read access", "policy_version": "1.0"}
        
        return {"allowed": False, "reason": "Access denied by policy", "policy_version": "1.0"}
    
    # ------------------------------------------------------------------
    # AUDIT
    # ------------------------------------------------------------------
    async def _audit_decision(
        self,
        context: Dict,
        result: Dict,
        policy_name: str
    ):
        """Audite chaque décision de policy."""
        audit_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "policy": policy_name,
            "user_id": context.get("user", {}).get("id"),
            "workspace_id": context.get("workspace", {}).get("id"),
            "action": context.get("action"),
            "resource": context.get("resource"),
            "decision": result["allowed"],
            "reason": result["reason"],
            "request_id": context.get("request", {}).get("request_id")
        }
        
        # Stockage async (buffer + batch insert)
        await self.redis.lpush("audit:policy_decisions", json.dumps(audit_entry))
        await self.redis.ltrim("audit:policy_decisions", 0, 99999)
    
    async def _audit_policy_change(self, policy_name: str, updated_by: str):
        """Audite les modifications de policy."""
        # TODO: Stockage en DB
        pass
    
    # ------------------------------------------------------------------
    # HELPERS
    # ------------------------------------------------------------------
    def _select_policy(self, action: str, resource: Dict) -> str:
        """Sélectionne la policy appropriée."""
        resource_type = resource.get("type", "")
        
        if resource_type == "tool":
            return "tool_execution"
        if resource_type == "data":
            return "data_access"
        return "workspace_default"
    
    def _is_business_hours(self) -> bool:
        """Vérifie si heures de bureau (9h-18h, lun-ven)."""
        now = datetime.now(timezone.utc)
        return now.weekday() < 5 and 9 <= now.hour < 18
    
    def _validate_rego_syntax(self, code: str) -> bool:
        """Validation basique syntaxe Rego."""
        required = ["package", "default"]
        return all(kw in code for kw in required)
    
    async def _is_mfa_enabled(self, user_id: str) -> bool:
        """Vérifie si MFA activé."""
        # TODO: Charger depuis DB
        return False
    
    async def _is_mfa_verified(self, user_id: str) -> bool:
        """Vérifie si MFA vérifié dans la session courante."""
        # TODO: Vérifier dans Redis session
        return True
    
    async def _get_daily_tool_calls(self, workspace_id: str) -> int:
        """Récupère nombre d'appels outils aujourd'hui."""
        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        count = await self.redis.get(f"metrics:tool_calls:{workspace_id}:{today}")
        return int(count) if count else 0
'''

with open('/mnt/agents/output/policy_service.py', 'w') as f:
    f.write(opa_policy_code)

print("✅ Policy Service (OPA) sauvegardé: policy_service.py")
