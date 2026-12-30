"""Importa todos los modelos para que Base.metadata conozca las 21 tablas.

Alembic lee Base.metadata; si un modelo no se importa aquí, Alembic no lo ve.
"""

from app.models.agenda import AgendaService, AgendaSettings, Appointment, AppointmentEvent
from app.models.agent import Agent
from app.models.agent_version import AgentVersion
from app.models.audit_log import AuditLog
from app.models.campaigns import (
    WhatsAppCampaign,
    WhatsAppCampaignRecipient,
    WhatsAppTemplate,
)
from app.models.catalog_item import CatalogItem
from app.models.channel_instance import ChannelInstance
from app.models.commerce import Quote, QuoteItem, QuoteVersion, SalesOrder
from app.models.contact import Contact
from app.models.conversation import Conversation
from app.models.crm import CRMActivity, CRMContactTag, CRMField, CRMTag
from app.models.external_data_source import ExternalDataSource
from app.models.followups import FollowupJob, FollowupRule
from app.models.handoff_event import HandoffEvent
from app.models.instagram_comments import (
    InstagramComment,
    InstagramCommentEvent,
    InstagramCommentReply,
)
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_source import KnowledgeSource
from app.models.llm_run import LLMRun
from app.models.message import Message
from app.models.pipelines import (
    SalesOpportunity,
    SalesOpportunityEvent,
    SalesPipeline,
    SalesStage,
)
from app.models.qa import (
    QAEvaluationResult,
    QAEvaluationRun,
    QAFeedback,
    QAImprovementProposal,
    QATestCase,
)
from app.models.refresh_token import RefreshToken
from app.models.registration_link import RegistrationLink
from app.models.rules import AutomationRule, RuleExecution, RuleTimer
from app.models.support import SupportEvent, SupportTicket
from app.models.tenant import Tenant
from app.models.tenant_invitation import TenantInvitation
from app.models.tenant_membership import TenantMembership
from app.models.usage_daily import UsageDaily
from app.models.user import User
from app.models.webhook_event import WebhookEvent

__all__ = [
    "AgendaService",
    "AgendaSettings",
    "Appointment",
    "AppointmentEvent",
    "Agent",
    "AgentVersion",
    "AuditLog",
    "AutomationRule",
    "CatalogItem",
    "ChannelInstance",
    "Contact",
    "Conversation",
    "CRMActivity",
    "CRMContactTag",
    "CRMField",
    "CRMTag",
    "ExternalDataSource",
    "FollowupJob",
    "FollowupRule",
    "HandoffEvent",
    "InstagramComment",
    "InstagramCommentEvent",
    "InstagramCommentReply",
    "KnowledgeChunk",
    "KnowledgeSource",
    "LLMRun",
    "Message",
    "QAEvaluationResult",
    "QAEvaluationRun",
    "QAFeedback",
    "QAImprovementProposal",
    "QATestCase",
    "Quote",
    "QuoteItem",
    "QuoteVersion",
    "RefreshToken",
    "RegistrationLink",
    "RuleExecution",
    "RuleTimer",
    "SalesOpportunity",
    "SalesOpportunityEvent",
    "SalesOrder",
    "SalesPipeline",
    "SalesStage",
    "SupportEvent",
    "SupportTicket",
    "Tenant",
    "TenantInvitation",
    "TenantMembership",
    "UsageDaily",
    "User",
    "WebhookEvent",
    "WhatsAppCampaign",
    "WhatsAppCampaignRecipient",
    "WhatsAppTemplate",
]
