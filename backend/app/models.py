from __future__ import annotations

import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Optional
from sqlalchemy import false as sa_false, true as sa_true, Float, Numeric
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.orm import backref, Mapped, mapped_column, relationship

from . import contact_keys
from .chat_compression import CompressedText
from .database import Base

from sqlalchemy import BigInteger

# 64-bit ids for the tables that grow with guests (tasks, registrations,
# follow-ups, call logs, messages …): a 32-bit INTEGER runs out at 2.1 billion
# rows. SQLite (tests/dev) keeps INTEGER so autoincrement still works.
BigID = BigInteger().with_variant(Integer(), "sqlite")



# Define BD_TZ globally for consistent timezone handling
BD_TZ = timezone(timedelta(hours=6))


def bd_now() -> datetime:
    """Now in Bangladesh time, without tzinfo — every stored time is Dhaka local
    (the PostgreSQL session runs in Asia/Dhaka too, see database.py)."""
    return datetime.now(BD_TZ).replace(tzinfo=None)


def gen_id() -> str:
    return uuid.uuid4().hex[:12]


_B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford: no I, L, O, U


def gen_reg_id() -> str:
    # Human friendly registration id, e.g. QF-8F3A2C1B7K (50 random bits —
    # enough headroom for billions of registrations; the insert also retries
    # on the rare collision, see routers/public.py).
    n = uuid.uuid4().int
    return "QF-" + "".join(_B32[(n >> (5 * i)) & 31] for i in range(10))


class User(Base):
    """An admin or executive account. Both log in with email + password."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=gen_id)
    name: Mapped[str] = mapped_column(String, nullable=False)
    username = Column(String, unique=True, nullable=False, default="")
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    phone = Column(String, default="")
    designation = Column(String, default="")
    center = Column(String, default="")
    age = Column(Integer, nullable=True)
    gender = Column(String, default="")
    address = Column(String, default="")
    profile_image_url = Column(String, nullable=False, default="")
    profile_image_original_url = Column(String, default="")
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False, default="executive")  # "admin" | "executive"
    is_super_admin = Column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # can_manage_customers: Mapped[bool] = mapped_column(Boolean, default=False) 
    # # global — not tied to a single project
    can_manage_customers = Column(Boolean, default=False)  # global — not tied to a single project
    can_use_ai_chat_widget = Column(Boolean, default=False)  # global AI chat widget visibility
    can_manual_lead_entry = Column(Boolean, default=False)
    can_create_events = Column(Boolean, default=False)
    daily_task_limit = Column(Integer, nullable=True)
    daily_followup_limit = Column(Integer, nullable=True)
    extra_data = Column(JSON, default=dict)  # keyed by UserField.key — the user's own custom-field answers
    # A deleted account is archived, not removed: its work stays linked to it, and a
    # new signup with the same phone / email gets it back (see account_archive.py).
    deleted_at = Column(DateTime, nullable=True, index=True)
    deleted_by = Column(String, nullable=True)  # no FK: the record survives the deleter's account
    archived_phone_key = Column(String, nullable=True, index=True)
    archived_email_key = Column(String, nullable=True, index=True)
    archive = Column(JSON, nullable=True)  # original contact details + group roles
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(BD_TZ))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))

    permissions: Mapped[list["ProjectPermission"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    tasks_assigned: Mapped[list["Task"]] = relationship(
        back_populates="assignee", foreign_keys="Task.assigned_to", cascade="all, delete-orphan"
    )


class UserAccountLog(Base):
    """What happened to an account and who did it: created, deleted, restored …"""

    __tablename__ = "user_account_logs"

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String, nullable=False)  # created | deleted | restored
    actor_id = Column(String, nullable=True)  # no FK: the entry survives the actor's account
    actor_name = Column(String, nullable=False, default="")
    details = Column(JSON, default=dict)
    created_at = Column(DateTime, default=bd_now, index=True)


class ProjectPermission(Base):
    """Per-executive, per-project feature access. Admins bypass this entirely."""

    __tablename__ = "project_permissions"
    __table_args__ = (UniqueConstraint("user_id", "project_id", name="uq_permission_per_user_project"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)

    can_view: Mapped[bool] = mapped_column(Boolean, default=True)
    can_view_registrations: Mapped[bool] = mapped_column(Boolean, default=False)
    can_edit_event: Mapped[bool] = mapped_column(Boolean, default=False)
    can_edit_fields: Mapped[bool] = mapped_column(Boolean, default=False)
    can_publish: Mapped[bool] = mapped_column(Boolean, default=False)
    can_export: Mapped[bool] = mapped_column(Boolean, default=False)
    can_manage_tasks: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped["User"] = relationship(back_populates="permissions")
    project: Mapped["Project"] = relationship()


class SheetAccess(Base):
    """Explicit per-user exception to normal group-scoped sheet access."""

    __tablename__ = "sheet_access"
    __table_args__ = (UniqueConstraint("user_id", "project_id", name="uq_sheet_access_user_project"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    can_edit = Column(Boolean, default=False, nullable=False)
    granted_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))

    user = relationship("User", foreign_keys=[user_id])
    project = relationship("Project")


class ImportedProgramSheet(Base):
    """A standalone spreadsheet imported into Programs → Sheets."""

    __tablename__ = "imported_program_sheets"

    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    group_id = Column(String, nullable=True, index=True)
    columns = Column(JSON, nullable=False, default=list)
    rows = Column(JSON, nullable=False, default=list)
    sent_rows = Column(JSON, nullable=False, default=dict)
    source_url = Column(Text, nullable=True)
    imported_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=bd_now)
    synced_at = Column(DateTime, nullable=False, default=bd_now)


class Task(Base):
    """A to-do — either a general admin-assigned task, or a customer
    follow-up lead auto-created from a registration. Lead tasks start
    unassigned (assigned_to is null) until an admin assigns an executive;
    the executive then fills the follow-up form, which completes the task
    and syncs the entered data onto the linked Customer's main profile."""

    __tablename__ = "tasks"

    id = Column(BigID, primary_key=True)
    title = Column(String, nullable=False)
    description = Column(Text, default="")
    assigned_to = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    registration_id = Column(BigID, ForeignKey("registrations.id", ondelete="CASCADE"), nullable=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    status = Column(String, default="pending")  # "pending" | "completed"
    due_date = Column(DateTime, nullable=True)
    assigned_at = Column(DateTime, nullable=True)


    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    completed_at = Column(DateTime, nullable=True)
    # who filled the follow-up form (only they may edit it later). No FK on purpose: a deleted
    # account must not block anything. NULL on rows completed before migration 0085.
    completed_by = Column(String, nullable=True)

    # Follow-up form fields (filled by the executive when completing a lead task)
    full_name_update = Column(String, default="")
    location = Column(String, default="")
    profession = Column(String, default="")
    age = Column(Integer, nullable=True)
    customer_problem = Column(Text, default="")
    executive_remarks = Column(Text, default="")
    stage = Column(String, default="")
    first_following_date = Column(DateTime, nullable=True)
    next_following_date = Column(DateTime, nullable=True)
    followup_reason = Column(Text, default="")
    drop_reason = Column(Text, nullable=False, default="", server_default="")  # stage = Dropped
    followup_extra_data = Column(JSON, default=dict)
    followup_id = Column(BigID, ForeignKey("customer_followups.id", ondelete="SET NULL"), nullable=True)
    # Groups a standalone/manual lead and its later follow-up tasks without
    # mixing them with other leads belonging to the same customer.
    root_task_id = Column(BigID, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    manual_lead_data = Column(JSON, default=dict)
    # Owner group of a task that has no event (manual / social lead). Tasks of
    # an event are scoped by that event's group instead. NULL = legacy/global.
    group_id = Column(String, ForeignKey("groups.id", ondelete="SET NULL"), nullable=True, index=True)
    # Set when a new lead was handed straight to the communicator who had this
    # guest in an earlier event (see lead_routing.py). The source is a snapshot
    # (no FK) so the note survives that earlier event being deleted.
    auto_assigned = Column(Boolean, nullable=False, default=False, server_default="false")
    auto_assigned_from_task_id = Column(BigID, nullable=True)
    auto_assign_source = Column(String, nullable=False, default="", server_default="")
    # the next follow-up the communicator scheduled for their own guest (completion
    # cycle): their own work, so it does not use up the daily new-task limit
    is_next_followup = Column(Boolean, nullable=False, default=False, server_default="false")
    # Admin priority marker: these leads must be contacted before normal work.
    is_most_important = Column(Boolean, nullable=False, default=False, server_default="false", index=True)

    assignee = relationship("User", back_populates="tasks_assigned", foreign_keys=[assigned_to])
    creator = relationship("User", foreign_keys=[created_by])
    project = relationship("Project")
    registration = relationship("Registration")
    customer = relationship("Customer")
    root_task = relationship("Task", remote_side=[id], foreign_keys=[root_task_id])


class Project(Base):
    __tablename__ = "projects"
    # Owning group. NULL = global event (everyone with event access sees it);
    # set = group event, visible only to that group's members (+ Super Admin).
    # Deliberately no FK: if the group is deleted the events stay hidden
    # (Super Admin only) instead of silently becoming global.
    group_id = Column(String, nullable=True, index=True)
    # running number of registrations (kept by app/counters.py) — reading it is
    # O(1); counting a billion-row registrations table on every page is not.
    registration_total = Column(BigID, nullable=False, default=0, server_default="0")
    auto_email_on_registration: Mapped[bool] = mapped_column(Boolean, default=False)
    email_template_registration: Mapped[str] = mapped_column(String, default="")
    registration_email_subject: Mapped[str] = mapped_column(String, default="")
    registration_email_html: Mapped[str] = mapped_column(Text, default="")
    registration_email_cc_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    registration_email_cc_list: Mapped[list[str]] = mapped_column(JSON, default=list)
    
    id: Mapped[str] = mapped_column(String, primary_key=True, default=gen_id)
    name: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    # when the program was (last) published — shown on the program list
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Event / admin config
    title_part1: Mapped[str] = mapped_column(String, default="")
    title_part2: Mapped[str] = mapped_column(String, default="")
    place: Mapped[str] = mapped_column(String, default="")
    event_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # combined date+time used for countdown
    display_date: Mapped[str] = mapped_column(String, default="")
    display_time: Mapped[str] = mapped_column(String, default="")
    home_registration_instruction: Mapped[str] = mapped_column(Text, default="")
    registration_instruction: Mapped[str] = mapped_column(Text, default="")
    max_registrations: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # None/0 = unlimited
    ecard_image_path: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    ecard_image_remote_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    
    enable_payment: Mapped[bool] = mapped_column(Boolean, default=False)
    payment_amount: Mapped[int] = mapped_column(Integer, default=0)
    # shown to guests with every registration alert / error (tel: link)
    helpline_number: Mapped[str] = mapped_column(String, default="", server_default="")
    auto_email_on_payment: Mapped[bool] = mapped_column(Boolean, default=False)
    email_template_payment: Mapped[str] = mapped_column(String, default="")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(BD_TZ))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))

    form_fields: Mapped[list["FormField"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="FormField.position"
    )
    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class FormField(Base):
    __tablename__ = "form_fields"
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_field_key_per_project"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, ForeignKey("projects.id"), nullable=False)
    key: Mapped[str] = mapped_column(String, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    type: Mapped[str] = mapped_column(String, default="text")  # text | tel | email | textarea | select
    placeholder: Mapped[str] = mapped_column(String, default="")
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    options: Mapped[list[str]] = mapped_column(JSON, default=list)  # for select fields
    position: Mapped[int] = mapped_column(Integer, default=0)

    project: Mapped["Project"] = relationship(back_populates="form_fields")


class Registration(Base):
    __tablename__ = "registrations"

    id = Column(BigID, primary_key=True)
    reg_id = Column(String, unique=True, default=gen_reg_id)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    data = Column(JSON, default=dict)  # arbitrary form_field key -> value
    # browser/device that submitted it: a re-submit from the same device within
    # 10 minutes replaces this registration instead of creating a duplicate
    device_id = Column(String, nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ), index=True)
    # Immutable snapshot of Project.event_date at submission time. The same
    # event may be edited and run again later; old profile history must keep
    # the date of the run the guest actually registered for.
    program_date = Column(DateTime, nullable=True)
    email_status = Column(String, default="not_requested", index=True)
    email_error = Column(Text, default="")
    # False while a paid registration is still unpaid (payment pending / failed):
    # it stays in the event's list (highlighted) but has no lead task yet. A
    # later submission by the same guest replaces it (routers/public.py).
    complete = Column(Boolean, nullable=False, default=True, server_default="true")
    device_review_pending = Column(Boolean, nullable=False, default=False, server_default="false")
    # Communicator-attributed share links add the program to the guest profile
    # without creating another lead task. Admin/public links leave this false.
    suppress_lead_task = Column(Boolean, nullable=False, default=False, server_default="false")
    # staff member whose share link (or import) brought this registration in —
    # "who added how many" on the program list. NULL = the public form.
    entered_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    # marked by staff on the guest profile (Programs tab)
    attended = Column(Boolean, nullable=False, default=False, server_default="false")
    attend_count = Column(Integer, nullable=False, default=0, server_default="0")
    # contact_keys of data["mobile"] / data["email"], kept in sync below — the
    # instant duplicate check looks up (project_id, key) through an index.
    mobile_key = Column(String, nullable=True)
    # a registration made in a Social Inbox chat by the AI agent (agent_tools.py): who, from which conversation,
    # and the idempotency key that stops a repeated "yes" from registering twice. Cancelled = kept, status changes.
    status = Column(String(12), nullable=False, default="active", server_default="active")  # active | cancelled | expired (unpaid: seat given back)
    cancelled_at = Column(DateTime, nullable=True)
    cancel_reason = Column(String(300), nullable=True)
    source = Column(String(20), nullable=False, default="form", server_default="form")  # form | import | ai_chat | staff
    social_contact_id = Column(Integer, nullable=True, index=True)
    guest_id = Column(Integer, nullable=True, index=True)
    idempotency_key = Column(String(80), nullable=True, unique=True)
    email_key = Column(String, nullable=True)

    __table_args__ = (
        Index("ix_registrations_project_mobile_key", "project_id", "mobile_key"),
        Index("ix_registrations_project_email_key", "project_id", "email_key"),
    )

    project = relationship("Project", back_populates="registrations")
    customer = relationship("Customer", back_populates="registrations")


class RegistrationDeviceApproval(Base):
    __tablename__ = "registration_device_approvals"

    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    device_id = Column(String, primary_key=True)
    approved_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(BD_TZ))


