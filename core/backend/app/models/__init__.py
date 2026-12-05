from app.models.ai import AiRequest, AiSettings, AiSummary
from app.models.answers import LeaveEvent, LeaveRequest
from app.models.attendance import AttendanceCorrection, AttendanceRecord, AttendanceZoneEvent
from app.models.attendance_issues import AttendanceExplanation, AttendanceIssue
from app.models.auth import AuditLog, Role, RolePermission, User, UserSession
from app.models.branch_ops import BranchRatingQr, CustomerRating, RevisionTask
from app.models.calls import Call, CallParticipant
from app.models.cameras import Camera, CameraEvent
from app.models.canteen import CanteenDish, CanteenMenu, CanteenRating, CanteenSettings
from app.models.checklists import ChecklistFile, ChecklistTemplate, ChecklistVisit
from app.models.company import CompanySetting, EmployeeSegment
from app.models.competency import Competency, PositionProfile, ProfileCompetency
from app.models.crm import CrmActivity, CrmDeal, CrmMessage, CrmStage
from app.models.devices import DeviceSettings, UserDevice
from app.models.duty import DutyChecklist, DutyRun
from app.models.employees import Employee, EmployeeDocument, EmployeeEvent
from app.models.face import FaceAttempt, FaceConsent, FaceTemplate
from app.models.webauthn import WebAuthnCredential
from app.models.goals import CompanyStrategy, Goal, GoalChange, GoalPlan, GoalTask
from app.models.growth import Attestation, CareerLevel, HrSetting, Promotion
from app.models.helpdesk import Ticket, TicketCategory, TicketEvent, TicketFile
from app.models.hrdocs import HrDocument, HrDocumentAck, HrDocumentVersion, StaffDocument
from app.models.integrations import ApiKey, BranchDailyMetric, Complaint
from app.models.internship import (
    ClassAttendee,
    ClassSession,
    HireDocs,
    InternshipDaily,
    InternshipEnrollment,
    InternshipFeedback,
    InternshipProgram,
    InternshipProgress,
    InternshipStep,
)
from app.models.letters import ExplanationLetter, LetterEvent, LetterTemplate
from app.models.logistics import DriverProfile, FuelLog, GpsPoint, Trip, Vehicle, VehicleDocument
from app.models.migration import MigrationBatch, MigrationCheck, MigrationLegacyId, MigrationMapping
from app.models.mobile import MobileEvent, MobilePermit, MobilePoint, MobileSession
from app.models.needs import NeedCategory, NeedComment, NeedEvent, NeedFile, NeedRequest
from app.models.notifications import Notification, NotificationPref
from app.models.org import (
    Branch,
    Department,
    OrgStructure,
    OrgStructureDepartment,
    OrgStructurePosition,
    Position,
)
from app.models.payroll import PayItem, PayrollLine, PayrollRun, PayScheme
from app.models.penalties import Penalty, PenaltyRuleVersion
from app.models.pharmacy import StaffNeed
from app.models.position_docs import DocumentSignature, PositionDocLink, PositionRequiredDoc
from app.models.reception import Visit
from app.models.recruit import (
    Announcement,
    Application,
    ApplicationEvent,
    BackgroundCheck,
    Candidate,
    CandidateFile,
    CandidatePhone,
    CandidateTest,
    InterviewInvite,
    InterviewScore,
    PositionRequirement,
    PositionRequirementVersion,
    RecruitCall,
    SourceLink,
    TestBank,
    Vacancy,
    VacancyChannel,
)
from app.models.references import EmploymentReference
from app.models.reminders import Reminder, ReminderEvent
from app.models.reports import ReportRun, ReportSchedule
from app.models.retention import Offboarding, RetentionCase, RetentionMeeting
from app.models.rotations import Rotation
from app.models.schedule import Holiday, ScheduleEntry, SchedulePattern, ShiftTemplate, WorkGroup
from app.models.smart import AiInterview, Conference, ConferenceAttendee, ReadAloudAttempt
from app.models.tasks import Task, TaskComment, TaskEvent, TaskFile, TaskTemplate
from app.models.warehouse import Warehouse

