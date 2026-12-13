"""SQLAlchemy ORM models. All timestamps are epoch milliseconds (BigInteger)."""
from typing import Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class SosMessage(Base):
    __tablename__ = "sos_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    type: Mapped[str] = mapped_column(String(10), default="SOS")
    ref_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    origin_device_id: Mapped[str] = mapped_column(String(128))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    accuracy_m: Mapped[float] = mapped_column(Float)
    urgency: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    needs: Mapped[list[str]] = mapped_column(JSON, default=list)
    people_count: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    hop_count: Mapped[int] = mapped_column(Integer, default=0)
    max_hops: Mapped[int] = mapped_column(Integer, default=10)
    relay_path: Mapped[list[str]] = mapped_column(JSON, default=list)
    signature: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    public_key: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)

    # server-side fields
    signature_status: Mapped[str] = mapped_column(String(16), default="unsigned")
    incident_id: Mapped[Optional[int]] = mapped_column(ForeignKey("incidents.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open")
    first_received_at: Mapped[int] = mapped_column(BigInteger)
    first_gateway_device_id: Mapped[str] = mapped_column(String(128))
    sighting_count: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[int] = mapped_column(BigInteger)

    sightings: Mapped[list["Sighting"]] = relationship(
        back_populates="sos", order_by="Sighting.received_at", cascade="all, delete-orphan"
    )
    acks: Mapped[list["Ack"]] = relationship(
        back_populates="sos", order_by="Ack.created_at", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_sos_status", "status"),
        Index("ix_sos_urgency_created", "urgency", "created_at"),
        Index("ix_sos_first_received", "first_received_at"),
        Index("ix_sos_updated", "updated_at"),
        Index("ix_sos_incident", "incident_id"),
    )


class Sighting(Base):
    """One distinct arrival of a message at the server (gateway + relay path)."""

    __tablename__ = "sightings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sos_id: Mapped[str] = mapped_column(ForeignKey("sos_messages.id", ondelete="CASCADE"))
    gateway_device_id: Mapped[str] = mapped_column(String(128))
    hop_count: Mapped[int] = mapped_column(Integer)
    relay_path: Mapped[list[str]] = mapped_column(JSON, default=list)
    path_key: Mapped[str] = mapped_column(String(40))
    received_at: Mapped[int] = mapped_column(BigInteger)

    sos: Mapped[SosMessage] = relationship(back_populates="sightings")

    __table_args__ = (
        UniqueConstraint("sos_id", "gateway_device_id", "path_key", name="uq_sighting_route"),
    )


class Ack(Base):
    __tablename__ = "acks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ack_for: Mapped[str] = mapped_column(ForeignKey("sos_messages.id", ondelete="CASCADE"))
    responder: Mapped[str] = mapped_column(String(128))
    message: Mapped[str] = mapped_column(String(140))
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    signature: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)  # server-signed

    sos: Mapped[SosMessage] = relationship(back_populates="acks")

    __table_args__ = (Index("ix_ack_created", "created_at"),)


class Incident(Base):
    """Several SOS reports about the same place and time (e.g. one collapsed building)."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lat: Mapped[float] = mapped_column(Float)  # running centroid of member reports
    lng: Mapped[float] = mapped_column(Float)
    report_count: Mapped[int] = mapped_column(Integer, default=1)
    first_report_at: Mapped[int] = mapped_column(BigInteger)  # min member created_at
    last_report_at: Mapped[int] = mapped_column(BigInteger)   # max member created_at
    created_at: Mapped[int] = mapped_column(BigInteger)

    __table_args__ = (Index("ix_incident_last", "last_report_at"),)


class Device(Base):
    """First public key seen for each origin device (trust on first use)."""

    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    public_key: Mapped[str] = mapped_column(String(1024))
    first_seen_at: Mapped[int] = mapped_column(BigInteger)


class Operator(Base):
    """A control-room account. Roles: admin > dispatcher > viewer (see app/auth.py)."""

    __tablename__ = "operators"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)  # stored lower-case
    display_name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))
    password_hash: Mapped[str] = mapped_column(String(256))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Bumped on password change / disable: every token issued before stops working.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[int] = mapped_column(BigInteger)
    last_login_at: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)


class AuditEntry(Base):
    """Who did what, when. Append-only: nothing in the app edits or deletes these rows."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[int] = mapped_column(BigInteger)
    actor: Mapped[str] = mapped_column(String(64))         # username ("" for a failed login with no account)
    actor_name: Mapped[str] = mapped_column(String(128))
    actor_role: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(40))        # e.g. sos.ack, incident.status, operator.create
    target_type: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # sos | incident | operator | demo
    target_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)

    __table_args__ = (
        Index("ix_audit_at", "at"),
        Index("ix_audit_target", "target_type", "target_id"),
    )


class Team(Base):
    """A rescue unit the control room can send: a boat crew, medics, a search team...
    Never deleted (assignments and the activity log point at it); set inactive when off duty."""

    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # BOAT | MEDICAL | SEARCH | FIRE | SUPPLIES | OTHER
    contact: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # radio channel / phone
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[int] = mapped_column(BigInteger)


class Assignment(Base):
    """The team currently sent to an SOS (one row per assigned report). Earlier assignments
    are in the activity log. A separate table, so existing databases need no migration."""

    __tablename__ = "assignments"

    sos_id: Mapped[str] = mapped_column(ForeignKey("sos_messages.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    assigned_at: Mapped[int] = mapped_column(BigInteger)
    assigned_by: Mapped[str] = mapped_column(String(64))  # operator username

    __table_args__ = (Index("ix_assignment_team", "team_id"),)