@event.listens_for(Registration, "before_insert")
@event.listens_for(Registration, "before_update")
def _sync_registration_contact_keys(_mapper, _connection, target: Registration) -> None:
    data = target.data or {}
    target.mobile_key = contact_keys.phone_key(data.get("mobile")) or None
    target.email_key = contact_keys.email_key(data.get("email")) or None


class Payment(Base):
    """One SSLCommerz payment session for one registration. `tran_id` is the
    value handed to SSLCommerz and echoed back on success/fail/cancel/IPN."""

    __tablename__ = "payments"

    id = Column(BigID, primary_key=True)
    tran_id = Column(String, unique=True, nullable=False, index=True)
    registration_id = Column(BigID, ForeignKey("registrations.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    amount = Column(Integer, default=0)
    currency = Column(String, default="BDT")
    status = Column(String, default="pending", index=True)  # pending | success | failed | cancelled
    val_id = Column(String, default="")
    card_type = Column(String, default="")
    bank_tran_id = Column(String, default="")
    gateway_response = Column(JSON, default=dict)
    # web-app origin the visitor registered from (https://crm.example.org) —
    # after the gateway we send them back exactly there, never to a guessed URL
    return_base = Column(String, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))

    # an unpaid payment goes with its registration; a paid one is never deleted (routers/projects.py refuses first)
    registration = relationship("Registration", backref=backref("payments", cascade="all, delete-orphan"))


class ArchivedLead(Base):
    """Immutable registration snapshot retained when its source event is deleted."""

    __tablename__ = "archived_leads"

    id = Column(BigID, primary_key=True)
    original_registration_id = Column(Integer, nullable=True, index=True)
    reg_id = Column(String, default="", index=True)
    event_id = Column(String, default="", index=True)
    event_name = Column(String, default="")
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    data = Column(JSON, default=dict)
    registered_at = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), index=True)


class Customer(Base):
    """Master profile deduplicated across every program's registrations,
    matched by mobile or email. Holds admin-managed personal data on top of
    whatever each program's form collected."""

    __tablename__ = "customers"

    id = Column(String, primary_key=True, default=gen_id)
    full_name = Column(String, default="")
    mobile = Column(String, default="", index=True)
    email = Column(String, default="", index=True)
    # contact_keys.phone_key(mobile) / email_key(email), kept in sync below —
    # lets a guest be matched whatever format the number was typed in.
    mobile_key = Column(String, nullable=True, index=True)
    email_key = Column(String, nullable=True, index=True)
    profile_image_url = Column(String, nullable=False, default="")
    profile_image_original_url = Column(String, default="")
    location = Column(String, default="")
    profession = Column(String, default="")
    age = Column(Integer, nullable=True)
    stage = Column(String, default="")  # see STAGE_OPTIONS in schemas.py
    customer_problem = Column(Text, default="")
    executive_remarks = Column(Text, default="")
    first_following_date = Column(DateTime, nullable=True)
    next_following_date = Column(DateTime, nullable=True)
    extra_data = Column(JSON, default=dict)  # keyed by CustomerField.key
    father_name = Column(String, nullable=False, default="", server_default="")
    mother_name = Column(String, nullable=False, default="", server_default="")
    # False once the guest is Dropped: no next follow-up, off every due list.
    # A new registration starts a fresh cycle (lead_routing.start_new_cycle).
    followup_active = Column(Boolean, nullable=False, default=True, server_default="true")
    email_opt_out = Column(Boolean, nullable=False, default=False, server_default="false")  # bulk-email unsubscribe
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))

    registrations = relationship("Registration", back_populates="customer")
    communication_logs = relationship("CommunicationLog", back_populates="customer", cascade="all, delete-orphan")
    followups = relationship("CustomerFollowUp", back_populates="customer", cascade="all, delete-orphan")


@event.listens_for(Customer, "before_insert")
@event.listens_for(Customer, "before_update")
def _sync_customer_contact_keys(_mapper, _connection, target: Customer) -> None:
    target.mobile_key = contact_keys.phone_key(target.mobile) or None
    target.email_key = contact_keys.email_key(target.email) or None


class GuestProgramEntry(Base):
    """A program added to a guest's profile by hand — attended / joined
    without an online registration (walk-in, offline batch, older records)."""

    __tablename__ = "guest_program_entries"

    id = Column(BigID, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    program_name = Column(String, nullable=False, default="")
    # প্রোগ্রামের ধরন: one value of the follow-up form's পরামর্শ (Suggestion) list (followup_options, editable).
    # Entries with a type make the program-wise sheets (routers/program_sheets.py).
    program_type = Column(String(80), nullable=False, default="", server_default="", index=True)
    fee = Column(Integer, nullable=True)  # taka paid / set for this program, None = not given
    session_no = Column(Integer, nullable=True)  # সেশন নম্বর (e.g. the 2nd counselling session), None = not given
    program_date = Column(DateTime, nullable=True)
    attended = Column(Boolean, nullable=False, default=False, server_default="false")
    attend_count = Column(Integer, nullable=False, default=0, server_default="0")
    note = Column(Text, nullable=False, default="", server_default="")
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))

    project = relationship("Project")
    creator = relationship("User", foreign_keys=[created_by])


class GuestProgramNote(Base):
    """A note on one PROGRAM of a guest's Programs tab (user, 15 Dec 2026: "date er moto multi note") — many notes per
    program, each with its time and writer, added with "+ নোট" like a date. A program is the row the tab shows: its name,
    matched like the tab does (`program_key` = the name, spaces squeezed, lower case). Removing one only marks it
    (`deleted_at`), nothing is erased."""

    __tablename__ = "guest_program_notes"

    id = Column(BigID, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    program_key = Column(String(200), nullable=False, default="", server_default="", index=True)
    program_name = Column(String(200), nullable=False, default="", server_default="")
    text = Column(Text, nullable=False, default="", server_default="")
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    deleted_at = Column(DateTime, nullable=True)
    deleted_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    creator = relationship("User", foreign_keys=[created_by])


class CustomerContact(Base):
    """An extra phone number / e-mail of a guest (the main one stays on the
    customer row). One number / e-mail belongs to one guest only, so any of
    them finds the same profile (see guest_contacts.py)."""

    __tablename__ = "customer_contacts"
    __table_args__ = (UniqueConstraint("kind", "key", name="uq_customer_contact_kind_key"),)

    id = Column(BigID, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False)  # phone | email
    value = Column(String, nullable=False)
    key = Column(String, nullable=False)   # contact_keys.phone_key / email_key
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))


class NavSeen(Base):
    """When a person last opened a side-menu section (for its "new" number)."""

    __tablename__ = "nav_seen"

    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    section = Column(String(32), primary_key=True)
    seen_at = Column(DateTime, nullable=False, default=bd_now)


class PushSubscription(Base):
    """One browser / phone that receives Web Push notifications for a user."""

    __tablename__ = "push_subscriptions"

    id = Column(BigID, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint = Column(Text, nullable=False, unique=True)
    p256dh = Column(String, nullable=False)
    auth = Column(String, nullable=False)
    user_agent = Column(String, default="")
    created_at = Column(DateTime, default=bd_now)


class ShortLink(Base):
    """Short registration link: /s/<code> → a program's registration page,
    with the same share attribution as the long link (whose link it is,
    whether it creates a lead task)."""

    __tablename__ = "short_links"
    __table_args__ = (UniqueConstraint("project_id", "created_by", "suppress_lead_task", name="uq_short_link_owner"),)

    code = Column(String(16), primary_key=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    suppress_lead_task = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=bd_now)


class ProjectLinkClick(Base):
    """One program landing-page visit per browser/device.

    The anonymous browser id is unique per program, so refreshes and repeat
    visits from that same device are counted only once.
    """

    __tablename__ = "project_link_clicks"
    __table_args__ = (UniqueConstraint("project_id", "device_id", name="uq_project_link_click_device"),)

    id = Column(BigID, primary_key=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    device_id = Column(String(80), nullable=False)
    created_at = Column(DateTime, default=bd_now, nullable=False)


class CustomerFamilyLink(Base):
    """Family link between two guest profiles: related_id is customer_id's
    `relation` (e.g. বাবা). Saved in both directions (see guest_family.py)."""

    __tablename__ = "customer_family_links"
    __table_args__ = (UniqueConstraint("customer_id", "related_id", name="uq_customer_family_pair"),)

    id = Column(BigID, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    related_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    relation = Column(String, nullable=False, default="")
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)


class CustomerGroup(Base):
    """Which groups may see a guest. A guest is one master record across the
    whole system (matched by mobile/email), but a group only sees guests linked
    to it: registered in its event, entered by its members, or shared globally
    (group_id "" — guests of global events and records from before v15)."""

    __tablename__ = "customer_groups"
    __table_args__ = (Index("ix_customer_groups_group_customer", "group_id", "customer_id"),)

    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), primary_key=True)
    group_id = Column(String, primary_key=True, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))


class EmailOutbox(Base):
    """Registration / payment emails waiting to be sent. Written in the same
    commit as the registration, so a restart never loses one: a background
    job sends whatever is due and retries failures with a growing delay."""

    __tablename__ = "email_outbox"
    __table_args__ = (Index("ix_email_outbox_due", "status", "next_attempt_at"),)

    id = Column(BigID, primary_key=True)
    registration_id = Column(BigID, ForeignKey("registrations.id", ondelete="CASCADE"), nullable=True, index=True)
    to = Column(String, nullable=False)
    subject = Column(String, nullable=False, default="")
    html = Column(Text, nullable=False, default="")
    cc = Column(JSON, default=list)
    attachments = Column(JSON, nullable=True)
    status = Column(String, nullable=False, default="pending")  # pending | sending | sent | failed
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime, nullable=True)
    locked_at = Column(DateTime, nullable=True)
    last_error = Column(Text, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    sent_at = Column(DateTime, nullable=True)


class RateLimitHit(Base):
    """Shared rate-limit counters (every API worker / container sees the same
    numbers). One row per key per time window."""

    __tablename__ = "rate_limit_hits"

    key = Column(String, primary_key=True)
    window_start = Column(BigID, primary_key=True)
    count = Column(Integer, nullable=False, default=0)


class RevokedToken(Base):
    """Login tokens ended by Logout before their natural expiry."""

    __tablename__ = "revoked_tokens"

    jti = Column(String, primary_key=True)
    expires_at = Column(DateTime, nullable=False, index=True)


class CustomerFollowUp(Base):
    __tablename__ = "customer_followups"

    id = Column(BigID, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_to = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    scheduled_at = Column(DateTime, nullable=False, index=True)
    note = Column(Text, default="")
    result = Column(Text, default="")
    stage = Column(String, default="")
    completed = Column(Boolean, default=False)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), index=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))

    customer = relationship("Customer", back_populates="followups")
    assignee = relationship("User", foreign_keys=[assigned_to])
    creator = relationship("User", foreign_keys=[created_by])



class CustomerField(Base):
    """Admin-configurable schema for the extra personal-data fields shown on
    every customer profile (address, DOB, NID, notes, etc.) — global, not
    per-project, since one profile spans many programs."""

    __tablename__ = "customer_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    type: Mapped[str] = mapped_column(String, default="text")  # text | textarea | date | select
    options: Mapped[list[str]] = mapped_column(JSON, default=list)
    position: Mapped[int] = mapped_column(Integer, default=0)


class UserField(Base):
    """Admin-configurable schema for extra profile fields every user fills in on
    their own profile — global, not per-user, mirrors CustomerField."""

    __tablename__ = "user_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    type: Mapped[str] = mapped_column(String, default="text")  # text | textarea | date | select
    options: Mapped[list[str]] = mapped_column(JSON, default=list)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)