__all__ = [
    "Announcement",
    "Camera",
    "CameraEvent",
    "CompanySetting",
    "Competency",
    "PositionProfile",
    "ProfileCompetency",
    "EmployeeSegment",
    "DeviceSettings",
    "UserDevice",
    "BranchRatingQr",
    "CustomerRating",
    "RevisionTask",
    "Application",
    "Complaint",
    "BranchDailyMetric",
    "ApiKey",
    "RetentionMeeting",
    "BackgroundCheck",
    "CandidatePhone",
    "CandidateTest",
    "InterviewScore",
    "TestBank",
    "InterviewInvite",
    "PositionRequirementVersion",
    "DutyChecklist",
    "HrDocument",
    "HrDocumentAck",
    "HrDocumentVersion",
    "StaffDocument",
    "DutyRun",
    "EmploymentReference",
    "RetentionCase",
    "Rotation",
    "Offboarding",
    "Promotion",
    "HrSetting",
    "CareerLevel",
    "Attestation",
    "InternshipFeedback",
    "InternshipDaily",
    "HireDocs",
    "ClassSession",
    "ClassAttendee",
    "PositionRequirement",
    "RecruitCall",
    "SourceLink",
    "VacancyChannel",
    "ApplicationEvent",
    "AiRequest",
    "AiSettings",
    "AiSummary",
    "AttendanceCorrection",
    "AttendanceExplanation",
    "AttendanceIssue",
    "AttendanceRecord",
    "AttendanceZoneEvent",
    "AuditLog",
    "Call",
    "CallParticipant",
    "CanteenDish",
    "CanteenMenu",
    "CanteenRating",
    "CanteenSettings",
    "ChecklistFile",
    "ChecklistTemplate",
    "ChecklistVisit",
    "Branch",
    "Candidate",
    "CandidateFile",
    "Department",
    "Employee",
    "EmployeeDocument",
    "EmployeeEvent",
    "DriverProfile",
    "FaceAttempt",
    "FuelLog",
    "GpsPoint",
    "InternshipEnrollment",
    "InternshipProgram",
    "InternshipProgress",
    "InternshipStep",
    "FaceConsent",
    "FaceTemplate",
    "WebAuthnCredential",
    "ExplanationLetter",
    "Holiday",
    "LetterEvent",
    "LetterTemplate",
    "LeaveEvent",
    "LeaveRequest",
    "NeedCategory",
    "NeedComment",
    "NeedEvent",
    "NeedFile",
    "NeedRequest",
    "MigrationBatch",
    "MigrationCheck",
    "MigrationLegacyId",
    "MigrationMapping",
    "MobileEvent",
    "MobilePermit",
    "MobilePoint",
    "MobileSession",
    "Notification",
    "NotificationPref",
    "PayItem",
    "PayScheme",
    "PayrollLine",
    "PayrollRun",
    "Penalty",
    "PenaltyRuleVersion",
    "Position",
    "OrgStructure",
    "OrgStructureDepartment",
    "OrgStructurePosition",
    "Reminder",
    "ReportRun",
    "ReportSchedule",
    "ReminderEvent",
    "Role",
    "RolePermission",
    "ScheduleEntry",
    "SchedulePattern",
    "ShiftTemplate",
    "StaffNeed",
    "DocumentSignature",
    "PositionDocLink",
    "PositionRequiredDoc",
    "Task",
    "Ticket",
    "TicketCategory",
    "TicketEvent",
    "TicketFile",
    "Trip",
    "Vehicle",
    "VehicleDocument",
    "Vacancy",
    "Visit",
    "Warehouse",
    "TaskComment",
    "TaskEvent",
    "TaskFile",
    "TaskTemplate",
    "User",
    "UserSession",
    "WorkGroup",
    "AiInterview",
    "Conference",
    "ConferenceAttendee",
    "ReadAloudAttempt",
    "CrmActivity",
    "CrmDeal",
    "CrmMessage",
    "CrmStage",
    "Goal",
    "GoalChange",
    "GoalPlan",
    "GoalTask",
    "CompanyStrategy",
]
