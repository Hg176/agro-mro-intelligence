"""Modelos do produto. Importar este pacote registra todas as tabelas em Base.metadata
(o Alembic e o guarda de workspace dependem disso)."""

from app.models.academia import LessonCompletion
from app.models.casos_controle import ControlCasePreference
from app.models.cobranca import PaymentRecord, PaymentWebhookEvent, Subscription, SubscriptionInvoice
from app.models.conta import (
    AccountDeletion,
    EmailChangeRequest,
    EmailOutbox,
    GoogleLoginRequest,
    PasswordResetRequest,
    PasswordResetToken,
    SignupRequest,
)
from app.models.equipe import ClosedAccount, StaffAccessToken, StaffLog
from app.models.importacao import (
    CalculoFila,
    PosicaoClasses,
    ImportColumnMapping,
    ImportFile,
    ImportFileCorrection,
    ImportLoad,
    VisaoGeralLeitura,
)
from app.models.material import (
    Material,
    MaterialImage,
    MaterialMasterData,
    Movement,
    PipelineOrder,
    PlanningParameter,
)
from app.models.notificacoes import AlertState, News, NewsRead, Notification, NotificationPreference
from app.models.planejamento import (
    PlanningCase,
    PlanningEvent,
    PlanningExportBatch,
    ServiceLevelChange,
    ServiceLevelMatrix,
    ServiceLevelRule,
)
from app.models.registro_acesso import AccessRecord, AccessRecordView
from app.models.suporte import SupportMessage, SupportTicket
from app.models.usuario import LoginAttempt, User, UserSession, WorkspaceMember
from app.models.uso import ScreenViewDay, SiteVisitDay, UsageDay
from app.models.workspace import Workspace

__all__ = [
    "AccessRecord",
    "AccessRecordView",
    "AccountDeletion",
    "ClosedAccount",
    "StaffAccessToken",
    "StaffLog",
    "AlertState",
    "News",
    "NewsRead",
    "Notification",
    "NotificationPreference",
    "SupportMessage",
    "SupportTicket",
    "LessonCompletion",
    "PaymentRecord",
    "PaymentWebhookEvent",
    "Subscription",
    "SubscriptionInvoice",
    "ControlCasePreference",
    "EmailChangeRequest",
    "Material",
    "MaterialImage",
    "MaterialMasterData",
    "Movement",
    "PipelineOrder",
    "PlanningParameter",
    "Workspace",
    "User",
    "WorkspaceMember",
    "UserSession",
    "LoginAttempt",
    "ImportFile",
    "ImportFileCorrection",
    "ImportColumnMapping",
    "ImportLoad",
    "VisaoGeralLeitura",
    "CalculoFila",
    "PosicaoClasses",
    "EmailOutbox",
    "PasswordResetToken",
    "PasswordResetRequest",
    "SignupRequest",
    "GoogleLoginRequest",
    "ServiceLevelMatrix",
    "ServiceLevelRule",
    "ServiceLevelChange",
    "PlanningCase",
    "PlanningEvent",
    "PlanningExportBatch",
    "UsageDay",
    "ScreenViewDay",
    "SiteVisitDay",
]