class CommunicationLog(Base):
    """Permanent audit trail of every communication between an executive and
    a customer. Created whenever a task linked to a customer is marked complete.
    Allows tracking the full history of interactions and stage transitions."""

    __tablename__ = "communication_logs"

    id = Column(BigID, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id = Column(BigID, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    executive_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    
    # Snapshot of the form data at the time of communication
    full_name = Column(String, default="")
    location = Column(String, default="")
    profession = Column(String, default="")
    age = Column(Integer, nullable=True)
    customer_problem = Column(Text, default="")
    executive_remarks = Column(Text, default="")
    stage = Column(String, default="")
    first_following_date = Column(DateTime, nullable=True)
    next_following_date = Column(DateTime, nullable=True)
    
    # Metadata
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), index=True)

    customer = relationship("Customer", back_populates="communication_logs")
    executive = relationship("User", foreign_keys=[executive_id])


class AppSetting(Base):
    """Admin-only key/value store for site-wide settings — payment gateway
    keys, email/SMTP config, third-party API keys, etc. Secret values are
    masked when read back over the API."""

    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True, nullable=False)
    label = Column(String, nullable=False)
    category = Column(String, default="other")  # email | payment | other
    is_secret = Column(Boolean, default=False)
    value = Column(Text, default="")
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))


class AiSavedChat(Base):
    """The staff's saved AI chats and personal AI memory (routers/ai_chat_store.py); only the owner reads them."""

    __tablename__ = "ai_saved_chats"

    key = Column(String, primary_key=True)
    value = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))


class Report(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    title = Column(String, default="")
    summary = Column(Text, default="")
    report_date = Column(DateTime, nullable=False)
    executive_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    designation = Column(String, default="")
    mobile = Column(String, default="")
    center = Column(String, default="")
    purpose = Column(String, default="")
    specific_program = Column(String, default="")
    contact_target = Column(String, default="")
    received_promaster = Column(Integer, default=0)
    received_graduate = Column(Integer, default=0)
    received_associate = Column(Integer, default=0)
    received_brandnew = Column(Integer, default=0)
    notreceived_promaster = Column(Integer, default=0)
    notreceived_graduate = Column(Integer, default=0)
    notreceived_associate = Column(Integer, default=0)
    notreceived_brandnew = Column(Integer, default=0)
    time1_start = Column(String, default="")
    time1_end = Column(String, default="")
    time2_start = Column(String, default="")
    time2_end = Column(String, default="")
    time3_start = Column(String, default="")
    time3_end = Column(String, default="")
    meditation_before = Column(String, default="হ্যাঁ")
    prayer_after = Column(String, default="হ্যাঁ")
    positives = Column(Text, default="")
    challenges = Column(Text, default="")
    suggestions = Column(Text, default="")
    executive = relationship("User", foreign_keys=[executive_id])
    feedbacks = relationship("ReportFeedback", back_populates="report", cascade="all, delete-orphan")

class ReportFeedback(Base):
    __tablename__ = "report_feedbacks"
    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    admin_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    feedback = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    report = relationship("Report", back_populates="feedbacks")
    admin = relationship("User", foreign_keys=[admin_id])
    

class Notification(Base):
    __tablename__ = "notifications"

    id = Column(BigID, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    message = Column(String, nullable=False)
    type = Column(String, default="general")
    target_url = Column(String, nullable=True)
    # who caused it (the logged-in person of that request); None = the system
    actor_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))


class SoftwareFeedback(Base):
    __tablename__ = "software_feedbacks"

    id = Column(BigID, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String, nullable=False, default="feedback")
    subject = Column(String, nullable=False, default="")
    message = Column(Text, nullable=False)
    reply = Column(Text, nullable=False, default="")
    replied_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    replied_at = Column(DateTime, nullable=True)
    super_admin_read_at = Column(DateTime, nullable=True)
    user_read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), nullable=False, index=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ), nullable=False)

    user = relationship("User", foreign_keys=[user_id])
    replier = relationship("User", foreign_keys=[replied_by])

    

