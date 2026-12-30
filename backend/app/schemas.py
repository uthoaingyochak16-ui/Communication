import re
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from . import contact_keys
from .email_defaults import DEFAULT_REGISTRATION_EMAIL_HTML, DEFAULT_REGISTRATION_EMAIL_SUBJECT


class PermissionIn(BaseModel):
    project_id: str
    can_view: bool = True
    can_view_registrations: bool = False
    can_edit_event: bool = False
    can_edit_fields: bool = False
    can_publish: bool = False
    can_export: bool = False
    can_manage_tasks: bool = False


class PermissionOut(PermissionIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_name: Optional[str] = None


class LoginRequest(BaseModel):
    username: str | None = None
    email: str | None = None
    password: str

    @model_validator(mode="before")
    @classmethod
    def ensure_login_identifier(cls, values):
        if not isinstance(values, dict):
            return values
        identifier = (values.get("username") or values.get("email") or "").strip()
        if not identifier:
            raise ValueError("ইউজারনেম অথবা ইমেইল দিন")
        values["username"] = identifier
        values["email"] = identifier
        return values


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class MembershipBrief(BaseModel):
    group_id: str
    group_name: str = ""
    role_id: str
    role_key: str = ""
    role_name: str = ""
    effective_permissions: list[str] = Field(default_factory=list)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    username: str
    email: str
    phone: str
    designation: str
    center: str = ""
    age: Optional[int] = None
    gender: str = ""
    address: str = ""
    profile_image_url: str = ""
    profile_image_original_url: Optional[str] = ""
    role: str
    is_super_admin: bool
    is_active: bool
    can_manage_customers: bool
    can_use_ai_chat_widget: bool
    can_manual_lead_entry: bool
    can_create_events: bool
    daily_task_limit: Optional[int] = None
    daily_followup_limit: Optional[int] = None
    extra_data: dict[str, Any] = Field(default_factory=dict)
    permissions: list[PermissionOut] = Field(default_factory=list)
    # Filled by permissions.build_user_out() for /auth/me and login.
    effective_permissions: list[str] = Field(default_factory=list)
    # {project_id: [permission]} given for single programs (Group → member)
    project_permissions: dict[str, list[str]] = Field(default_factory=dict)
    memberships: list[MembershipBrief] = Field(default_factory=list)
    created_at: datetime

    @field_validator(
        "username", "email", "phone", "designation", "center", "gender",
        "address", "profile_image_url", "profile_image_original_url",
        mode="before",
    )
    @classmethod
    def normalize_legacy_nullable_text(cls, value):
        """Older/seeded databases stored optional profile text as NULL."""
        return "" if value is None else value


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ChangeOwnPasswordRequest(BaseModel):
    current_password: str
    new_password: str


class OwnProfileUpdate(BaseModel):
    name: str
    email: str
    phone: str = ""
    designation: str = ""
    center: str = ""
    age: Optional[int] = None
    gender: str = ""
    address: str = ""
    extra_data: Optional[dict[str, Any]] = None


class UserFieldIn(BaseModel):
    key: str
    label: str
    type: str = "text"  # text | textarea | date | select
    options: list[str] = []
    required: bool = False


class UserFieldOut(UserFieldIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class UserCreate(BaseModel):
    name: str
    username: str
    email: str
    password: str
    role: Optional[str] = None  # ignored: a role is only ever given when adding someone to a group
    phone: str = ""
    designation: str = ""
    center: str = ""


class UserUpdate(BaseModel):
    # Personal profile details (name, username, email, phone, designation, center) are
    # deliberately NOT here: only the user themself may change those (see /api/directory).
    is_active: Optional[bool] = None
    role: Optional[str] = None
    can_manage_customers: Optional[bool] = None
    can_use_ai_chat_widget: Optional[bool] = None
    can_manual_lead_entry: Optional[bool] = None
    can_create_events: Optional[bool] = None
    daily_task_limit: Optional[int] = None
    daily_followup_limit: Optional[int] = None
    permissions: Optional[list[PermissionIn]] = None




class UserResetPassword(BaseModel):
    new_password: str


class FormFieldIn(BaseModel):
    key: str
    label: str
    type: str = "text"
    placeholder: str = ""
    required: bool = False
    options: list[str] = []


class FormFieldOut(FormFieldIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ProjectCreate(BaseModel):
    name: str
    group_id: Optional[str] = None  # None/"" = global event


class ProjectGroupUpdate(BaseModel):
    group_id: Optional[str] = None


class ProjectRename(BaseModel):
    name: str


class ProjectEventUpdate(BaseModel):
    title_part1: str = ""
    title_part2: str = ""
    place: str = ""
    event_date: Optional[datetime] = None
    display_date: str = ""
    display_time: str = ""
    home_registration_instruction: str = ""
    registration_instruction: str = ""
    max_registrations: Optional[int] = None
    ecard_image_remote_url: str = ""
    auto_email_on_registration: bool = False
    email_template_registration: str = ""
    registration_email_subject: str = DEFAULT_REGISTRATION_EMAIL_SUBJECT
    registration_email_html: str = DEFAULT_REGISTRATION_EMAIL_HTML
    registration_email_cc_enabled: bool = False
    registration_email_cc_list: list[str] = Field(default_factory=list)
    enable_payment: bool = False
    payment_amount: int = 0
    auto_email_on_payment: bool = False
    email_template_payment: str = ""
    helpline_number: str = Field(default="", max_length=40)

    @field_validator("helpline_number")
    @classmethod
    def validate_helpline_number(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"\+?[0-9][0-9 ()-]{2,38}", value):
            raise ValueError("Helpline নম্বরে শুধু সংখ্যা, +, space, - ব্যবহার করুন")
        return value

    @field_validator("ecard_image_remote_url")
    @classmethod
    def validate_ecard_image_remote_url(cls, value: str) -> str:
        value = value.strip()
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("ছবির URL অবশ্যই http:// অথবা https:// দিয়ে শুরু হতে হবে")
        return value

    @field_validator("registration_email_cc_list")
    @classmethod
    def validate_registration_email_cc_list(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            email = item.strip().lower()
            if not email:
                continue
            if not contact_keys.valid_email(email):
                raise ValueError(f"CC ইমেইল সঠিক নয়: {item}")
            if email not in cleaned:
                cleaned.append(email)
        return cleaned


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    # permissions given to the viewer for this program only (Group → member)
    my_extra_permissions: list[str] = []
    group_id: Optional[str] = None
    group_name: Optional[str] = None
    slug: str
    published: bool
    title_part1: str
    title_part2: str
    place: str
    event_date: Optional[datetime] = None
    display_date: str
    display_time: str
    home_registration_instruction: str
    registration_instruction: str
    max_registrations: Optional[int] = None
    registrations_count: int = 0
    device_review_pending_count: int = 0
    unique_link_clicks: int = 0
    ecard_image_url: Optional[str] = None
    ecard_image_remote_url: str = ""
    created_at: datetime
    updated_at: datetime
    auto_email_on_registration: bool = False
    email_template_registration: str = ""
    registration_email_subject: str = DEFAULT_REGISTRATION_EMAIL_SUBJECT
    registration_email_html: str = DEFAULT_REGISTRATION_EMAIL_HTML
    registration_email_cc_enabled: bool = False
    registration_email_cc_list: list[str] = Field(default_factory=list)
    enable_payment: bool = False
    payment_amount: int = 0
    auto_email_on_payment: bool = False
    email_template_payment: str = ""
    helpline_number: str = ""
    share_token: str = ""
    published_at: Optional[datetime] = None
    is_running: bool = False


class PublicConfigOut(BaseModel):
    project_id: str
    name: str
    published: bool
    title_part1: str
    title_part2: str
    place: str
    event_date: Optional[datetime] = None
    display_date: str
    display_time: str
    home_registration_instruction: str
    registration_instruction: str
    max_registrations: Optional[int] = None
    registrations_count: int = 0
    ecard_image_url: Optional[str] = None
    form_fields: list[FormFieldOut]
    enable_payment: bool = False
    payment_amount: int = 0
    helpline_number: str = ""


class RegistrationCreate(BaseModel):
    data: dict[str, Any]
    # random id the browser keeps in localStorage; a re-submit from the same
    # device replaces this guest's earlier incomplete (unpaid) entry
    device_id: Optional[str] = Field(default=None, max_length=80)
    share_token: str = Field(default="", max_length=1000)


class RegistrationCheck(BaseModel):
    """Instant duplicate check while the guest is still typing (and the per-device limit)."""
    mobile: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=254)
    device_id: Optional[str] = Field(default=None, max_length=80)


class RegistrationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    reg_id: str
    project_id: str
    data: dict[str, Any]
    created_at: datetime
    requires_payment: bool = False
    email_sent: bool = False
    email_status: str = "not_requested"
    payment_url: Optional[str] = None
    payment_status: Optional[str] = None
    replaced: bool = False  # true when this submission replaced the guest's earlier incomplete entry
    complete: bool = True  # False while a paid registration is unpaid (admin list: highlighted)
    device_review_pending: bool = False
    device_group_color: Optional[str] = None
    device_group_serials: list[str] = Field(default_factory=list)
    verify_sig: str = ""  # signature for the card's verification QR
    payment: Optional[dict[str, Any]] = None  # latest payment attempt (admin list)
    entered_by_name: str = ""  # staff member whose form link brought this registration (admin list)


class RegistrationEdit(BaseModel):
    """Changed answers of one registration (Programs → Registrations → সম্পাদনা)."""
    data: dict[str, Any] = Field(default_factory=dict)


class PaymentStatusOut(BaseModel):
    tran_id: str
    status: str  # pending | success | failed | cancelled
    amount: int
    currency: str
    reg_id: str
    project_slug: str
    event_title: str
    customer_name: str
    created_at: datetime
    card_type: str = ""
    bank_tran_id: str = ""
    reg_date: Optional[datetime] = None
    data: dict[str, Any] = {}
    labels: dict[str, str] = {}
    email_status: str = ""
    verify_sig: str = ""


STAGE_OPTIONS = [
    "Interested",
    "Dropped",
    "Counselling",
    "Associate",
    "Course Acc",
    "Potential Batch",
    "QG",
    "Quantier",
    "QPM",
    "Ardentiar",
    "Organier",
    "Foreigner",
]


class BulkAssignRequest(BaseModel):
    task_ids: list[int]
    assigned_to: str


class BulkDeleteTasksRequest(BaseModel):
    task_ids: list[int]


class TaskCreate(BaseModel):
    title: str
    description: str = ""
    assigned_to: Optional[str] = None  # None = unassigned lead, admin assigns later
    group_id: Optional[str] = None
    project_id: Optional[str] = None
    registration_id: Optional[int] = None
    customer_id: Optional[str] = None
    due_date: Optional[datetime] = None


class ManualLeadCreate(BaseModel):
    data: dict[str, Any]
    assigned_to: Optional[str] = None
    group_id: Optional[str] = None
    # the phone / e-mail already exists: the user saw the duplicate warning and
    # chose to enter the lead anyway
    allow_duplicate: bool = False
    # optional: this lead is a family member of an existing guest profile
    family_member_id: Optional[str] = None
    family_relation: str = ""  # what the existing guest is to the new lead (e.g. বাবা)
    family_reverse_relation: str = ""  # what the new lead is to the existing guest (e.g. ছেলে); empty = guessed


class ManualLeadUpdate(BaseModel):
    data: dict[str, Any]


class FollowupFormEdit(BaseModel):
    """A filled follow-up form, changed later by the person who filled it (every field optional)."""
    stage: Optional[str] = Field(default=None, max_length=100)
    customer_problem: Optional[str] = Field(default=None, max_length=4000)
    executive_remarks: Optional[str] = Field(default=None, max_length=4000)
    followup_reason: Optional[str] = Field(default=None, max_length=4000)
    drop_reason: Optional[str] = Field(default=None, max_length=4000)
    full_name_update: Optional[str] = Field(default=None, max_length=200)
    location: Optional[str] = Field(default=None, max_length=300)
    profession: Optional[str] = Field(default=None, max_length=200)
    age: Optional[Any] = None
    followup_extra_data: Optional[dict[str, Any]] = None
    call_received: Optional[bool] = None
    call_seconds: Optional[int] = Field(default=None, ge=0, le=86400)


class LeadMergeIn(BaseModel):
    source: str = Field(min_length=3, max_length=40)  # the lead that goes in ("reg-12" | "task-34")
    target: str = Field(min_length=3, max_length=40)  # the lead it goes into


class CustomerFamilyIn(BaseModel):
    related_id: str
    relation: str = ""          # what related_id is to this guest (e.g. বাবা)
    reverse_relation: str = ""  # what this guest is to related_id (empty = guessed)


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    assigned_to: Optional[str] = None
    status: Optional[str] = None  # "pending" | "completed"
    due_date: Optional[datetime] = None
    # Follow-up form fields — an executive fills these in when completing a lead task
    full_name_update: Optional[str] = None
    location: Optional[str] = None
    profession: Optional[str] = None
    age: Optional[int] = None
    customer_problem: Optional[str] = None
    executive_remarks: Optional[str] = None
    stage: Optional[str] = None
    first_following_date: Optional[datetime] = None
    next_following_date: Optional[datetime] = None
    followup_reason: Optional[str] = None
    drop_reason: Optional[str] = None
    followup_extra_data: Optional[dict[str, Any]] = None
    call_received: Optional[bool] = None
    call_seconds: Optional[int] = Field(default=None, ge=0, le=86_400)  # logged with call_received on completion
    is_most_important: Optional[bool] = None


class TaskOut(BaseModel):
    manual_entry_data: dict[str, Any] = Field(default_factory=dict)
    lead_entered_by: Optional[str] = None  # who entered this task's lead (may edit its form)
    id: int
    title: str
    description: str
    assigned_to: Optional[str] = None
    assignee_name: Optional[str] = None
    assignee_image_url: str = ""
    created_by: Optional[str] = None
    creator_name: Optional[str] = None
    creator_image_url: str = ""
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    registration_id: Optional[int] = None
    customer_id: Optional[str] = None
    customer_name: Optional[str] = None
    customer_image_url: str = ""
    status: str
    due_date: Optional[datetime] = None
    assigned_at: Optional[datetime] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    full_name_update: str = ""
    location: str = ""
    profession: str = ""
    age: Optional[int] = None
    customer_problem: str = ""
    executive_remarks: str = ""
    stage: str = ""
    first_following_date: Optional[datetime] = None
    next_following_date: Optional[datetime] = None
    followup_reason: str = ""
    drop_reason: str = ""
    followup_extra_data: dict[str, Any] = {}
    followup_id: Optional[int] = None
    # handed to the guest's previous communicator on creation (lead_routing.py)
    auto_assigned: bool = False
    auto_assign_source: str = ""
    task_kind: str = "TASK"  # LEAD | FOLLOWUP | TASK
    followup_of: str = ""  # a follow-up: the lead it follows
    registration_data: dict = {}
    # remark / problem given when the lead came in (form, manual, social, partner)
    lead_note: str = ""
    is_most_important: bool = False



class ProjectRegistrationStat(BaseModel):
    project_id: str
    project_name: str
    registrations_yesterday: int
    registrations_today: int
    registrations_total: int


class ExecutiveStat(BaseModel):
    user_id: str
    name: str
    tasks_completed_today: int
    tasks_completed_yesterday: int
    tasks_completed_total: int
    tasks_pending: int


class DashboardTotals(BaseModel):
    registrations_yesterday: int
    registrations_today: int
    tasks_pending: int
    tasks_completed: int


class LeadBreakdownItem(BaseModel):
    name: str
    count: int


class DailyLeadBreakdown(BaseModel):
    date: str
    total: int
    sources: list[LeadBreakdownItem]
    stages: list[LeadBreakdownItem]


class ReportStageCount(BaseModel):
    stage: str
    count: int


class ReportStageConversion(BaseModel):
    from_stage: str
    to_stage: str
    count: int


class DashboardOverview(BaseModel):
    yesterday_date: str
    today_date: str
    projects: list[ProjectRegistrationStat]
    executives: list[ExecutiveStat]
    totals: DashboardTotals
    today_leads: DailyLeadBreakdown
    yesterday_leads: DailyLeadBreakdown
    today_stage_summary: list[ReportStageCount]
    today_stage_conversions: list[ReportStageConversion]
    stage_report_date: str


class CustomerFieldIn(BaseModel):
    key: str
    label: str
    type: str = "text"  # text | textarea | date | select
    options: list[str] = []


class CustomerFieldOut(CustomerFieldIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class CustomerContactIn(BaseModel):
    kind: str  # phone | email
    value: str = Field(min_length=3, max_length=200)


class CustomerCreate(BaseModel):
    full_name: str = ""
    mobile: str = ""
    email: str = ""
    location: str = ""
    profession: str = ""
    age: Optional[int] = None
    stage: str = ""
    customer_problem: str = ""
    executive_remarks: str = ""
    first_following_date: Optional[datetime] = None
    next_following_date: Optional[datetime] = None
    extra_data: dict[str, Any] = {}
    # which of the creator's groups owns the new guest (default: their first group)
    group_id: Optional[str] = None


class CustomerUpdate(BaseModel):
    full_name: Optional[str] = None
    mobile: Optional[str] = None
    email: Optional[str] = None
    location: Optional[str] = None
    profession: Optional[str] = None
    age: Optional[int] = None
    stage: Optional[str] = None
    customer_problem: Optional[str] = None
    executive_remarks: Optional[str] = None
    first_following_date: Optional[datetime] = None
    next_following_date: Optional[datetime] = None
    father_name: Optional[str] = Field(default=None, max_length=120)
    mother_name: Optional[str] = Field(default=None, max_length=120)
    extra_data: Optional[dict[str, Any]] = None
    # a number / e-mail typed here belongs to another guest: true = that
    # profile is the same person → merge it into this one
    merge: bool = False


class CustomerMergeIn(BaseModel):
    other_id: str


class CustomerFollowUpCreate(BaseModel):
    scheduled_at: datetime
    note: str = ""
    result: str = ""
    stage: str
    assigned_to: Optional[str] = None


class CustomerFollowUpUpdate(BaseModel):
    scheduled_at: Optional[datetime] = None
    note: Optional[str] = None
    result: Optional[str] = None
    stage: Optional[str] = None
    assigned_to: Optional[str] = None
    completed: Optional[bool] = None


class CustomerFollowUpOut(BaseModel):
    id: int
    customer_id: str
    assigned_to: Optional[str] = None
    assignee_name: Optional[str] = None
    assignee_image_url: str = ""
    created_by: Optional[str] = None
    creator_name: Optional[str] = None
    creator_image_url: str = ""
    scheduled_at: datetime
    note: str
    result: str
    stage: str
    completed: bool
    completed_at: Optional[datetime] = None
    created_at: datetime


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    full_name: str
    mobile: str
    email: str
    profile_image_url: str = ""
    profile_image_original_url: Optional[str] = ""
    location: str
    profession: str
    age: Optional[int] = None
    stage: str
    customer_problem: str
    executive_remarks: str
    first_following_date: Optional[datetime] = None
    next_following_date: Optional[datetime] = None
    last_assigned_comm_name: Optional[str] = None
    last_assigned_at: Optional[datetime] = None
    extra_data: dict[str, Any]
    father_name: str = ""
    mother_name: str = ""
    followup_active: bool = True
    programs_count: int = 0
    # every phone number / e-mail of the guest (main one first)
    mobiles: list[str] = Field(default_factory=list)
    emails: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    # "view" = another group's guest for a group admin: identity only, read only (guests._view_only)
    access: str = "full"


class GuestProgramOut(BaseModel):
    """One program of the guest (Programs tab): an online registration, or a
    program added by hand (source MANUAL, `entry_id` set)."""
    key: str = ""
    source: str = "REGISTRATION"  # REGISTRATION | MANUAL
    registration_id: Optional[int] = None
    entry_id: Optional[int] = None
    reg_id: str = ""
    project_id: Optional[str] = None
    project_name: str
    program_type: str = ""  # MANUAL entries only (the type chosen in the Programs tab)
    fee: Optional[int] = None  # MANUAL entries only, taka
    session_no: Optional[int] = None  # MANUAL entries only, সেশন নম্বর
    applied_at: datetime
    complete: bool = True
    attended: bool = False
    attend_count: int = 0
    note: str = ""
    added_by: str = ""
    added_at: Optional[datetime] = None  # when it was entered (hand-added) / the form was filled (registration)


class ProgramSummary(BaseModel):
    """Per program: how often the guest registered / attended."""
    program: str
    entries: int = 0  # registrations + manual entries
    registered: int = 0  # online form fill-ups
    attended_entries: int = 0
    times_attended: int = 0
    not_attended: int = 0  # filled the form (or was listed) but did not attend


class ProgramEntryIn(BaseModel):
    project_id: Optional[str] = None
    program_name: str = Field(default="", max_length=200)
    program_type: str = Field(default="", max_length=80)  # a value of the পরামর্শ (Suggestion) list
    fee: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    session_no: Optional[int] = Field(default=None, ge=0, le=9999)
    program_date: Optional[datetime] = None
    attended: bool = True
    attend_count: Optional[int] = Field(default=None, ge=0, le=999)
    note: str = Field(default="", max_length=2000)


class ProgramEntryUpdate(BaseModel):
    program_name: Optional[str] = Field(default=None, max_length=200)
    program_type: Optional[str] = Field(default=None, max_length=80)
    fee: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    session_no: Optional[int] = Field(default=None, ge=0, le=9999)
    program_date: Optional[datetime] = None
    attended: Optional[bool] = None
    attend_count: Optional[int] = Field(default=None, ge=0, le=999)
    note: Optional[str] = Field(default=None, max_length=2000)


class GuestTimelineEntry(BaseModel):
    """Follow-up history, newest first. `type`: REGISTRATION (a registration
    of a program), INITIAL_CONTACT (first completed call of a lead) or
    FOLLOWUP (a completed follow-up task). Entries are read-only."""
    id: str
    type: str
    date: datetime
    program: str = ""
    stage: str = ""
    notes: str = ""
    remarks: str = ""
    call_seconds: int = 0
    next_followup_date: Optional[datetime] = None
    next_followup_remarks: str = ""
    drop_reason: str = ""
    by: str = ""
    task_id: Optional[int] = None
    assigned_at: Optional[datetime] = None
    call_received: Optional[bool] = None  # None = no call logged
    extra: dict[str, Any] = {}  # custom fields added on the follow-up form
    due_date: Optional[datetime] = None
    submitted_note: str = ""  # the lead's form remark (read-only box, as on the input row)
    # the still-pending follow-up this contact scheduled (its date can be changed)
    followup_task_id: Optional[int] = None
    can_edit_followup: bool = False
    # the filled follow-up form may be changed — only by the person who filled it
    can_edit_form: bool = False
    executive_remarks: str = ""
    lead_id: str = ""  # the lead (All Leads tab) this entry belongs to
    # REGISTRATION: what the guest submitted (label → value)
    details: dict[str, str] = {}


class GuestLeadOut(BaseModel):
    """One way this guest came in: an event registration or a manual /
    social / partner lead, with everything its form captured."""
    id: str
    kind: str  # EVENT | MANUAL | SOCIAL | PARTNER
    source: str
    date: datetime
    reg_id: str = ""
    entered_by: str = ""
    data: dict[str, str] = {}  # label → value
    payment: Optional[dict[str, Any]] = None
    # task-based leads: the task-list task (to open its form); can_edit = this viewer may edit / merge it
    task_id: Optional[int] = None
    can_edit: bool = False
    merged_from: list[str] = []  # leads merged into this one ("উৎস · তারিখ")
    merges: list[dict[str, Any]] = []  # each merged lead: {lead, merged_at, data (label → value)}


class FollowupDateUpdate(BaseModel):
    task_id: int
    date: datetime


class GuestOpenTask(BaseModel):
    """An open lead / follow-up task of the guest: shown as the input row of
    the follow-up table, where it is completed."""
    id: int
    type: str  # INITIAL_CONTACT | FOLLOWUP
    program: str = ""
    lead_id: str = ""
    created_at: datetime
    due_date: Optional[datetime] = None
    assigned_to: Optional[str] = None
    assignee_name: str = ""
    assigned_at: Optional[datetime] = None
    can_complete: bool = False
    pending_plan: str = ""  # the previous contact's next-follow-up remarks
    # what the guest / the entry form said (event form remark, manual lead
    # remarks / problem / description) — shown read-only above the input
    submitted_note: str = ""
    # saved draft values
    stage: str = ""
    customer_problem: str = ""
    next_following_date: Optional[datetime] = None
    followup_reason: str = ""
    drop_reason: str = ""


class GuestPlanOut(BaseModel):
    """What happens next: the open follow-up (or lead) task, if any."""
    followup_active: bool = True
    next_followup_date: Optional[datetime] = None
    next_followup_remarks: str = ""
    communicator: str = ""
    open_task_id: Optional[int] = None
    open_task_tab: str = ""


class ProgramNoteIn(BaseModel):
    program_name: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2000)


class ProgramNoteOut(BaseModel):
    """One note of a program row on the guest's Programs tab (many per program)."""
    id: int
    program_key: str
    program_name: str
    text: str
    created_at: datetime
    author: str = ""
    can_delete: bool = False


class GuestProfileOut(BaseModel):
    guest: CustomerOut
    programs: list[GuestProgramOut]
    program_notes: list[ProgramNoteOut] = []  # newest first; another group's admin ("view") gets none
    timeline: list[GuestTimelineEntry]
    open_tasks: list[GuestOpenTask] = []
    leads: list[GuestLeadOut] = []
    program_summary: list[ProgramSummary] = []
    plan: GuestPlanOut
    applied: int = 0
    attended: int = 0
    # "full" = may edit + follow-ups; "view" = another group's admin, read only (no follow-up data)
    access: str = "full"
    is_global: bool = False  # the Super Admin's "সব গ্রুপ (Global)" switch: every group works with this guest
    # may this person edit the profile: "guests.manage", or the communicator the guest is assigned to
    can_edit: bool = False


class GlobalSwitchIn(BaseModel):
    is_global: bool


class AttendanceUpdate(BaseModel):
    attended: bool
    attend_count: Optional[int] = Field(default=None, ge=0, le=999)


class StagesUpdate(BaseModel):
    stages: list[str] = Field(min_length=1, max_length=60)


class TaskHistoryEntry(BaseModel):
    id: int
    context_id: int
    kind: str
    project_name: str = ""
    status: str
    consultant: str = ""
    created_by_name: str = ""
    stage: str = ""
    customer_problem: str = ""
    executive_remarks: str = ""
    followup_reason: str = ""
    extra_data: dict[str, Any] = {}
    lead_data: dict[str, Any] = {}
    due_date: Optional[datetime] = None
    next_following_date: Optional[datetime] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class TaskHistoryDetail(BaseModel):
    task_id: int
    registration_data: dict[str, Any] = {}
    history: list[TaskHistoryEntry] = []


class CustomerRegistrationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    registration_id: int
    reg_id: str
    project_id: str
    project_name: str
    data: dict[str, Any]
    field_labels: dict[str, str] = {}
    created_at: datetime
    task_history: list[TaskHistoryEntry] = []


class CustomerDetailOut(CustomerOut):
    registrations: list[CustomerRegistrationSummary] = []
    lead_history: list[TaskHistoryEntry] = []


class CommunicationLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: str
    task_id: Optional[int] = None
    executive_id: Optional[str] = None
    executive_name: Optional[str] = None
    full_name: str
    location: str
    profession: str
    age: Optional[int] = None
    customer_problem: str
    executive_remarks: str
    stage: str
    first_following_date: Optional[datetime] = None
    next_following_date: Optional[datetime] = None
    created_at: datetime


class SettingIn(BaseModel):
    key: str
    label: str
    category: str = "other"  # email | payment | other
    is_secret: bool = False
    value: str = ""  # for is_secret fields, blank on update means "keep existing"


class SettingOut(BaseModel):
    id: int
    key: str
    label: str
    category: str
    is_secret: bool
    value: str  # masked to "" for secrets — see has_value
    has_value: bool
    updated_at: Optional[datetime] = None  # rows a migration inserted by SQL have none (0105 broke the list)
    
class ReportFeedbackOut(BaseModel):
    id: int
    report_id: int
    admin_id: str
    admin_name: Optional[str] = None
    feedback: str
    created_at: datetime
    class Config: from_attributes = True

class ReportOut(BaseModel):
    id: int
    title: str
    summary: str
    report_date: datetime
    executive_id: str
    executive_name: Optional[str] = None
    created_at: datetime
    feedbacks: list[ReportFeedbackOut] = []
    class Config: from_attributes = True

class ReportCreate(BaseModel):
    title: str
    summary: str = ""
    report_date: datetime

class FeedbackCreate(BaseModel):
    feedback: str
    

class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    message: str
    type: str
    target_url: Optional[str] = None
    is_read: bool
    created_at: datetime
    actor_id: Optional[str] = None
    actor_name: Optional[str] = None
    actor_image_url: Optional[str] = None
    

class DailyReportCreate(BaseModel):
    group_id: Optional[str] = None
    report_date: Optional[datetime] = None
    designation: str = ""
    mobile: str = ""
    center: str = ""
    purpose: str = ""
    specific_program: str = ""
    contact_target: str = ""
    # daily call counts per guest type: received / not received
    received_promaster: int = Field(default=0, ge=0, le=100000)
    received_graduate: int = Field(default=0, ge=0, le=100000)
    received_associate: int = Field(default=0, ge=0, le=100000)
    received_brandnew: int = Field(default=0, ge=0, le=100000)
    notreceived_promaster: int = Field(default=0, ge=0, le=100000)
    notreceived_graduate: int = Field(default=0, ge=0, le=100000)
    notreceived_associate: int = Field(default=0, ge=0, le=100000)
    notreceived_brandnew: int = Field(default=0, ge=0, le=100000)
    time1_start: str = ""
    time1_end: str = ""
    time2_start: str = ""
    time2_end: str = ""
    time3_start: str = ""
    time3_end: str = ""
    meditation_before: str = ""
    prayer_after: str = ""
    positives: str = ""
    challenges: str = ""
    suggestions: str = ""
    # extra report fields: built-in numbers (calls, registrations …), the fields
    # an admin added to the form, and "_custom": [{label, value}] the
    # communicator added to this one report
    extra_data: dict[str, Any] = Field(default_factory=dict)


class ReportFieldIn(BaseModel):
    """A field an admin added to the daily report form."""
    key: str = ""
    label: str
    type: str = "text"  # text | number | textarea | select | yesno | date | time
    options: list[str] = Field(default_factory=list)
    required: bool = False


class DailyReportFeedback(BaseModel):
    admin_feedback: str


class DailyReportOut(DailyReportCreate):
    model_config = ConfigDict(from_attributes=True)
    call_seconds: int = 0
    id: int
    executive_id: str
    executive_name: Optional[str] = None
    group_name: Optional[str] = None
    admin_feedback: str = ""
    seen_at: Optional[datetime] = None
    seen_by_name: Optional[str] = None
    feedback_at: Optional[datetime] = None
    feedback_by_name: Optional[str] = None
    # the owner saw the latest feedback (None = not yet seen, or changed after they saw it)
    feedback_seen_at: Optional[datetime] = None
    created_at: datetime
    stage_summary: list[ReportStageCount] = []
    stage_conversions: list[ReportStageConversion] = []
    submit_kind: str = "manual"  # manual | auto (12:00am) | absent
    edited_at: Optional[datetime] = None  # the owner edited it after submitting

class EmailTemplateOut(BaseModel):
    id: int
    name: str
    subject: str
    html_body: str
    class Config: from_attributes = True
    
class EmailTemplateCreate(BaseModel):
    name: str
    subject: str = ""
    html_body: str = ""
    
class CallLogCreate(BaseModel):
    task_id: Optional[int] = None
    customer_id: Optional[str] = None
    phone_number: str = ""
    received: Optional[bool] = None
    duration_seconds: int = 0
    notes: str = ""
    provider: str = ""
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None

class CallLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    task_id: Optional[int] = None
    customer_id: Optional[str] = None
    executive_id: Optional[str] = None
    executive_name: Optional[str] = None
    phone_number: str
    received: Optional[bool] = None
    duration_seconds: int
    notes: str
    provider: str = ""
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    created_at: datetime
    
    
# backend/app/schemas.py — append

class SessionStartOut(BaseModel):
    session_id: int
    status: str


class ActivityLogCreate(BaseModel):
    activity_type: str
    customer_id: Optional[str] = None
    project_id: Optional[str] = None
    details: dict[str, Any] = {}


class CommunicationCreate(BaseModel):
    customer_id: str
    project_id: Optional[str] = None
    method: str = "call"
    communication_at: Optional[datetime] = None
    duration_minutes: int = 0
    outcome: str = "other"
    notes: str = ""
    follow_up_date: Optional[datetime] = None
    interest_level: str = ""
    joined_program: bool = False
    graduated: bool = False
    followup_completed: bool = False


class CommunicationOut(CommunicationCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    executive_id: str
    created_at: datetime


class TargetIn(BaseModel):
    period: str
    communication_target: int = 0
    interested_target: int = 0
    join_target: int = 0
    followup_target: int = 0
    graduate_target: int = 0
    productive_hour_target: int = 0
    point_target: int = 0


class TargetOut(TargetIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: str


class FeedbackIn(BaseModel):
    feedback: str


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    executive_id: str
    admin_id: Optional[str] = None
    feedback: str
    created_at: datetime


class SoftwareFeedbackCreate(BaseModel):
    category: str = "feedback"
    subject: str = ""
    message: str


class SoftwareFeedbackReply(BaseModel):
    reply: str


class SoftwareFeedbackOut(BaseModel):
    id: int
    user_id: str
    user_name: str
    user_email: str = ""
    category: str
    subject: str
    message: str
    reply: str
    replied_by_name: str = ""
    replied_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    unread: bool = False


class PerformanceSummary(BaseModel):
    user_id: str
    name: str
    username: str = ""
    status: str  # online | idle | offline
    last_active: Optional[datetime] = None
    active_hours: float
    # real totals (no rounding to hours / points): shown as ঘ / মি / সে
    active_seconds: int = 0
    contact_seconds: int = 0
    calls_total: int = 0
    calls_received: int = 0
    productive_hours: float
    idle_hours: float
    total_contacted: int
    unique_contacted: int
    interested: int
    not_interested: int
    wants_to_join: int
    no_response: int
    followup_required: int
    joined: int
    graduated: int
    total_attempts: int
    avg_duration_minutes: float
    total_contact_minutes: float
    followup_completion_rate: float
    interest_conversion_rate: float
    join_conversion_rate: float
    graduation_conversion_rate: float
    response_rate: float
    total_points: float
    performance_score: float
    performance_category: str
    completed_tasks: int
    stage_counts: dict[str, int] = {}  # completed tasks in the period by stage


class PollOptionOut(BaseModel):
    id: int
    label: str
    vote_count: int = 0

    class Config:
        from_attributes = True


class PostCommentCreate(BaseModel):
    content: str


class PostCommentOut(BaseModel):
    id: int
    author_id: str
    author_name: str
    content: str
    created_at: datetime

    class Config:
        from_attributes = True


class PostCreate(BaseModel):
    project_id: Optional[str] = None
    content: str
    title: Optional[str] = None
    description: Optional[str] = None
    post_type: str = "text"
    link_url: Optional[str] = None
    poll_options: Optional[list[str]] = None  # only for post_type == "poll"


class PostUpdate(BaseModel):
    content: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    link_url: Optional[str] = None
    post_type: Optional[str] = None


class PostOut(BaseModel):
    id: int
    project_id: Optional[str]
    author_id: str
    author_name: str
    author_role: str
    content: str
    post_type: str
    is_pinned: bool
    link_url: Optional[str]
    link_title: Optional[str]
    link_domain: Optional[str]
    reaction_count: int
    comment_count: int
    poll_options: Optional[list[PollOptionOut]] = None
    is_saved: bool = False
    is_hidden: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class FeedAdCreate(BaseModel):
    title: str
    description: str
    image_url: str
    website_url: str
    cta_text: str
    sponsor_name: str
    placement: str
    after_posts: Optional[int] = None
    is_active: bool = True

    @field_validator("placement")
    @classmethod
    def validate_placement(cls, value: str) -> str:
        if value not in {"first", "after", "banner"}:
            raise ValueError("placement must be 'first', 'after', or 'banner'")
        return value

    @field_validator("after_posts")
    @classmethod
    def validate_after_posts(cls, value: Optional[int], info) -> Optional[int]:
        placement = info.data.get("placement")
        if placement == "after" and (value is None or value < 1):
            raise ValueError("after_posts must be at least 1 when placement is 'after'")
        if placement in {"first", "banner"} and value is not None:
            raise ValueError("after_posts must be null when placement is 'first' or 'banner'")
        return value

    @field_validator("image_url")
    @classmethod
    def validate_image_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("ছবির URL দিন")
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("ছবির URL অবশ্যই http:// অথবা https:// দিয়ে শুরু হতে হবে")
        return value

    @field_validator("website_url")
    @classmethod
    def validate_website_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("ওয়েবসাইটের URL দিন")
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("ওয়েবসাইটের URL অবশ্যই http:// অথবা https:// দিয়ে শুরু হতে হবে")
        return value

    @model_validator(mode="after")
    def validate_placement_after_posts(self) -> "FeedAdCreate":
        if self.placement == "after" and (self.after_posts is None or self.after_posts < 1):
            raise ValueError("after_posts must be at least 1 when placement is 'after'")
        if self.placement == "first" and self.after_posts is not None:
            raise ValueError("after_posts must be null when placement is 'first'")
        return self


class FeedAdUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    website_url: Optional[str] = None
    cta_text: Optional[str] = None
    sponsor_name: Optional[str] = None
    placement: Optional[str] = None
    after_posts: Optional[int] = None
    is_active: Optional[bool] = None

    @field_validator("placement")
    @classmethod
    def validate_placement(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        if value not in {"first", "after", "banner"}:
            raise ValueError("placement must be 'first', 'after', or 'banner'")
        return value

    @field_validator("after_posts")
    @classmethod
    def validate_after_posts(cls, value: Optional[int], info) -> Optional[int]:
        placement = info.data.get("placement")
        if placement == "after" and (value is None or value < 1):
            raise ValueError("after_posts must be at least 1 when placement is 'after'")
        if placement in {"first", "banner"} and value is not None:
            raise ValueError("after_posts must be null when placement is 'first' or 'banner'")
        return value


class FeedAdOut(BaseModel):
    id: int
    title: str
    description: str
    image_url: str
    website_url: str
    cta_text: str
    sponsor_name: str
    placement: str
    after_posts: Optional[int]
    is_active: bool
    created_by: Optional[str]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ─────────────────────────────────────────────────────────────────────────
# Signup, roles, groups, join requests, access grants, directory, chat
# ─────────────────────────────────────────────────────────────────────────


class RegisterRequest(BaseModel):
    name: str
    username: str
    email: str
    phone: str
    password: str
    designation: str = ""
    center: str = ""


class PermissionCatalogItem(BaseModel):
    key: str
    label: str
    category: str
    # hover help: what it is · what one can do · what happens without it
    what: str = ""
    allows: list[str] = []
    without: str = ""
    project_scoped: bool = False  # may also be given for a single program
    extra: str = "any"  # as a group member's extra: any (group admin, within their own) | super | never
    ai: bool = False  # in the AI access list (Roles → AI অ্যাক্সেস)


class RoleOut(BaseModel):
    id: str
    key: str
    name: str
    description: str = ""
    is_system: bool = False
    # baseline = the default access of an account that is in no group (not a role you can hand out)
    is_baseline: bool = False
    assignable: bool = True
    member_count: int = 0
    permissions: list[str] = Field(default_factory=list)


class RoleIn(BaseModel):
    name: str
    description: str = ""
    permissions: list[str] = Field(default_factory=list)


class GroupIn(BaseModel):
    name: str
    description: str = ""


class GroupUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


class GroupMemberOut(BaseModel):
    user_id: str
    name: str
    username: str = ""
    designation: str = ""
    profile_image_url: str = ""
    role_id: str
    role_key: str = ""
    role_name: str = ""
    extra_permissions: list[str] = Field(default_factory=list)
    joined_at: Optional[datetime] = None


class GroupExtraField(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    value: str = Field(default="", max_length=2000)


class GroupOut(BaseModel):
    id: str
    name: str
    description: str = ""
    image_url: str = ""
    image_original_url: Optional[str] = ""
    is_active: bool = True
    member_count: int = 0
    admins: list[str] = Field(default_factory=list)
    admin_people: list[dict] = Field(default_factory=list)
    created_by_name: str = ""
    extra_fields: list[GroupExtraField] = Field(default_factory=list)
    my_role_key: Optional[str] = None
    my_request_status: Optional[str] = None
    can_manage: bool = False
    pending_requests: int = 0
    created_at: Optional[datetime] = None


class GroupDetailsUpdate(BaseModel):
    description: Optional[str] = Field(default=None, max_length=2000)
    extra_fields: Optional[list[GroupExtraField]] = Field(default=None, max_length=40)


class GroupDetailOut(GroupOut):
    members: list["GroupMemberOut"] = Field(default_factory=list)
    can_see_members: bool = False
    can_edit_details: bool = False


class MemberAdd(BaseModel):
    user_id: str
    role_id: str


class MemberRoleUpdate(BaseModel):
    role_id: str


class MemberPermissionsUpdate(BaseModel):
    permissions: list[str] = Field(default_factory=list)


class JoinRequestCreate(BaseModel):
    message: str = ""


class JoinRequestApprove(BaseModel):
    role_id: str


class JoinRequestOut(BaseModel):
    id: int
    group_id: str
    group_name: str = ""
    user_id: str
    user_name: str = ""
    user_username: str = ""
    user_designation: str = ""
    profile_image_url: str = ""
    message: str = ""
    status: str
    created_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None


class GrantCreate(BaseModel):
    grantee_id: str
    group_id: Optional[str] = None  # None = main database (all groups)
    expires_at: datetime
    note: str = ""


class GrantOut(BaseModel):
    id: int
    grantee_id: str
    grantee_name: str = ""
    group_id: Optional[str] = None
    group_name: str = ""
    scope: str = "main_db"  # main_db | group
    note: str = ""
    starts_at: Optional[datetime] = None
    expires_at: datetime
    granted_by_name: str = ""
    revoked_at: Optional[datetime] = None
    active: bool = False


class DirectoryGroup(BaseModel):
    group_id: str
    group_name: str
    role_name: str
    role_id: str = ""


class DirectoryUser(BaseModel):
    id: str
    name: str
    username: str = ""
    designation: str = ""
    center: str = ""
    profile_image_url: str = ""
    profile_image_original_url: Optional[str] = ""
    is_super_admin: bool = False
    is_active: bool = True
    is_online: bool = False
    email: Optional[str] = None
    phone: Optional[str] = None
    groups: list[DirectoryGroup] = Field(default_factory=list)
    in_any_group: bool = False


class DirectoryUserDetail(DirectoryUser):
    age: Optional[int] = None
    gender: Optional[str] = None
    address: Optional[str] = None
    joined_at: Optional[datetime] = None
    can_edit: bool = False
    can_see_private: bool = False
    extra_data: dict[str, Any] = Field(default_factory=dict)


class DirectoryProfileUpdate(BaseModel):
    # Self-edit only (see /api/directory PATCH): a Super Admin can no longer
    # edit someone else's profile details, email included.
    name: Optional[str] = None
    username: Optional[str] = None  # the person may change their own username (login id)
    email: Optional[str] = None
    phone: Optional[str] = None
    designation: Optional[str] = None
    center: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None
    address: Optional[str] = None
    extra_data: Optional[dict[str, Any]] = None


class SuperAdminOut(BaseModel):
    id: str
    name: str
    username: str = ""
    email: str = ""
    profile_image_url: str = ""
    is_me: bool = False
    since: Optional[datetime] = None


class SuperAdminAdd(BaseModel):
    user_id: str


class SuperAdminHandover(BaseModel):
    user_id: str
    password: str


class ChatStart(BaseModel):
    user_id: str


class ChatAttachment(BaseModel):
    url: str
    name: str = Field(default="", max_length=255)
    size: Optional[int] = None
    mime: str = Field(default="", max_length=120)
    kind: str = "file"  # image | file
    thumb_url: Optional[str] = None  # output only


class ChatSend(BaseModel):
    body: str = Field(default="", max_length=4000)
    kind: str = "text"  # text | image | file
    attachment_url: Optional[str] = None
    attachment_name: Optional[str] = None
    attachment_size: Optional[int] = None
    attachment_mime: Optional[str] = None
    # several files in one message (one bubble); takes precedence over attachment_*
    attachments: list[ChatAttachment] = Field(default_factory=list, max_length=30)
    reply_to_id: Optional[int] = None  # the message of the same chat this one answers (quoted above it)


class ChatMessageOut(BaseModel):
    id: int
    conversation_id: int
    sender_id: str
    body: str
    kind: str = "text"
    attachment_url: Optional[str] = None
    attachment_name: Optional[str] = None
    attachment_size: Optional[int] = None
    attachment_mime: Optional[str] = None
    thumb_url: Optional[str] = None  # small preview of an image; the original is never changed
    attachments: list[ChatAttachment] = Field(default_factory=list)
    created_at: datetime
    read_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    edited_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None
    reactions: dict[str, str] = Field(default_factory=dict)
    reply_to: Optional[dict] = None  # {id, sender_id, sender_name, body, kind, deleted} of the quoted message
    forwarded: bool = False
    pinned_at: Optional[datetime] = None
    pinned_by: Optional[str] = None


class ChatPeer(BaseModel):
    id: str
    name: str
    designation: str = ""
    profile_image_url: str = ""


class ChatConversationOut(BaseModel):
    id: int
    peer: ChatPeer
    last_message: Optional[ChatMessageOut] = None
    unread_count: int = 0
    last_message_at: Optional[datetime] = None
    pinned: bool = False  # this user pinned the chat to the top of their list


class GroupMessageOut(BaseModel):
    id: int
    group_id: str
    sender_id: str
    sender_name: str = ""
    sender_image_url: str = ""
    body: str
    kind: str = "text"
    attachment_url: Optional[str] = None
    attachment_name: Optional[str] = None
    attachment_size: Optional[int] = None
    attachment_mime: Optional[str] = None
    thumb_url: Optional[str] = None  # small preview of an image; the original is never changed
    attachments: list[ChatAttachment] = Field(default_factory=list)
    created_at: datetime
    edited_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None
    reactions: dict[str, str] = Field(default_factory=dict)
    receipts: dict[str, dict] = Field(default_factory=dict)
    reply_to: Optional[dict] = None
    forwarded: bool = False
    pinned_at: Optional[datetime] = None
    pinned_by: Optional[str] = None


class ChatEdit(BaseModel):
    body: str = Field(max_length=4000)


class ChatReact(BaseModel):
    emoji: Optional[str] = None


class ChatPinIn(BaseModel):
    pinned: bool = True


class ChatChatPin(BaseModel):
    kind: str = Field(pattern="^(direct|group)$")
    ref_id: str = Field(min_length=1, max_length=64)
    pinned: bool = True


class ChatForward(BaseModel):
    conversation_ids: list[int] = Field(default_factory=list, max_length=20)
    group_ids: list[str] = Field(default_factory=list, max_length=20)
    user_ids: list[str] = Field(default_factory=list, max_length=20)  # people without a chat yet


class ChatReceipt(BaseModel):
    direct_ids: list[int] = Field(default_factory=list, max_length=100)
    group_ids: list[int] = Field(default_factory=list, max_length=100)


class ChatRead(BaseModel):
    through_id: Optional[int] = None


class GroupThreadOut(BaseModel):
    group_id: str
    group_name: str
    image_url: str = ""
    last_message: Optional[GroupMessageOut] = None
    unread_count: int = 0
    pinned: bool = False


class BroadcastMessageOut(BaseModel):
    id: int
    sender_id: str
    sender_name: str = ""
    sender_image_url: str = ""
    body: str
    kind: str = "text"
    attachment_url: Optional[str] = None
    attachment_name: Optional[str] = None
    attachment_size: Optional[int] = None
    attachment_mime: Optional[str] = None
    created_at: datetime


class AgentChatResponse(BaseModel):
    response: str
    provider: str
    model: str
    # buttons to open the right page / setting: {"type":"navigate","label","to","desc","steps"}
    actions: list[dict] = []
    # set when the user asked to be taken somewhere ("নিয়ে যাও", "open …")
    auto_navigate: Optional[str] = None
    # Structured blocks rendered under the AI text:
    #   {"type": "table", "columns": [...], "rows": [...]}
    #   {"type": "chart", "chart_type": "bar"|"pie"|"area"|"donut"|"line", "labels": [...], "series": [...]}
    blocks: list[dict] = []
