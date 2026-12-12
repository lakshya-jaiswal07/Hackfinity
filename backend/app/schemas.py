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


class SosDetailOut(SosOut):
    sightings: list[SightingOut]
    acks: list[AckOut]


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


class LoginIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class LoginOut(BaseModel):
    token: str
    name: str
    expires_at: int