class DailyReport(Base):
    __tablename__ = "daily_reports"

    id = Column(Integer, primary_key=True)
    executive_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    group_id = Column(String, ForeignKey("groups.id", ondelete="SET NULL"), nullable=True, index=True)
    report_date = Column(DateTime, nullable=True)
    designation = Column(String, default="")
    mobile = Column(String, default="")
    center = Column(String, default="")
    purpose = Column(String, default="")
    specific_program = Column(String, default="")

    contact_target = Column(String, default="")
    received_promaster = Column(Integer, default=0)
    received_graduate = Column(Integer, default=0)
    received_associate = Column(Integer, default=0)
    received_brandnew = Column(Integer, default=0)
    notreceived_promaster = Column(Integer, default=0)
    notreceived_graduate = Column(Integer, default=0)
    notreceived_associate = Column(Integer, default=0)
    notreceived_brandnew = Column(Integer, default=0)

    time1_start = Column(String, default="")
    time1_end = Column(String, default="")
    time2_start = Column(String, default="")
    time2_end = Column(String, default="")
    time3_start = Column(String, default="")
    time3_end = Column(String, default="")
    meditation_before = Column(String, default="")
    prayer_after = Column(String, default="")

    positives = Column(Text, default="")
    challenges = Column(Text, default="")
    suggestions = Column(Text, default="")

    admin_feedback = Column(Text, default="")
    # first reviewer who opened the report / who wrote the feedback (user ids, no FK:
    # the note survives the account being removed)
    seen_by = Column(String, nullable=True)
    seen_at = Column(DateTime, nullable=True)
    feedback_by = Column(String, nullable=True)
    feedback_at = Column(DateTime, nullable=True)
    # the report's owner opened the feedback (POST /api/reports/{id}/feedback/seen); a newer feedback_at means
    # the latest feedback is still unseen (migration 20270104_0104)
    feedback_seen_at = Column(DateTime, nullable=True)
    # answers to the extra report fields (Settings of the report form), key -> value
    extra_data = Column(JSON, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    # manual = the person submitted it; auto = submitted at 12:00am from their work + draft; absent = no work, no
    # report that day (app/report_autosubmit.py, migration 20261223_0092)
    submit_kind = Column(String(10), nullable=True, default="manual", server_default="manual")
    # the owner edited it after submitting (PATCH /api/reports/{id}, migration 20261224_0093)
    edited_at = Column(DateTime, nullable=True)
    edited_by = Column(String, nullable=True)


    executive = relationship("User")
    group = relationship("Group")
    

class EmailTemplate(Base):
    __tablename__ = "email_templates"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    subject = Column(String, default="")
    html_body = Column(Text, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.now(BD_TZ), onupdate=lambda: datetime.now(BD_TZ))
    

class LeadMerge(Base):
    """A lead merged into another lead of the same guest (guest profile → All Leads, drag one onto the other).
    The source lead's data went into the target lead; the source is hidden from All Leads and its tasks left
    the task list. Both leads' data before the merge are kept here (audit)."""

    __tablename__ = "lead_merges"

    id = Column(Integer, primary_key=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    source_lead = Column(String(40), nullable=False)  # "reg-12" | "task-34"
    target_lead = Column(String(40), nullable=False)
    merged_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    merged_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    source_data = Column(JSON, default=dict)
    target_data_before = Column(JSON, default=dict)


class CallLog(Base):
    __tablename__ = "call_logs"
    id = Column(BigID, primary_key=True)
    task_id = Column(BigID, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    executive_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    phone_number = Column(String, default="")
    received = Column(Boolean, nullable=True)
    duration_seconds = Column(Integer, default=0)
    notes = Column(Text, default="")
    provider = Column(String, default="")
    started_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    task = relationship("Task")
    customer = relationship("Customer")
    executive = relationship("User")
    
    
# backend/app/models.py — append

class ExecutiveSession(Base):
    __tablename__ = "executive_sessions"
    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    login_at = Column(DateTime, default=bd_now)
    logout_at = Column(DateTime, nullable=True)
    last_heartbeat_at = Column(DateTime, default=bd_now)
    proper_work_minutes = Column(Float, default=0)
    created_at = Column(DateTime, default=bd_now)


class ExecutiveActivityLog(Base):
    __tablename__ = "executive_activity_logs"
    id = Column(BigID, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("executive_sessions.id", ondelete="SET NULL"), nullable=True)
    activity_type = Column(String, nullable=False)  # profile_viewed|profile_updated|followup_added|note_added|status_changed|task_completed|other
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    details = Column(JSON, default=dict)
    ip_address = Column(String, default="")
    created_at = Column(DateTime, default=bd_now, index=True)


class CustomerCommunication(Base):
    __tablename__ = "customer_communications"
    id = Column(BigID, primary_key=True)
    executive_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    method = Column(String, default="call")  # call|whatsapp|sms|email|in_person|other
    communication_at = Column(DateTime, default=bd_now)
    duration_minutes = Column(Integer, default=0)
    outcome = Column(String, default="other")  # interested|not_interested|wants_to_join|already_graduate|no_response|followup_required|call_back_later|invalid_contact|other
    notes = Column(Text, default="")
    follow_up_date = Column(DateTime, nullable=True)
    interest_level = Column(String, default="")
    joined_program = Column(Boolean, default=False)
    graduated = Column(Boolean, default=False)
    followup_completed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=bd_now, index=True)


class ExecutiveTarget(Base):
    __tablename__ = "executive_targets"
    __table_args__ = (UniqueConstraint("user_id", "period", name="uq_target_user_period"),)
    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    period = Column(String, nullable=False)  # daily|weekly|monthly
    communication_target = Column(Integer, default=0)
    interested_target = Column(Integer, default=0)
    join_target = Column(Integer, default=0)
    followup_target = Column(Integer, default=0)
    graduate_target = Column(Integer, default=0)
    productive_hour_target = Column(Integer, default=0)
    point_target = Column(Integer, default=0)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


class AdminPerformanceFeedback(Base):
    __tablename__ = "admin_performance_feedback"
    id = Column(Integer, primary_key=True)
    executive_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_id = Column(String, ForeignKey("users.id"), nullable=True)
    feedback = Column(Text, nullable=False)
    created_at = Column(DateTime, default=bd_now)
    
class AgentPermission(Base):
    __tablename__ = "agent_permissions"
    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    resource_name = Column(String)   # 'customers', 'tasks', 'reports', 'reminders'
    access_level = Column(String)    # 'none' | 'read' | 'read_write'

class AgentReminder(Base):
    __tablename__ = "agent_reminders"
    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    message = Column(String)
    remind_at = Column(DateTime)
    is_sent = Column(Boolean, default=False)


class ReminderAutomation(Base):
    __tablename__ = "reminder_automations"
    __table_args__ = (Index("ix_reminder_automations_due", "enabled", "next_run_at"),)

    id = Column(BigID, primary_key=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    group_id = Column(String, ForeignKey("groups.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(160), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    trigger_type = Column(String(20), nullable=False)  # schedule | event
    trigger_config = Column(JSON, nullable=False, default=dict)
    action_type = Column(String(20), nullable=False)  # notify | task | chat
    action_config = Column(JSON, nullable=False, default=dict)
    next_run_at = Column(DateTime, nullable=True, index=True)
    last_event_id = Column(BigID, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, nullable=False, default=bd_now)
    updated_at = Column(DateTime, nullable=False, default=bd_now, onupdate=bd_now)


class ReminderAutomationRun(Base):
    __tablename__ = "reminder_automation_runs"
    __table_args__ = (UniqueConstraint("automation_id", "dedupe_key", name="uq_reminder_automation_run"),)

    id = Column(BigID, primary_key=True)
    automation_id = Column(BigID, ForeignKey("reminder_automations.id", ondelete="CASCADE"), nullable=False, index=True)
    dedupe_key = Column(String(160), nullable=False)
    status = Column(String(20), nullable=False, default="pending")  # pending | working | done | failed
    triggered_at = Column(DateTime, nullable=False, default=bd_now)
    error = Column(Text, nullable=True)


class ClaudeConnection(Base):
    """A personal token with which Claude (Desktop, via MCP) works as this
    account — with exactly the account's own permissions (claude_mcp.py)."""

    __tablename__ = "claude_connections"

    id = Column(BigID, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False, default="Claude Desktop")
    token_hash = Column(String, nullable=False, unique=True)
    token_hint = Column(String, nullable=False, default="")  # last 4 characters, to recognise it
    can_write = Column(Boolean, nullable=False, default=False, server_default="false")
    request_count = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, default=bd_now)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    # set when Claude (Desktop) actually connects — the "✓ connected" sign in Settings
    first_connected_at = Column(DateTime, nullable=True)
    last_connected_at = Column(DateTime, nullable=True)
    client_name = Column(String, nullable=False, default="", server_default="")


class Banner(Base):
    """A banner on the front pages (Overview, My performance, phone Home).
    Made in Settings → ব্যানার. kind = what it is about; an "event" banner is
    tied to a program and fills {program} {date} {place} {count} by itself."""

    __tablename__ = "banners"

    id = Column(BigID, primary_key=True)
    kind = Column(String, nullable=False, default="custom")
    title = Column(String, nullable=False, default="")
    subtitle = Column(String, nullable=False, default="")
    cta_label = Column(String, nullable=False, default="")
    cta_link = Column(String, nullable=False, default="")
    project_id = Column(String, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    background = Column(String, nullable=False, default="ocean")  # template key
    image_url = Column(String, nullable=False, default="")  # optional photo background
    overlay = Column(Integer, nullable=False, default=45)  # 0-85 darkening over a photo
    text_theme = Column(String, nullable=False, default="light")  # light | dark
    align = Column(String, nullable=False, default="left")  # left | center
    icon = Column(String, nullable=False, default="ti-speakerphone")
    audience = Column(String, nullable=False, default="all")  # all | communicators | admins
    # advanced look: text position / size / colour, photo focus & zoom, height,
    # button style … (see routers/banners.py STYLE_RULES)
    style = Column(JSON, nullable=False, default=dict)
    starts_at = Column(DateTime, nullable=True)
    ends_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


class AgentAuditLog(Base):
    __tablename__ = "agent_audit_log"
    id = Column(BigID, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tool_name = Column(String)
    input_params = Column(JSON)
    result_summary = Column(String)
    run_id = Column(BigID, nullable=True, index=True)  # workflow run this step belongs to
    created_at = Column(DateTime, server_default=func.now())

class AgentConversation(Base):
    __tablename__ = "agent_conversations"
    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role = Column(String)   # user | assistant
    content = Column(CompressedText)
    created_at = Column(DateTime, server_default=func.now())


class Post(Base):
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)  # None = org-wide
    author_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    content = Column(Text, nullable=False)
    post_type = Column(String, default="text")  # text | image | video | link | poll
    is_pinned = Column(Boolean, default=False)

    # link preview
    link_url = Column(String, nullable=True)
    link_title = Column(String, nullable=True)
    link_domain = Column(String, nullable=True)

    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    author = relationship("User")
    project = relationship("Project")
    attachments = relationship("PostAttachment", back_populates="post", cascade="all, delete-orphan")
    comments = relationship("PostComment", back_populates="post", cascade="all, delete-orphan")
    reactions = relationship("PostReaction", back_populates="post", cascade="all, delete-orphan")
    poll_options = relationship("PollOption", back_populates="post", cascade="all, delete-orphan")


class PostAttachment(Base):
    __tablename__ = "post_attachments"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    file_url = Column(String, nullable=False)
    file_type = Column(String, nullable=False)  # image | video

    post = relationship("Post", back_populates="attachments")


class FeedUserPreference(Base):
    __tablename__ = "feed_user_preferences"
    __table_args__ = (UniqueConstraint("user_id", "post_id", name="uq_feed_user_preference_user_post"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    is_saved = Column(Boolean, default=False)
    is_hidden = Column(Boolean, default=False)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


class PostComment(Base):
    __tablename__ = "post_comments"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    author_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=bd_now)

    post = relationship("Post", back_populates="comments")
    author = relationship("User")


class PostReaction(Base):
    __tablename__ = "post_reactions"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_post_reaction_user"),)

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reaction_type = Column(String, default="like")

    post = relationship("Post", back_populates="reactions")


class PollOption(Base):
    __tablename__ = "poll_options"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    label = Column(String, nullable=False)

    post = relationship("Post", back_populates="poll_options")
    votes = relationship("PollVote", back_populates="option", cascade="all, delete-orphan")


class PollVote(Base):
    __tablename__ = "poll_votes"
    __table_args__ = (UniqueConstraint("option_id", "user_id", name="uq_poll_vote_user_option"),)

    id = Column(Integer, primary_key=True, index=True)
    option_id = Column(Integer, ForeignKey("poll_options.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    option = relationship("PollOption", back_populates="votes")


class FeedAd(Base):
    __tablename__ = "feed_ads"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    image_url = Column(String, nullable=False)
    website_url = Column(String, nullable=False)
    cta_text = Column(String, nullable=False)
    sponsor_name = Column(String, nullable=False)
    placement = Column(String, nullable=False)  # "first" | "after" | "banner"
    after_posts = Column(Integer, nullable=True)
    is_active = Column(Boolean, default=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        CheckConstraint("placement IN ('first', 'after', 'banner')", name="ck_feed_ad_placement"),
        CheckConstraint("placement != 'after' OR after_posts >= 1", name="ck_feed_ad_after_posts"),
    )


# ─────────────────────────────────────────────────────────────────────────
# Groups, dynamic roles & permissions, access grants, 1-to-1 chat
# ─────────────────────────────────────────────────────────────────────────


class Role(Base):
    """A named bundle of permissions. System roles (new_user, users,
    communicator, admin, super_admin) are seeded and cannot be deleted;
    Super Admin can create any number of custom roles."""

    __tablename__ = "roles"

    id = Column(String, primary_key=True, default=gen_id)
    key = Column(String, unique=True, nullable=False, index=True)
    name = Column(String, nullable=False)
    description = Column(String, default="")
    is_system = Column(Boolean, default=False)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    permissions = relationship("RolePermission", back_populates="role", cascade="all, delete-orphan")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission", name="uq_role_permission"),)

    id = Column(Integer, primary_key=True)
    role_id = Column(String, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False, index=True)
    permission = Column(String, nullable=False)

    role = relationship("Role", back_populates="permissions")


class Group(Base):
    __tablename__ = "groups"

    id = Column(String, primary_key=True, default=gen_id)
    name = Column(String, unique=True, nullable=False)
    description = Column(String, default="")
    image_url = Column(String, nullable=False, default="")
    image_original_url = Column(String, default="")  # uncropped upload, shown full size
    # Free-form extra details shown on the group details page: [{"label": ..., "value": ...}]
    extra_fields = Column(JSON, default=list)
    is_active = Column(Boolean, default=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    members = relationship("GroupMember", back_populates="group", cascade="all, delete-orphan")
    join_requests = relationship("JoinRequest", back_populates="group", cascade="all, delete-orphan")


class GroupMember(Base):
    """A user's membership in a group. The role is per-membership, so the
    same person can be Admin in one group and Communicator in another."""

    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_member"),)

    id = Column(Integer, primary_key=True)
    group_id = Column(String, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role_id = Column(String, ForeignKey("roles.id"), nullable=False)
    added_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)

    group = relationship("Group", back_populates="members")
    user = relationship("User", foreign_keys=[user_id])
    role = relationship("Role")
    extra_permissions = relationship("GroupMemberPermission", cascade="all, delete-orphan")


class ProjectMemberPermission(Base):
    """An extra permission for one group member in ONE program of that group
    (on top of their role). Goes away with the membership or the program."""

    __tablename__ = "project_member_permissions"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", "permission", name="uq_project_member_permission"),
        ForeignKeyConstraint(["group_id", "user_id"], ["group_members.group_id", "group_members.user_id"], ondelete="CASCADE"),
    )

    id = Column(Integer, primary_key=True)
    group_id = Column(String, nullable=False, index=True)
    user_id = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    permission = Column(String, nullable=False)
    granted_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)


class GroupMemberPermission(Base):
    __tablename__ = "group_member_permissions"
    __table_args__ = (
        UniqueConstraint("group_id", "user_id", "permission", name="uq_group_member_permission"),
        ForeignKeyConstraint(["group_id", "user_id"], ["group_members.group_id", "group_members.user_id"], ondelete="CASCADE"),
    )

    id = Column(Integer, primary_key=True)
    group_id = Column(String, nullable=False, index=True)
    user_id = Column(String, nullable=False, index=True)
    permission = Column(String, nullable=False)
    granted_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)


class JoinRequest(Base):
    __tablename__ = "join_requests"

    id = Column(Integer, primary_key=True)
    group_id = Column(String, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message = Column(Text, default="")
    status = Column(String, default="pending", index=True)  # pending | approved | rejected | cancelled
    decided_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=bd_now)

    group = relationship("Group", back_populates="join_requests")
    user = relationship("User", foreign_keys=[user_id])


class DataAccessGrant(Base):
    """Time-limited access handed out by a Super Admin.
    group_id NULL  -> access to the main (all-groups) database.
    group_id set   -> access to that one group's data (cross-group special permission)."""

    __tablename__ = "data_access_grants"

    id = Column(Integer, primary_key=True)
    grantee_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    group_id = Column(String, ForeignKey("groups.id", ondelete="CASCADE"), nullable=True, index=True)
    note = Column(String, default="")
    starts_at = Column(DateTime, default=bd_now)
    expires_at = Column(DateTime, nullable=False)
    granted_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=bd_now)

    grantee = relationship("User", foreign_keys=[grantee_id])
    group = relationship("Group")


class ChatConversation(Base):
    """One-to-one conversation. user_a_id < user_b_id always, so a pair of
    users maps to exactly one row."""

    __tablename__ = "chat_conversations"
    __table_args__ = (UniqueConstraint("user_a_id", "user_b_id", name="uq_chat_pair"),)

    id = Column(Integer, primary_key=True)
    user_a_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user_b_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    last_message_at = Column(DateTime, default=bd_now, index=True)
    created_at = Column(DateTime, default=bd_now)

    messages = relationship("ChatMessage", back_populates="conversation", cascade="all, delete-orphan")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(BigID, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body = Column(CompressedText, nullable=False)
    kind = Column(String, default="text")  # text | image | file
    attachment_url = Column(String, nullable=True)
    attachment_name = Column(String, nullable=True)
    attachment_size = Column(Integer, nullable=True)
    attachment_mime = Column(String, nullable=True)
    # several files sent together (one bubble): [{url, name, size, mime, kind}];
    # attachment_* above keep the first one for older readers
    attachments = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)
    read_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    edited_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    reactions = Column(JSON, default=dict)
    # WhatsApp-style tools: the message this one answers, a forwarded copy, pinned to the top of the chat
    reply_to_id = Column(BigID, nullable=True)
    forwarded = Column(Boolean, nullable=False, default=False)
    pinned_at = Column(DateTime, nullable=True)
    pinned_by = Column(String, nullable=True)

    conversation = relationship("ChatConversation", back_populates="messages")


class ChatPin(Base):
    """A chat one user pinned to the top of their own chat list (direct conversation or group)."""

    __tablename__ = "chat_pins"
    __table_args__ = (UniqueConstraint("user_id", "kind", "ref_id", name="uq_chat_pin"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)  # direct | group
    ref_id = Column(String(64), nullable=False)  # conversation id / group id
    created_at = Column(DateTime, default=bd_now)


class CallRecord(Base):
    """One call placed from the in-browser softphone: the full call history
    (answered or not) and, when recording is on for the caller, the recording.
    Separate from call_logs, which hold the follow-up form's call result."""

    __tablename__ = "call_records"

    id = Column(BigID, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    task_id = Column(BigID, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    phone = Column(String, nullable=False, default="")
    provider = Column(String, nullable=False, default="")
    sip_number = Column(String, nullable=False, default="")  # the caller's own SIP number
    direction = Column(String, nullable=False, default="out")
    status = Column(String, nullable=False, default="calling")  # calling | answered | missed | failed
    end_cause = Column(String, nullable=False, default="")
    started_at = Column(DateTime, default=bd_now, index=True)
    answered_at = Column(DateTime, nullable=True)
    held_at = Column(DateTime, nullable=True)  # since when user_id keeps the other person waiting; empty = not on hold
    ended_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, nullable=False, default=0)
    record_requested = Column(Boolean, nullable=False, default=False)  # recording was on for this call
    recording_file = Column(String, nullable=True)  # name inside CALL_RECORDINGS_DIR (private)
    recording_size = Column(Integer, nullable=True)
    recording_mime = Column(String, nullable=True)
    # কল ম্যানেজমেন্ট (migration 0089): price fixed when the call ends, so a later rate change
    # does not rewrite old bills (a manager can recalculate one month on purpose)
    billable_seconds = Column(Integer, nullable=True)
    rate_per_min = Column(Float, nullable=True)
    rate_name = Column(String(120), nullable=True)
    cost = Column(Float, nullable=True)
    disposition = Column(String(40), nullable=True)  # interested | not_interested | call_back | ...
    note = Column(Text, nullable=True)
    # AI সারাংশ (migration 0103, call_summary.py): {status, transcript, summary, wants, next_step, followup_at,
    # disposition, at, error, applied}; made only when "রেকর্ডিং থেকে AI সারাংশ" is on
    ai_summary = Column(JSON, nullable=True)

    user = relationship("User", foreign_keys=[user_id])
    customer = relationship("Customer")


class CallNumberTag(Base):
    """A staff member's tag on a phone number of the call list (কল তালিকা). Seen by whoever may see that person's
    calls (call_center.team_user_ids) — never by another group."""

    __tablename__ = "call_number_tags"
    __table_args__ = (UniqueConstraint("phone_key", "label", "created_by", name="uq_call_number_tag"),)

    id = Column(BigID, primary_key=True)
    phone_key = Column(String(40), nullable=False, index=True)  # contact_keys.phone_key
    label = Column(String(40), nullable=False)
    created_by = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=bd_now)


class GroupMessage(Base):
    """Group-wide chat: visible to every current member of the group."""

    __tablename__ = "group_messages"

    id = Column(BigID, primary_key=True)
    group_id = Column(String, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body = Column(CompressedText, nullable=False)
    kind = Column(String, default="text")
    attachment_url = Column(String, nullable=True)
    attachment_name = Column(String, nullable=True)
    attachment_size = Column(Integer, nullable=True)
    attachment_mime = Column(String, nullable=True)
    attachments = Column(JSON, nullable=True)  # see ChatMessage.attachments
    created_at = Column(DateTime, default=bd_now, index=True)
    edited_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    reactions = Column(JSON, default=dict)
    receipts = Column(JSON, default=dict)
    reply_to_id = Column(BigID, nullable=True)  # see ChatMessage
    forwarded = Column(Boolean, nullable=False, default=False)
    pinned_at = Column(DateTime, nullable=True)
    pinned_by = Column(String, nullable=True)

    group = relationship("Group")
    sender = relationship("User", foreign_keys=[sender_id])


class GroupMessageRead(Base):
    """Per-user read marker for group messages (last group message id seen)."""

    __tablename__ = "group_message_reads"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_message_read"),)

    id = Column(Integer, primary_key=True)
    group_id = Column(String, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    last_read_message_id = Column(Integer, default=0)


class BroadcastMessage(Base):
    """Organisation-wide notice/announcement, visible to every active user."""

    __tablename__ = "broadcast_messages"

    id = Column(Integer, primary_key=True)
    sender_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body = Column(CompressedText, nullable=False)
    kind = Column(String, default="text")
    attachment_url = Column(String, nullable=True)
    attachment_name = Column(String, nullable=True)
    attachment_size = Column(Integer, nullable=True)
    attachment_mime = Column(String, nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)

    sender = relationship("User", foreign_keys=[sender_id])


class BroadcastMessageRead(Base):
    __tablename__ = "broadcast_message_reads"
    __table_args__ = (UniqueConstraint("user_id", name="uq_broadcast_message_read"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    last_read_message_id = Column(Integer, default=0)


class SocialGuest(Base):
    """One guest, however many platforms they write from: every Messenger / Instagram / WhatsApp conversation of
    the same person points here. Mobile number and e-mail identify the person (see social_guests.py); two profiles
    of the same guest can be merged."""

    __tablename__ = "social_guests"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), default="")
    phone = Column(String(30), default="", index=True)
    email = Column(String(200), default="", index=True)
    details = Column(Text, default="")
    profile = Column(JSON, default=dict)  # district, address, age, gender, profession
    extra = Column(JSON, default=list)  # staff-added fields [{label, value}]
    # the staff member who looks after this guest in the Social Inbox (set by an admin)
    assigned_to = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_at = Column(DateTime, nullable=True)
    # the "সব গ্রুপ (Global)" switch: on = every group's staff see / work with this guest. A new guest starts on when
    # nobody is assigned (like an unassigned guest always was), off when created already assigned; assigning turns it off, un-assigning turns it on; the Super Admin can switch it
    # either way (PUT /api/social/guests/{id}/global, migration 20270105_0105)
    is_global = Column(Boolean, nullable=False, server_default=sa_true(),
                       default=lambda ctx: ctx.get_current_parameters().get("assigned_to") is None)
    created_at = Column(DateTime, default=bd_now, index=True)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    contacts = relationship("SocialContact", back_populates="guest")
    assignee = relationship("User", foreign_keys=[assigned_to])
    assigner = relationship("User", foreign_keys=[assigned_by])


class SocialContact(Base):
    """A person who wrote to us on Messenger or WhatsApp. Doubles as the lead
    record: `name`, `phone` and `details` are filled in automatically from the
    conversation (see social_bot.py)."""

    __tablename__ = "social_contacts"
    __table_args__ = (UniqueConstraint("channel_id", "channel", "external_id", name="uq_social_contact_channel_external"),)

    id = Column(Integer, primary_key=True)
    channel_id = Column(String(32), ForeignKey("social_channels.id", ondelete="SET NULL"), nullable=True, index=True)
    channel = Column(String, nullable=False, index=True)  # messenger | whatsapp
    external_id = Column(String, nullable=False)  # Messenger PSID / WhatsApp wa_id
    profile_name = Column(String, default="")  # name shown on the platform
    profile_pic = Column(String, default="")  # copy of the platform profile picture in /uploads ("" = none / WhatsApp)
    # where the person came from most recently: {kind: ad | post | link | other, ad_id, title, url, post_id, ref, at}
    source = Column(JSON, default=dict)
    # personal details kept by staff ("তথ্য"): email, district, address, age, gender, profession + `extra` [{label, value}]
    profile = Column(JSON, default=dict)
    guest_id = Column(Integer, ForeignKey("social_guests.id", ondelete="SET NULL"), nullable=True, index=True)
    # what the platform's profile API told us: first/last name, username, gender, locale, timezone, followers …
    platform_info = Column(JSON, default=dict)
    # when this guest's earlier chats (from before the app was connected) were fetched; None = not yet
    history_synced_at = Column(DateTime, nullable=True)
    name = Column(String, default="")  # name the customer told us
    phone = Column(String, default="", index=True)
    details = Column(Text, default="")  # what they want / their problem
    status = Column(String, default="collecting", index=True)  # collecting | complete | converted
    # the per-conversation automatic-message switch: True = off (the default; staff turn it on per chat)
    bot_paused = Column(Boolean, default=True)
    bot_state = Column(JSON, default=dict)
    # AI agent workflow state (see social_ai.py)
    workflow_step = Column(String(60), default="")  # the step the guest is being asked right now
    workflow_failed_attempts = Column(Integer, default=0)
    workflow_completed = Column(Boolean, default=False)
    workflow_bypassed = Column(Boolean, default=False)  # guest ignored the flow too often: answer directly
    workflow_data = Column(JSON, default=dict)  # answers to custom workflow steps
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    task_id = Column(BigID, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)  # set once pushed to Tasks
    last_inbound_at = Column(DateTime, nullable=True)
    last_message_at = Column(DateTime, default=bd_now, index=True)
    completed_at = Column(DateTime, nullable=True)
    # pinned conversations stay at the top of the inbox list (for the whole team)
    pinned_at = Column(DateTime, nullable=True)
    pinned_by = Column(String, nullable=True)
    # the block list (social_block.py): set = no reply, bell or lead, and not in the inbox list
    blocked_at = Column(DateTime, nullable=True)
    blocked_by = Column(String, nullable=True)  # "ai" or a user id
    block_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    social_channel = relationship("SocialChannel", back_populates="contacts")
    messages = relationship("SocialMessage", back_populates="contact", cascade="all, delete-orphan")
    guest = relationship("SocialGuest", back_populates="contacts")


class SocialLead(Base):
    """One lead entry made from a Social Inbox conversation ("লিড" button). At most one per guest per day; it can be
    edited later and sent to the Task list. Who made / last changed it, and when, is kept."""

    __tablename__ = "social_leads"
    __table_args__ = (UniqueConstraint("contact_id", "lead_date", name="uq_social_lead_contact_day"),)

    id = Column(BigID, primary_key=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    guest_id = Column(Integer, ForeignKey("social_guests.id", ondelete="SET NULL"), nullable=True, index=True)
    lead_date = Column(Date, nullable=False, index=True)  # Dhaka date of the entry
    created_via = Column(String(10), default="human")  # human (a staff member) | ai (the AI agent) | auto (from the conversation)
    name = Column(String(120), default="")
    phone = Column(String(30), default="", index=True)
    channel = Column(String(20), default="")
    channel_id = Column(String(32), ForeignKey("social_channels.id", ondelete="SET NULL"), nullable=True)
    channel_name = Column(String(160), default="")  # the Page / number at the time of the entry
    source = Column(JSON, default=dict)  # the ad / post / link the guest came from
    data = Column(JSON, default=dict)  # email, district, address, age, gender, profession, details, program, note
    extra = Column(JSON, default=list)  # fields added in the form: [{label, value}]
    task_id = Column(BigID, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)
    updated_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, nullable=True)

    contact = relationship("SocialContact")
    creator = relationship("User", foreign_keys=[created_by])
    updater = relationship("User", foreign_keys=[updated_by])


class SocialChannel(Base):
    """One Meta Page or WhatsApp phone-number configuration."""

    __tablename__ = "social_channels"
    __table_args__ = (
        UniqueConstraint("channel", "external_id", name="uq_social_channel_type_external"),
    )

    id = Column(String(32), primary_key=True, default=gen_id)
    channel = Column(String(20), nullable=False, index=True)  # messenger | whatsapp
    external_id = Column(String(120), nullable=True)  # Page ID / WhatsApp phone_number_id; NULL only for legacy Messenger setup
    display_name = Column(String(160), nullable=False, default="")
    access_token = Column(Text, nullable=False, default="")
    verify_token = Column(Text, nullable=False, default="")
    app_secret = Column(Text, nullable=False, default="")
    graph_version = Column(String(12), nullable=False, default="v21.0")
    active = Column(Boolean, nullable=False, default=True, index=True)
    legacy = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    contacts = relationship("SocialContact", back_populates="social_channel")


class SocialMessage(Base):
    __tablename__ = "social_messages"

    id = Column(BigID, primary_key=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    direction = Column(String, nullable=False)  # in | out
    sender = Column(String, nullable=False)  # customer | bot | agent
    body = Column(CompressedText, nullable=False, default="")
    provider_message_id = Column(String, unique=True, nullable=True)
    status = Column(String, default="received")  # received | sent | failed
    error = Column(Text, default="")
    # who wrote the message: "ai" (automatic) or "user" (a staff member); "customer" when inbound
    sent_by = Column(String(12), nullable=True, index=True)
    sender_user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)
    read_at = Column(DateTime, nullable=True)
    read_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # staff who first read it (guest messages)
    delivered_at = Column(DateTime, nullable=True)  # our message reached the guest's device (delivery receipt)
    guest_read_at = Column(DateTime, nullable=True)  # the guest saw our message (Messenger / Instagram / WhatsApp read receipt)
    edited_at = Column(DateTime, nullable=True)  # set when staff correct the stored text (the platform copy is untouched)
    source = Column(JSON, nullable=True)  # the ad / post / link this message was sent from (Meta "referral"), if any
    attachments = Column(JSON, nullable=True)  # [{type: image | video | audio | file, url, name}] (copies in /uploads)
    reaction = Column(String(16), nullable=True)  # our reaction to this (guest) message
    guest_reaction = Column(String(16), nullable=True)  # the guest's reaction to this (our) message
    reply_to_id = Column(BigID, nullable=True)  # the message this one answers (quoted above the bubble)
    forwarded = Column(Boolean, nullable=False, default=False)  # copied here from another conversation
    pinned_at = Column(DateTime, nullable=True)  # pinned to the top of this conversation
    pinned_by = Column(String, nullable=True)

    contact = relationship("SocialContact", back_populates="messages")
    sender_user = relationship("User", foreign_keys=[sender_user_id])
    reader = relationship("User", foreign_keys=[read_by])


class SocialChatSummary(Base):
    """What replaced a guest chat's old messages (chat_compact.py)."""

    __tablename__ = "social_chat_summaries"

    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    text = Column(Text, nullable=False)
    messages = Column(Integer, nullable=False, default=0)  # how many it replaced
    since = Column(DateTime, nullable=True)
    upto = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)

    contact = relationship("SocialContact", backref=backref("old_chat", uselist=False, cascade="all, delete-orphan"))


class SocialPostComment(Base):
    """A comment on a post of a connected Facebook Page or Instagram account (see social_comments.py).
    Staff reply / like / hide / delete it from Social Inbox → কমেন্ট. The comment id is the dedup key (Meta retries)."""

    __tablename__ = "social_post_comments"
    __table_args__ = (Index("ix_social_post_comments_post_status", "post_id", "status"),)

    id = Column(BigID, primary_key=True)
    channel_id = Column(String(32), ForeignKey("social_channels.id", ondelete="SET NULL"), nullable=True, index=True)
    platform = Column(String(16), nullable=False, default="facebook", index=True)  # facebook | instagram
    page_id = Column(String(64), nullable=False, default="")  # Page ID / Instagram account ID
    post_id = Column(String(160), nullable=False, index=True)
    comment_id = Column(String(160), nullable=False, unique=True)
    parent_id = Column(String(160), nullable=True)  # the post, or the comment this one answers
    from_id = Column(String(64), nullable=True)
    from_name = Column(String(160), default="")
    message = Column(Text, default="")
    post_text = Column(Text, default="")
    post_url = Column(Text, default="")  # Instagram permalink (Facebook links are built from the ids)
    source = Column(String(12), default="webhook")  # webhook | scan
    status = Column(String(16), nullable=False, default="new", index=True)  # new | replied | done | hidden | deleted
    liked = Column(Boolean, nullable=False, default=False)
    private_replied = Column(Boolean, nullable=False, default=False)
    reply_text = Column(Text, default="")
    reply_comment_id = Column(String(160), nullable=True)
    replied_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    replied_at = Column(DateTime, nullable=True)
    error = Column(Text, default="")
    received_at = Column(DateTime, default=bd_now, index=True)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)
    ai_checked_at = Column(DateTime, nullable=True, index=True)  # the AI comment agent looked at it (once)

    replier = relationship("User", foreign_keys=[replied_by])


class SocialPost(Base):
    """A post of a connected Facebook Page or Instagram account (Social Inbox → পোস্ট, see social_posts.py).

    A local copy that is refreshed from the Graph API, so many Pages' posts can be sorted, filtered and searched
    fast. Its comments are SocialPostComment rows with the same post_id (the "new" ones drive the post's priority)."""

    __tablename__ = "social_posts"
    __table_args__ = (Index("ix_social_posts_activity", "last_comment_at", "created_time"),)

    id = Column(BigID, primary_key=True)
    channel_id = Column(String(32), ForeignKey("social_channels.id", ondelete="SET NULL"), nullable=True, index=True)
    platform = Column(String(16), nullable=False, default="facebook", index=True)  # facebook | instagram
    page_id = Column(String(64), nullable=False, default="")
    post_id = Column(String(160), nullable=False, unique=True)
    message = Column(Text, default="")
    media_type = Column(String(24), default="")  # text | photo | video | album | link | reel | ...
    picture = Column(Text, default="")  # thumbnail / first image
    permalink = Column(Text, default="")
    video_url = Column(Text, nullable=True)  # the playable file of a video / reel (Meta's links expire; refreshed)
    created_time = Column(DateTime, nullable=True, index=True)
    reactions = Column(Integer, nullable=False, default=0)  # Facebook reactions / Instagram likes
    comments = Column(Integer, nullable=False, default=0)  # what the platform counts (incl. the Page's own)
    shares = Column(Integer, nullable=False, default=0)
    views = Column(Integer, nullable=True)  # impressions / views (None = the token may not read insights)
    reach = Column(Integer, nullable=True)  # unique people who saw it
    liked = Column(Boolean, nullable=False, default=False)  # the Page liked its own post from here
    last_comment_at = Column(DateTime, nullable=True)
    insights_at = Column(DateTime, nullable=True)
    synced_at = Column(DateTime, default=bd_now)
    removed = Column(Boolean, nullable=False, default=False, index=True)


class SocialPostReply(Base):
    """Who wrote what as the Page from this software: a comment on a post, a reply in a thread, or a Messenger
    message to a commenter. Meta shows these as written by the Page; this keeps the staff member behind each one
    (shown in the পোস্ট tab's comment tree)."""

    __tablename__ = "social_post_replies"

    id = Column(BigID, primary_key=True)
    post_id = Column(String(160), nullable=False, index=True)
    comment_id = Column(String(160), nullable=True, index=True)  # the new comment's Facebook / Instagram id
    parent_id = Column(String(160), nullable=True, index=True)  # the comment answered / messaged (None = the post)
    kind = Column(String(12), nullable=False, default="reply")  # comment | reply | message
    source = Column(String(8), nullable=False, default="staff")  # staff | ai (the AI comment agent)
    message = Column(Text, default="")
    user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=bd_now, index=True)

    user = relationship("User", foreign_keys=[user_id])


class ProgramWaiter(Base):
    """A guest waiting for a program that is not on the list yet (program_sheet.py): told when one that fits comes."""

    __tablename__ = "program_waitlist"

    id = Column(Integer, primary_key=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    district = Column(String(60), default="")
    keywords = Column(String(300), default="")
    date_from = Column(Date, nullable=True)
    date_to = Column(Date, nullable=True)
    note = Column(Text, default="")
    created_at = Column(DateTime, default=bd_now)
    notified_at = Column(DateTime, nullable=True, index=True)
    notified_program = Column(String(300), default="")
    sent_in_chat = Column(Boolean, nullable=False, default=False)


class AiEmbedding(Base):
    """The meaning-vector of one knowledge entry (kind "qa") or sheet row (kind "sheet"), for semantic search
    (social_semantic.py). Unit-length float32, packed; `content_hash` tells when the text changed."""

    __tablename__ = "ai_embeddings"
    __table_args__ = (UniqueConstraint("kind", "ref_id", "model", name="uq_ai_embeddings_ref_model"),)

    id = Column(BigID, primary_key=True)
    kind = Column(String(12), nullable=False)  # qa | sheet
    ref_id = Column(Integer, nullable=False)
    model = Column(String(120), nullable=False, index=True)
    content_hash = Column(String(64), nullable=False)
    dim = Column(Integer, nullable=False)
    vector = Column(LargeBinary, nullable=False)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


class SocialQA(Base):
    """One question/answer pair of the AI agent's knowledge base (Social Inbox -> AI)."""

    __tablename__ = "social_qa"

    id = Column(Integer, primary_key=True)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    keywords = Column(Text, default="")  # extra words / spellings that should also match
    category = Column(String(60), default="")
    enabled = Column(Boolean, nullable=False, default=True, index=True)
    hit_count = Column(Integer, default=0)
    # the uploaded file this entry was made from (deleted / rebuilt with it); empty for hand-written entries
    file_id = Column(Integer, ForeignKey("social_knowledge_files.id", ondelete="CASCADE"), nullable=True, index=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)
    # ── knowledge management (see knowledge.py): class, life cycle, validity, review, audit, index ──
    data_class = Column(String(10), nullable=False, default="static", server_default="static")  # static | slow
    status = Column(String(12), nullable=False, default="active", server_default="active", index=True)  # draft | pending | active | archived
    version = Column(Integer, nullable=False, default=1, server_default="1")
    valid_from = Column(DateTime, nullable=True)  # slow-changing data: used only inside this window
    valid_to = Column(DateTime, nullable=True)
    review_due = Column(Date, nullable=True)  # when a person must check it again
    reviewed_at = Column(DateTime, nullable=True)
    owner_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    tags = Column(JSON, nullable=True)
    pending_change = Column(JSON, nullable=True)  # an edit waiting for an approver (static data)
    deleted_at = Column(DateTime, nullable=True, index=True)  # soft delete (restorable)
    updated_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    index_status = Column(String(10), nullable=False, default="indexed", server_default="indexed")  # indexed | pending | failed
    index_error = Column(Text, default="")
    visibility = Column(String(10), nullable=False, default="public", server_default="public")  # public | internal (never told)


class KnowledgeVariable(Base):
    """A value that changes daily or more (seats left, today's offer, office open?) — read by its key, never by
    similarity, and never stated as fact once older than `fresh_hours`. Q&A answers use it as {{key}}."""

    __tablename__ = "knowledge_variables"

    id = Column(Integer, primary_key=True)
    key = Column(String(60), nullable=False, unique=True)
    label = Column(String(160), nullable=False, default="")
    value = Column(Text, nullable=False, default="")
    value_type = Column(String(10), nullable=False, default="text")  # text | number | money | date | bool
    unit = Column(String(30), default="")
    description = Column(Text, default="")
    fresh_hours = Column(Integer, nullable=False, default=24)  # older than this = stale, the AI will not use it
    # the same in minutes (form: minute / hour / day / month, 14 Dec 2026); empty = fresh_hours. Read via fresh_minutes_of
    fresh_minutes = Column(Integer, nullable=True)
    source = Column(String(20), nullable=False, default="manual")  # manual | event
    source_ref = Column(String(120), default="")  # e.g. "event:<id>:seats_left"
    version = Column(Integer, nullable=False, default=1)
    owner_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    value_updated_at = Column(DateTime, nullable=True)
    updated_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)
    deleted_at = Column(DateTime, nullable=True, index=True)
    visibility = Column(String(10), nullable=False, default="public", server_default="public")  # public | internal
    # validity window + the next value that takes over by itself on its date (Step 5 / 5b, 21 Dec 2026; migration 0114)
    valid_from = Column(DateTime, nullable=True)
    valid_to = Column(DateTime, nullable=True)
    next_value = Column(Text, nullable=True)
    next_value_from = Column(DateTime, nullable=True)


class KnowledgeChange(Base):
    """Audit log AND version history of the AI's knowledge: one row per create / update / delete / restore /
    import / rollback / approve, with the full record before and after (so any version can be restored)."""

    __tablename__ = "knowledge_changes"

    id = Column(BigID, primary_key=True)
    entity = Column(String(12), nullable=False)  # qa | variable | file
    entity_id = Column(Integer, nullable=False)
    version = Column(Integer, nullable=False, default=1)  # the record's version AFTER this change
    action = Column(String(12), nullable=False)  # create | update | delete | restore | import | rollback | approve | reject | review | propose
    before = Column(JSON, nullable=True)
    after = Column(JSON, nullable=True)
    reason = Column(Text, default="")
    source = Column(String(20), default="ui")  # ui | import | api | inbox-learn | file | system
    user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)

    __table_args__ = (Index("ix_knowledge_changes_entity", "entity", "entity_id"),)


class KnowledgeImport(Base):
    """A file being imported: its rows and the validation report, kept until the user confirms (or drops) it."""

    __tablename__ = "knowledge_imports"

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    filename = Column(String(255), default="")
    target = Column(String(12), nullable=False, default="qa")  # qa | variable
    rows = Column(JSON, nullable=False, default=list)
    report = Column(JSON, nullable=False, default=dict)
    status = Column(String(12), nullable=False, default="preview")  # preview | committed | discarded
    created_at = Column(DateTime, default=bd_now)


class KnowledgeSavedView(Base):
    """A person's saved search / filter on the knowledge pages."""

    __tablename__ = "knowledge_saved_views"

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    page = Column(String(20), nullable=False, default="items")
    name = Column(String(80), nullable=False)
    filters = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=bd_now)


class KnowledgeSheet(Base):
    """A table of structured knowledge (branches, fee list, schedule …): named columns with a type, rows of values —
    edited like a spreadsheet, versioned and audited (knowledge_changes entity "sheet" / "row"), read by the AI by
    column / text query (never guessed)."""

    __tablename__ = "knowledge_sheets"

    id = Column(Integer, primary_key=True)
    slug = Column(String(60), nullable=False, unique=True)  # the AI asks for a sheet by this name
    name = Column(String(160), nullable=False)
    description = Column(Text, default="")  # what the sheet holds — the AI reads this to pick the right sheet
    category = Column(String(60), default="")
    columns = Column(JSON, nullable=False, default=list)  # [{key, label, type, required, options}]
    enabled = Column(Boolean, nullable=False, default=True)  # the AI may use it
    review_days = Column(Integer, nullable=False, default=30)
    reviewed_at = Column(DateTime, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    owner_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)
    deleted_at = Column(DateTime, nullable=True)
    visibility = Column(String(10), nullable=False, default="public", server_default="public")  # public | internal


class KnowledgeSheetRow(Base):
    """One row of a knowledge sheet: {column key: value}."""

    __tablename__ = "knowledge_sheet_rows"

    id = Column(Integer, primary_key=True)
    sheet_id = Column(Integer, ForeignKey("knowledge_sheets.id", ondelete="CASCADE"), nullable=False, index=True)
    data = Column(JSON, nullable=False, default=dict)
    position = Column(Integer, nullable=False, default=0)
    version = Column(Integer, nullable=False, default=1)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)
    deleted_at = Column(DateTime, nullable=True, index=True)
    # validity window (Step 5, 21 Dec 2026; migration 0114): a new price = a new row (old one kept with its window)
    valid_from = Column(DateTime, nullable=True)
    valid_to = Column(DateTime, nullable=True)


class SocialKnowledgeFile(Base):
    """A file added to the AI's knowledge base (PDF, Word, Excel, PowerPoint, CSV, text, HTML, JSON). Its text is kept
    so staff can read / correct what the AI learned; the text is cut into social_qa entries (file_id) for retrieval."""

    __tablename__ = "social_knowledge_files"

    id = Column(Integer, primary_key=True)
    filename = Column(String(255), nullable=False)
    title = Column(String(200), nullable=False, default="")
    category = Column(String(60), default="")
    content_type = Column(String(120), default="")
    size_bytes = Column(Integer, default=0)
    kind = Column(String(12), default="document")  # qa (question / answer pairs) | document (cut into passages)
    text = Column(Text, nullable=False, default="")
    entry_count = Column(Integer, default=0)
    enabled = Column(Boolean, nullable=False, default=True)
    note = Column(Text, default="")  # what the reader noticed (e.g. a scanned PDF without text)
    deleted_at = Column(DateTime, nullable=True)  # soft delete (restorable, with its entries)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


class SocialAiLog(Base):
    """What the AI agent did for one inbound message - for debugging."""

    __tablename__ = "social_ai_logs"

    id = Column(BigID, primary_key=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    inbound_message_id = Column(BigID, nullable=True)
    reply_message_id = Column(BigID, nullable=True)
    mode = Column(String(20), default="")  # rag | general | workflow | fallback | handoff | error
    guest_text = Column(Text, default="")
    reply = Column(Text, default="")
    qa_ids = Column(JSON, default=list)  # Q&A entries handed to the model
    qa_scores = Column(JSON, default=dict)
    used_qa_ids = Column(JSON, default=list)  # the ones the model says it used
    sources = Column(JSON, nullable=True)  # [{type, id, version, score, title, fresh}] incl. variables and their values
    workflow_step = Column(String(60), default="")
    failed_attempts = Column(Integer, default=0)
    bypassed = Column(Boolean, default=False)
    violations = Column(JSON, default=list)  # restriction rules the first draft broke
    regenerated = Column(Boolean, default=False)
    handoff = Column(Boolean, default=False)
    model = Column(String(120), default="")
    latency_ms = Column(Integer, default=0)
    error = Column(Text, default="")
    created_at = Column(DateTime, default=bd_now, index=True)
    # tokens of the AI calls for this reply: {calls, input, output, cache_read, cache_write} (llm_usage.py); NULL = no call
    usage = Column(JSON, nullable=True)
    feedback = Column(String(10), nullable=True)  # good | bad — a staff member's verdict on this reply
    feedback_by = Column(String, nullable=True)
    # উত্তর যাচাই (ai_review.py, migration 0109): why a reply failed (first failure only) + the reviewer's note
    review_category = Column(String(30), nullable=True)
    review_note = Column(Text, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)


class ApiKey(Base):
    """Partner access key for the public partner API and the MCP endpoint.
    Only a SHA-256 hash is stored; the plain key is shown once on creation."""

    __tablename__ = "api_keys"

    id = Column(String, primary_key=True, default=gen_id)
    name = Column(String, nullable=False)
    partner = Column(String, default="")
    key_prefix = Column(String, nullable=False, index=True)
    key_hash = Column(String, nullable=False, unique=True)
    scopes = Column(JSON, default=list)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    expires_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    request_count = Column(Integer, default=0)
    # what an outside AI agent with this key may do in the AI section (ai_section_api.py): {target: {ops, ids}}
    ai_access = Column(JSON, nullable=True)


class StatsCache(Base):
    """Shared (all workers / servers) cache of heavy aggregates — see
    app/stats_cache.py. Value is JSON; refreshed in the background."""

    __tablename__ = "stats_cache"

    key = Column(String(200), primary_key=True)
    value = Column(Text, nullable=False, default="null")
    computed_at = Column(DateTime, nullable=False, default=bd_now)


class AiModelUsage(Base):
    """AI model calls per hour, person, provider, model and work (ai_usage.py; user, 20 Dec 2026). Counts only."""

    __tablename__ = "ai_model_usage"

    id = Column(Integer, primary_key=True)
    k = Column(String(255), nullable=False, unique=True)  # hour|user|provider|model|task
    hour = Column(String(13), nullable=False, index=True)  # YYYY-MM-DDTHH (Dhaka)
    user_id = Column(String(40), nullable=False, default="", index=True)  # "" = system (guest reply / job)
    provider = Column(String(30), nullable=False, default="")
    model = Column(String(120), nullable=False, default="")
    feature = Column(String(16), nullable=False, default="")
    task = Column(String(20), nullable=False, default="")
    calls = Column(Integer, nullable=False, default=0)
    failed = Column(Integer, nullable=False, default=0)
    input_tokens = Column(BigInteger, nullable=False, default=0)
    output_tokens = Column(BigInteger, nullable=False, default=0)
    cache_read = Column(BigInteger, nullable=False, default=0)
    cache_write = Column(BigInteger, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=True, default=bd_now)


class FeatureCpuUsage(Base):
    """Cumulative measured API-process CPU time, grouped by product feature."""

    __tablename__ = "feature_cpu_usage"

    feature = Column(String(40), primary_key=True)
    cpu_seconds = Column(Float, nullable=False, default=0)
    request_count = Column(BigInteger, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=bd_now, onupdate=bd_now)



# ───────────────────────── Agentic workflows (app/workflows/) ─────────────────────────
class WorkflowTemplate(Base):
    """A reusable task recipe (Step DSL). Prebuilt ones are seeded from
    app/workflows/templates.py; AI-generated ones start disabled."""
    __tablename__ = "workflow_templates"
    id = Column(BigID, primary_key=True)
    key = Column(String(120), unique=True, nullable=False)
    name = Column(String, nullable=False)
    description = Column(String, default="")
    trigger_keywords = Column(JSON, default=list)
    params_schema = Column(JSON, default=dict)
    steps = Column(JSON, nullable=False)
    tier = Column(Integer, nullable=False, default=2)
    source = Column(String, nullable=False, default="prebuilt")  # prebuilt / ai_generated / user_created
    requires_approval = Column(Boolean, nullable=False, default=True)
    enabled = Column(Boolean, nullable=False, default=True)
    version = Column(Integer, nullable=False, default=1)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))


class WorkflowRun(Base):
    """One execution of a template. `context` holds small step outputs only
    (never secrets, never big lists — recipients live in workflow_run_recipients)."""
    __tablename__ = "workflow_runs"
    id = Column(BigID, primary_key=True)
    template_id = Column(BigID, ForeignKey("workflow_templates.id", ondelete="CASCADE"), nullable=False, index=True)
    template_version = Column(Integer, nullable=False, default=1)
    requested_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String, nullable=False, default="planning", index=True)
    # planning / awaiting_input / awaiting_approval / queued / running / completed / failed / cancelled / rejected
    params = Column(JSON, default=dict)
    context = Column(JSON, default=dict)
    step_index = Column(Integer, nullable=False, default=0)
    claimed_by = Column(String, default="")
    heartbeat_at = Column(DateTime, nullable=True)
    error = Column(String, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    finished_at = Column(DateTime, nullable=True)


class WorkflowRunRecipient(Base):
    """Frozen recipient snapshot (taken before approval) + per-recipient send status.
    UNIQUE(run_id, address) makes every send idempotent across crashes / workers."""
    __tablename__ = "workflow_run_recipients"
    id = Column(BigID, primary_key=True)
    run_id = Column(BigID, ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(String, nullable=True)
    address = Column(String, nullable=False)
    name = Column(String, default="")
    merge = Column(JSON, default=dict)  # placeholder values for this recipient
    status = Column(String, nullable=False, default="queued")  # queued / sent / failed / skipped
    attempts = Column(Integer, nullable=False, default=0)
    detail = Column(String, default="")
    sent_at = Column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint("run_id", "address", name="uq_run_recipient"),)


class GuestRequest(Base):
    """Something a guest asked the foundation to DO, made in chat by the AI agent or by staff: an appointment, a
    service request, a complaint (a ticket with category + priority), a donation inquiry (amount + purpose only —
    never card / bank / wallet details), feedback (rating) or a call-back."""

    __tablename__ = "guest_requests"

    id = Column(BigID, primary_key=True)
    ref_no = Column(String(24), nullable=False, unique=True)
    kind = Column(String(20), nullable=False, index=True)
    guest_id = Column(Integer, ForeignKey("social_guests.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="SET NULL"), nullable=True, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    branch = Column(String(80), nullable=True)
    category = Column(String(40), nullable=True)
    priority = Column(String(10), nullable=False, default="normal", server_default="normal")
    status = Column(String(12), nullable=False, default="open", server_default="open", index=True)
    subject = Column(String(200), nullable=False, default="", server_default="")
    details = Column(Text, nullable=False, default="", server_default="")
    data = Column(JSON, nullable=True)
    name = Column(String(120), nullable=False, default="", server_default="")
    phone = Column(String(30), nullable=False, default="", server_default="", index=True)
    handed_over = Column(Boolean, nullable=False, default=False, server_default=sa_false())
    assigned_to = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_via = Column(String(10), nullable=False, default="ai", server_default="ai")
    idempotency_key = Column(String(80), nullable=True, unique=True)
    created_at = Column(DateTime, default=bd_now, index=True)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)
    closed_at = Column(DateTime, nullable=True)


class AiPendingAction(Base):
    """A write the AI agent proposed and the guest has not confirmed yet ("হ্যাঁ" saves it, "না" drops it)."""

    __tablename__ = "ai_pending_actions"
    __table_args__ = (Index("ix_ai_pending_actions_contact_status", "contact_id", "status"),)

    id = Column(BigID, primary_key=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False)
    tool = Column(String(40), nullable=False)
    payload = Column(JSON, nullable=True)
    idempotency_key = Column(String(80), nullable=False, unique=True)
    status = Column(String(12), nullable=False, default="awaiting", server_default="awaiting")
    result_ref = Column(String(60), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    expires_at = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)


class AiWriteAudit(Base):
    """Every write the AI agent attempted, with its outcome (ok | duplicate | rejected | denied | needs_input)."""

    __tablename__ = "ai_write_audit"
    __table_args__ = (Index("ix_ai_write_audit_contact", "contact_id", "created_at"),
                      Index("ix_ai_write_audit_target", "target_table", "target_id"))

    id = Column(BigID, primary_key=True)
    contact_id = Column(Integer, nullable=True)
    guest_id = Column(Integer, nullable=True)
    tool = Column(String(40), nullable=False)
    target_table = Column(String(40), nullable=False)
    target_id = Column(String(40), nullable=True)
    action = Column(String(12), nullable=False)
    outcome = Column(String(12), nullable=False)
    reason = Column(Text, nullable=True)
    before = Column(JSON, nullable=True)
    after = Column(JSON, nullable=True)
    idempotency_key = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=bd_now)


class AgentAction(Base):
    """Approval queue: anything with an outside effect waits here until a
    reviewer approves the frozen payload (payload_hash)."""
    __tablename__ = "agent_actions"
    id = Column(BigID, primary_key=True)
    run_id = Column(BigID, ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=True, index=True)
    action_type = Column(String, nullable=False)
    tier = Column(Integer, nullable=False, default=2)
    summary = Column(String, nullable=False, default="")
    payload = Column(JSON, nullable=False, default=dict)
    recipient_count = Column(Integer, nullable=False, default=0)
    payload_hash = Column(String(64), nullable=False, default="")
    status = Column(String, nullable=False, default="pending", index=True)
    # pending / approved / rejected / executed / failed / expired
    requested_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_note = Column(String, default="")
    auto_approved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(BD_TZ))
    reviewed_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)


