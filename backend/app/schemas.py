"""Pydantic v2 schemas: the wire contract (see docs/API_CONTRACT.md)."""
from enum import Enum
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MsgType(str, Enum):
    SOS = "SOS"
    STATUS = "STATUS"


class Need(str, Enum):
    MEDICAL = "MEDICAL"
    TRAPPED = "TRAPPED"
    FOOD_WATER = "FOOD_WATER"
    EVACUATION = "EVACUATION"
    SHELTER = "SHELTER"
    OTHER = "OTHER"


class Status(str, Enum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    DISPATCHED = "dispatched"
    RESOLVED = "resolved"


STATUS_ORDER: dict[Status, int] = {
    Status.OPEN: 0,
    Status.ACKNOWLEDGED: 1,
    Status.DISPATCHED: 2,
    Status.RESOLVED: 3,
}


# ---------- inbound mesh message ----------

class MeshMessageIn(BaseModel):
    """A message as produced on the origin phone and relayed through the mesh."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    type: MsgType
    ref_id: Optional[UUID] = None
    origin_device_id: str = Field(min_length=1, max_length=128)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0)
    urgency: Optional[int] = Field(default=None, ge=0, le=2)
    needs: list[Need] = Field(default_factory=list)
    people_count: int = Field(default=1, ge=1)
    note: Optional[str] = Field(default=None, max_length=200)
    created_at: int = Field(gt=0)
    expires_at: int = Field(gt=0)
    hop_count: int = Field(default=0, ge=0)
    max_hops: int = Field(default=10, ge=0)
    relay_path: list[str] = Field(default_factory=list)
    signature: Optional[str] = Field(default=None, max_length=1024)
    public_key: Optional[str] = Field(default=None, max_length=1024)

    @field_validator("needs")
    @classmethod
    def _dedupe_needs(cls, v: list[Need]) -> list[Need]:
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _check(self) -> "MeshMessageIn":
        if self.type == MsgType.SOS:
            if self.urgency is None:
                raise ValueError("urgency is required for SOS")
            if not self.needs:
                raise ValueError("needs must contain at least one item for SOS")
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be after created_at")
        if self.hop_count > self.max_hops:
            raise ValueError("hop_count exceeds max_hops")
        return self


class SyncRequest(BaseModel):
    gateway_device_id: str = Field(min_length=1, max_length=128)
    last_ack_sync: Optional[int] = Field(default=None, ge=0)
    # Raw dicts: each one is validated individually so one bad message can't fail the batch.
    messages: list[Any] = Field(default_factory=list)


# ---------- outbound ----------

class AckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: Literal["ACK"] = "ACK"
    ack_for: str
    responder: str
    message: str
    created_at: int
    expires_at: int
    signature: Optional[str] = None  # ECDSA P-256 by the server; verify with GET /server-key


class RejectedItem(BaseModel):
    id: Optional[str]
    reason: str
    detail: str = ""


class SyncResponse(BaseModel):
    accepted: list[str]
    duplicates: list[str]
    rejected: list[RejectedItem]
    acks: list[AckOut]
    server_time: int


class SightingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    gateway_device_id: str
    hop_count: int
    relay_path: list[str]
    received_at: int


TeamKind = Literal["BOAT", "MEDICAL", "SEARCH", "FIRE", "SUPPLIES", "OTHER"]


class TeamRef(BaseModel):
    """The team sent to a report (short form, inside SosOut)."""

    id: int
    name: str
    kind: str


class SosOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: MsgType
    ref_id: Optional[str]
    origin_device_id: str
    lat: float
    lng: float
    accuracy_m: float
    urgency: Optional[int]
    needs: list[str]
    people_count: int
    note: Optional[str]
    created_at: int
    expires_at: int
    hop_count: int
    max_hops: int
    relay_path: list[str]
    signature: Optional[str]
    public_key: Optional[str]
    status: Status
    first_received_at: int
    first_gateway_device_id: str
    sighting_count: int
    updated_at: int
    # Phase 4
    signature_status: Literal["verified", "unsigned", "invalid", "key_mismatch"] = "unsigned"
    incident_id: Optional[int] = None
    incident_size: int = 1
    triage_score: int = 0
    triage_reasons: list[str] = Field(default_factory=list)
    # v1.4: the rescue team currently sent (null = none yet)
    team: Optional[TeamRef] = None
    assigned_at: Optional[int] = None


class SosDetailOut(SosOut):
    sightings: list[SightingOut]
    acks: list[AckOut]
    history: list["AuditOut"] = Field(default_factory=list)  # operator actions, newest first


class SosPage(BaseModel):
    items: list[SosOut]
    total: int
    limit: int
    offset: int


class AckCreate(BaseModel):
    responder: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=140)


class StatusUpdate(BaseModel):
    status: Status


class StatsOut(BaseModel):
    total: int
    by_status: dict[str, int]
    by_urgency: dict[str, int]
    total_people_affected: int
    avg_hop_count: float
    total_sightings: int
    total_acks: int
    incidents: int = 0      # incidents with 2+ reports that are not fully resolved
    verified: int = 0       # SOS with a valid sender signature


class IncidentOut(BaseModel):
    id: int
    lat: float
    lng: float
    report_count: int
    people_reported: int            # sum over reports (reports may describe the same people)
    max_urgency: int                # 0 = critical
    needs: list[str]
    status: Status                  # least advanced status among its reports
    status_counts: dict[str, int]
    first_report_at: int
    last_report_at: int
    triage_score: int
    sos_ids: list[str]


class ServerKeyOut(BaseModel):
    algorithm: Literal["ECDSA_P256_SHA256"] = "ECDSA_P256_SHA256"
    public_key: str                 # base64 DER (X.509 SubjectPublicKeyInfo)
    encryption_key: str             # base64 DER P-256 key phones seal lat/lng/note to (ECIES, see security.py)


Role = Literal["viewer", "dispatcher", "admin"]
USERNAME_PATTERN = r"^[A-Za-z0-9._-]{2,64}$"


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class LoginOut(BaseModel):
    token: str
    username: str
    name: str
    role: Role
    expires_at: int


class MeOut(BaseModel):
    username: str
    name: str
    role: Role


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class OperatorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str
    name: str = Field(validation_alias="display_name")
    role: Role
    active: bool
    created_at: int
    last_login_at: Optional[int] = None


class OperatorCreate(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    name: str = Field(min_length=1, max_length=128)
    role: Role
    password: str = Field(min_length=8, max_length=256)


class OperatorUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=128)
    role: Optional[Role] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(None, min_length=8, max_length=256)


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: int
    actor: str
    actor_name: str
    actor_role: str
    action: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    detail: dict[str, Any] = Field(default_factory=dict)


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
    limit: int
    offset: int
# ---------- rescue teams (v1.4) ----------

class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: TeamKind
    contact: Optional[str] = None
    active: bool
    created_at: int
    updated_at: int
    # current workload: unresolved reports assigned to the team
    assigned: int = 0
    people: int = 0
    sos_ids: list[str] = Field(default_factory=list)


def _clean(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: TeamKind = "OTHER"
    contact: Optional[str] = Field(default=None, max_length=64)

    _norm = field_validator("name", "contact", mode="before")(lambda v: _clean(v) if isinstance(v, str) else v)


class TeamUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    kind: Optional[TeamKind] = None
    contact: Optional[str] = Field(default=None, max_length=64)  # "" clears it
    active: Optional[bool] = None

    _norm = field_validator("name", mode="before")(lambda v: _clean(v) if isinstance(v, str) else v)


class AssignIn(BaseModel):
    """team_id null = take the team off. `message`, if given, is also sent to the person
    as a signed ACK from the team (it travels back through the mesh)."""

    team_id: Optional[int] = None
    message: Optional[str] = Field(default=None, min_length=1, max_length=140)


SosDetailOut.model_rebuild()
