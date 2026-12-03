"""Request bodies accepted by the API. Responses are plain dictionaries."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class AdminLogin(BaseModel):
    # Empty username = the shared .env password, only before any admin account exists.
    username: str | None = Field(default=None, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=255)
    role: str = Field(pattern="^(admin|reviewer|viewer)$")
    password: str = Field(min_length=1, max_length=1024)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=255)
    role: str | None = Field(default=None, pattern="^(admin|reviewer|viewer)$")
    is_active: bool | None = None


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=1024)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class RecordMutation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_no: str | None = None
    previous_registration_no: str | None = None
    title_description: str | None = None
    dimensions_text: str | None = None
    material: str | None = None
    period: str | None = None
    provenance: str | None = None
    image_url: str | None = None
    status_data_check: str | None = None
    status_photographed: str | None = None
    status_antique: str | None = None
    status_storage: str | None = None


class GoogleSheetConfigMutation(BaseModel):
    """An admin-only allow-list entry; credentials never come from this form."""

    model_config = ConfigDict(extra="forbid")

    source_name: str = Field(min_length=1, max_length=255)
    spreadsheet_id: str = Field(min_length=1, max_length=512)
    sheet_name: str = Field(min_length=1, max_length=255)
    read_range: str = Field(default="A:ZZ", min_length=1, max_length=255)
    owner_name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=5000)


class ImageBridgeConfigMutation(BaseModel):
    """Drive folder details only; no credential is ever accepted from a browser."""

    model_config = ConfigDict(extra="forbid")

    drive_folder_id: str = Field(min_length=1, max_length=512)
    manifest_file_name: str = Field(default="central-data-hub-images.json", min_length=1, max_length=255)


class SyncScheduleMutation(BaseModel):
    """A missing interval means manual sync only for this source."""

    model_config = ConfigDict(extra="forbid")

    sync_frequency_minutes: int | None = Field(default=None, ge=5, le=10080)


class DataQualityIssueResolution(BaseModel):
    """A deliberate staff acknowledgement; source data is never edited here."""

    is_resolved: bool


class LocationMatchReviewMutation(BaseModel):
    """A staff decision about a proposed object-to-location relationship."""

    model_config = ConfigDict(extra="forbid")

    object_record_id: int = Field(gt=0)
    location_record_id: int = Field(gt=0)
    decision: str = Field(pattern="^(approved|rejected)$")
    note: str | None = Field(default=None, max_length=2000)


class LocationPair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    object_record_id: int = Field(gt=0)
    location_record_id: int = Field(gt=0)


class LocationMatchBulkReview(BaseModel):
    """One staff decision applied to several reviewed pairs."""

    model_config = ConfigDict(extra="forbid")

    pairs: list[LocationPair] = Field(min_length=1, max_length=200)
    decision: str = Field(pattern="^(approved|rejected)$")
    note: str | None = Field(default=None, max_length=2000)


class MovementCreate(BaseModel):
    """One move of an object; which fields are needed depends on the status."""

    status: str = Field(min_length=1, max_length=32)
    room_id: int | None = Field(default=None, gt=0)
    position: str | None = Field(default=None, max_length=255)
    place_text: str | None = Field(default=None, max_length=500)
    due_date: date | None = None
    moved_at: date | None = None
    note: str | None = Field(default=None, max_length=2000)
    document_ref: str | None = Field(default=None, max_length=255)


class MovementBulkCreate(MovementCreate):
    """The same move for several records; 500 matches services.movements.BULK_MOVE_MAX."""

    record_ids: list[int] = Field(min_length=1, max_length=500)


class MovementCancel(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