class AiLesson(Base):
    """Something the team taught the AI agent (AI এজেন্ট → AI-কে শেখান): "when a guest says / asks THIS, do THAT".
    A lesson with a ready reply is used as the answer itself; one with only an instruction steers how the agent
    answers. Soft-deleted, never erased."""

    __tablename__ = "ai_lessons"

    id = Column(Integer, primary_key=True)
    situation = Column(Text, nullable=False)  # the guest's words / the kind of message this is about
    instruction = Column(Text, nullable=False, default="")  # what the agent should do
    reply = Column(Text, nullable=False, default="")  # the right answer, word for word (optional)
    wrong_reply = Column(Text, nullable=False, default="")  # what the agent said before (when taught from a mistake)
    scope = Column(String(10), nullable=False, default="inbox")  # inbox | comment | all
    enabled = Column(Boolean, nullable=False, default=True)
    hit_count = Column(Integer, nullable=False, default=0)
    source_log_id = Column(BigID, nullable=True)  # the AI log row it was taught from
    # lesson = "when the guest says X, do / say Y";  skill = a named PROCEDURE (steps to follow over several messages);
    # memory = what the agent picked up by itself (how a staff member answered a question)
    kind = Column(String(10), nullable=False, default="lesson", server_default="lesson")
    title = Column(String(200), nullable=False, default="", server_default="")
    steps = Column(Text, nullable=False, default="", server_default="")  # a skill's steps, one per line
    source = Column(String(20), nullable=False, default="manual", server_default="manual")  # manual | staff_reply | log | unanswered
    # pending = picked up automatically, not yet checked by a person: guidance for the model only, never sent as is
    status = Column(String(10), nullable=False, default="active", server_default="active")
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)
    deleted_at = Column(DateTime, nullable=True, index=True)
    # validity window (Step 5, 21 Dec 2026; migration 0114): empty = always; outside it the guest AI does not use it
    valid_from = Column(DateTime, nullable=True)
    valid_to = Column(DateTime, nullable=True)


class AiUnanswered(Base):
    """A guest question the AI agent could not answer — one row per question (asked again = count + 1). When a
    person adds the answer it becomes a knowledge entry (qa_id) and the row is closed."""

    __tablename__ = "ai_unanswered"

    id = Column(Integer, primary_key=True)
    question = Column(Text, nullable=False)
    norm = Column(String(300), nullable=False, unique=True)  # the question without punctuation / case, to count repeats
    count = Column(Integer, nullable=False, default=1)
    status = Column(String(10), nullable=False, default="open", index=True)  # open | answered | ignored
    reason = Column(String(40), nullable=False, default="")  # no_match | model_no_data | weak_match | …
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="SET NULL"), nullable=True)  # who asked last
    channel = Column(String(20), nullable=False, default="")
    agent_reply = Column(Text, nullable=False, default="")  # what the agent told the guest instead
    qa_id = Column(Integer, ForeignKey("social_qa.id", ondelete="SET NULL"), nullable=True)  # the answer that closed it
    lesson_id = Column(Integer, nullable=True)  # ... or the skill / lesson that closed it
    answered_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    answered_at = Column(DateTime, nullable=True)
    first_at = Column(DateTime, default=bd_now)
    last_at = Column(DateTime, default=bd_now, index=True)


# ── Hermes agent (ai-agent/, hermes_agent.py) — migration 20261216_0086 ──
class HermesModeChange(Base):
    """Every switch of the guest-reply mode (legacy | draft | auto): who, when, from → to, why."""
    __tablename__ = "hermes_mode_changes"

    id = Column(Integer, primary_key=True)
    old_mode = Column(String(10), nullable=False, default="")
    new_mode = Column(String(10), nullable=False)
    reason = Column(Text, nullable=False, default="")
    emergency = Column(Boolean, nullable=False, default=False)
    changed_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)


class HermesRun(Base):
    """One Hermes answer: a draft for staff, an automatic reply (sent / fell back), an eval or analysis question."""
    __tablename__ = "hermes_runs"

    id = Column(BigID, primary_key=True)
    kind = Column(String(10), nullable=False)  # draft | auto | eval | analysis | report
    status = Column(String(12), nullable=False)  # draft | sent | fallback | dropped | error | ok
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="SET NULL"), nullable=True, index=True)
    inbound_message_id = Column(BigID, nullable=True)
    question = Column(Text, nullable=False, default="")
    reply = Column(Text, nullable=False, default="")
    error = Column(Text, nullable=False, default="")
    latency_ms = Column(Integer, nullable=False, default=0)
    feedback = Column(String(4), nullable=True)  # good | bad
    feedback_note = Column(Text, nullable=False, default="")
    feedback_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    asked_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)


class HermesToolCall(Base):
    """Every tool call the Hermes agent made through the MCP server: who for, what, result, time."""
    __tablename__ = "hermes_tool_calls"

    id = Column(BigID, primary_key=True)
    tool = Column(String(40), nullable=False)
    actor = Column(String(60), nullable=False, default="")  # guest:<contact id> | staff:<user id> | none
    args = Column(JSON, nullable=True)
    status = Column(String(10), nullable=False)  # ok | refused | error
    detail = Column(Text, nullable=False, default="")
    rows = Column(Integer, nullable=False, default=0)
    ms = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=bd_now, index=True)


class HermesUsageDaily(Base):
    """Model calls Hermes made through the main app's key (the LLM proxy), per BD day."""
    __tablename__ = "hermes_usage_daily"

    id = Column(Integer, primary_key=True)
    day = Column(String(10), nullable=False, unique=True)
    calls = Column(Integer, nullable=False, default=0)
    failed = Column(Integer, nullable=False, default=0)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    models = Column(JSON, nullable=True)  # {model: calls}


class HermesToolChange(Base):
    """Every on / off of a Hermes tool (AI এজেন্ট → Hermes এজেন্ট → টুল): who, when, harmful or not."""
    __tablename__ = "hermes_tool_changes"

    id = Column(Integer, primary_key=True)
    tool = Column(String(60), nullable=False)
    enabled = Column(Boolean, nullable=False)
    harmful = Column(Boolean, nullable=False, default=False)
    changed_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=bd_now, index=True)


class HermesReport(Base):
    """The daily report of one day — sent once (the date is the idempotency key)."""
    __tablename__ = "hermes_reports"

    id = Column(Integer, primary_key=True)
    day = Column(String(10), nullable=False, unique=True)
    status = Column(String(10), nullable=False)  # sent | failed
    recipients = Column(JSON, nullable=True)
    body = Column(Text, nullable=False, default="")
    error = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=bd_now)


# ── Social Inbox → জানানোর তালিকা (notify_lists.py) — migration 20261218_0088 ──
class NotifyTopic(Base):
    """One topic guests asked to be told about later (one list per topic). Made by the AI or by staff."""
    __tablename__ = "notify_topics"

    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    keywords = Column(String(400), nullable=False, default="")  # the words that say what the topic is about
    status = Column(String(12), nullable=False, default="open", index=True)  # open | update | done
    auto_share = Column(Boolean, nullable=False, default=True)  # the AI may send the update itself (if the main switch is on)
    update_text = Column(Text, nullable=False, default="")  # the news to give the guests (found by the AI or written by staff)
    update_source = Column(JSON, nullable=True)  # {kind: qa | sheet | staff, id, label}
    update_at = Column(DateTime, nullable=True)
    checked_at = Column(DateTime, nullable=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # NULL = the AI
    created_at = Column(DateTime, default=bd_now, index=True)
    closed_at = Column(DateTime, nullable=True)


class NotifyRequest(Base):
    """One guest on one topic's list: waiting → notified (sent in the chat) → done (staff pressed সম্পন্ন)."""
    __tablename__ = "notify_requests"

    id = Column(Integer, primary_key=True)
    topic_id = Column(Integer, ForeignKey("notify_topics.id", ondelete="CASCADE"), nullable=False, index=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    question = Column(Text, nullable=False, default="")
    status = Column(String(12), nullable=False, default="waiting", index=True)  # waiting | notified | done | cancelled
    added_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # NULL = the AI
    sent_text = Column(Text, nullable=False, default="")
    sent_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # NULL = the AI
    error = Column(String(300), nullable=False, default="")  # why the last send did not go (24-hour window …)
    created_at = Column(DateTime, default=bd_now)
    notified_at = Column(DateTime, nullable=True)
    done_at = Column(DateTime, nullable=True)
    done_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)



class SocialOptin(Base):
    """A guest's own permission to be told news in this conversation (app/social_optin.py, migration 0090).
    asked → active (yes; until expires_at) | declined (no, after the reason was explained) | stopped ("বন্ধ")
    | expired (the time ran out; asked again)."""
    __tablename__ = "social_optins"
    __table_args__ = (UniqueConstraint("contact_id", name="uq_social_optin_contact"),)

    id = Column(BigID, primary_key=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(12), nullable=False, default="asked", index=True)
    asks = Column(Integer, nullable=False, default=0)  # asks since the last answer
    asked_at = Column(DateTime, nullable=True)
    answered_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    explained = Column(Boolean, nullable=False, default=False)  # the reason was already told after a "no" / "কেন"
    last_answer = Column(String(200), nullable=False, default="")
    created_at = Column(DateTime, default=bd_now)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


class DailyReportDraft(Base):
    """The report form as the person left it (saved while typing) — used by the 12:00am auto-submit."""
    __tablename__ = "daily_report_drafts"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_daily_report_draft_user_day"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    day = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    group_id = Column(String, nullable=True)
    data = Column(JSON, nullable=True)  # the form's payload (same shape as POST /api/reports) + extra.__auto
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


class DailyTaskActivity(Base):
    """Per-user daily task/call totals used to prefill the report form."""
    __tablename__ = "daily_task_activity"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_daily_task_activity_user_day"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    day = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD, Dhaka time
    data = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime, default=bd_now, onupdate=bd_now)


# ── দৈনিক পরিবর্তন (app/activity_journal.py, migration 20261222_0091) ──
# Layer 1: every change people / the system make, one row each (no values, no phone numbers — only what / who / which
# fields). Layer 2: one summary per finished day, kept for ever. Layer 3: events older than the keep time move to the
# archive table (never deleted).
class _ActivityEventColumns:
    id = Column(BigID, primary_key=True)
    at = Column(DateTime, nullable=False, default=bd_now)
    day = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD, Dhaka time
    kind = Column(String(30), nullable=False)  # task | guest | lead | setting | release …
    action = Column(String(10), nullable=False)  # create | update | delete
    entity_id = Column(String(64), nullable=False, default="")
    label = Column(String(200), nullable=False, default="")  # a name only for non-guest things (program, group, setting key)
    fields = Column(JSON, nullable=True)  # changed field names (update), never their values
    group_id = Column(String(64), nullable=True, index=True)  # NULL = global
    actor_id = Column(String(64), nullable=True, index=True)  # NULL = the system / AI
    actor_name = Column(String(120), nullable=False, default="")


class ActivityEvent(_ActivityEventColumns, Base):
    __tablename__ = "activity_events"


class ActivityEventArchive(_ActivityEventColumns, Base):
    __tablename__ = "activity_events_archive"


class DailyDigest(Base):
    """One finished day's summary (counts per group, the foundation's numbers, software updates). Never changed."""
    __tablename__ = "daily_digests"

    id = Column(Integer, primary_key=True)
    day = Column(String(10), nullable=False, unique=True)
    data = Column(JSON, nullable=False)
    events = Column(Integer, nullable=False, default=0)
    built_at = Column(DateTime, default=bd_now)


class AppRelease(Base):
    """A new software version seen at start-up (the app's code fingerprint changed): which files changed."""
    __tablename__ = "app_releases"

    id = Column(Integer, primary_key=True)
    fingerprint = Column(String(40), nullable=False, unique=True)
    migration = Column(String(60), nullable=False, default="")
    files = Column(JSON, nullable=True)  # {path: short hash} of this version
    changed = Column(JSON, nullable=True)  # {"added": [...], "changed": [...], "removed": [...]} against the previous one
    at = Column(DateTime, nullable=False, default=bd_now, index=True)
    environment = Column(String(20), nullable=False, default="production", server_default="production", index=True)  # host (production) vs a test / dev run; the change-history report shows production only


class ProgramFeedback(Base):
    """বিশ্লেষণ → মতামত (NPS): one personal feedback link per registration (app/insights.py). The guest opens
    /feedback/<token>, gives 0–10 + a comment once. Nothing is sent automatically: staff share the links."""
    __tablename__ = "program_feedback"

    id = Column(BigID, primary_key=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    registration_id = Column(BigID, ForeignKey("registrations.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_id = Column(String, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    token = Column(String(40), nullable=False, unique=True)
    score = Column(Integer, nullable=True)
    comment = Column(Text, nullable=False, default="", server_default="")
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=bd_now)
    submitted_at = Column(DateTime, nullable=True)


class InsightView(Base):
    """বিশ্লেষণ: a person's saved filter (name + config) or their overview card choice (is_dashboard)."""
    __tablename__ = "insight_views"

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(80), nullable=False, default="")
    config = Column(JSON, nullable=False, default=dict)
    is_dashboard = Column(Boolean, nullable=False, default=False, server_default=sa_false())
    created_at = Column(DateTime, nullable=False, default=bd_now)
    updated_at = Column(DateTime, nullable=False, default=bd_now)


class SocialLabel(Base):
    """Social Inbox → পেজ টুলস → লেবেল: a team-wide label for conversations ("প্রোগ্রাম আগ্রহী", "পরে কল") — migration 0106."""
    __tablename__ = "social_labels"

    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False, unique=True)
    color = Column(String(16), nullable=False, default="blue", server_default="blue")
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=bd_now)


class SocialContactLabel(Base):
    """One label on one conversation (social_labels.py)."""
    __tablename__ = "social_contact_labels"
    __table_args__ = (UniqueConstraint("contact_id", "label_id", name="uq_social_contact_label"),)

    id = Column(Integer, primary_key=True)
    contact_id = Column(Integer, ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    label_id = Column(Integer, ForeignKey("social_labels.id", ondelete="CASCADE"), nullable=False, index=True)
    added_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    added_at = Column(DateTime, nullable=False, default=bd_now)


class SocialPageStat(Base):
    """Social Inbox → পেজ ইনসাইট: one day's numbers of one Page / Instagram account (social_page_insights.py).
    None = Meta did not give that number (permission / metric not available)."""
    __tablename__ = "social_page_stats"
    __table_args__ = (UniqueConstraint("channel_id", "day", name="uq_social_page_stat_day"),)

    id = Column(Integer, primary_key=True)
    channel_id = Column(String(32), ForeignKey("social_channels.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = Column(String(16), nullable=False, default="facebook")
    day = Column(Date, nullable=False, index=True)
    followers = Column(Integer, nullable=True)  # snapshot taken that day
    reach = Column(Integer, nullable=True)
    views = Column(Integer, nullable=True)
    engagement = Column(Integer, nullable=True)
    new_follows = Column(Integer, nullable=True)
    unfollows = Column(Integer, nullable=True)
    extra = Column(JSON, nullable=True)  # {"demographics": {...}} on the latest day
    fetched_at = Column(DateTime, nullable=False, default=bd_now)


class SocialPageReview(Base):
    """Social Inbox → রিভিউ: a Facebook Page recommendation / review (social_reviews.py)."""
    __tablename__ = "social_page_reviews"

    id = Column(Integer, primary_key=True)
    channel_id = Column(String(32), ForeignKey("social_channels.id", ondelete="CASCADE"), nullable=False, index=True)
    review_key = Column(String(200), nullable=False, unique=True)  # the review's story id (or reviewer + time)
    story_id = Column(String(120), nullable=True)  # where a reply goes (POST {story_id}/comments)
    reviewer_id = Column(String(64), nullable=True)
    reviewer_name = Column(String(160), nullable=False, default="")
    recommendation = Column(String(16), nullable=False, default="")  # positive | negative | ""
    rating = Column(Integer, nullable=True)  # old star ratings
    text = Column(Text, nullable=False, default="")
    created_time = Column(DateTime, nullable=True, index=True)
    reply_text = Column(Text, nullable=True)
    replied_at = Column(DateTime, nullable=True)
    replied_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    fetched_at = Column(DateTime, nullable=False, default=bd_now)

# Secret settings are encrypted at rest when VAULT_MASTER_KEY is set (app/vault.py).
import sys as _sys  # noqa: E402
from . import vault as _vault  # noqa: E402

_vault.install(_sys.modules[__name__])
