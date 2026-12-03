from datetime import UTC, date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class DataSource(Base):
    __tablename__ = "data_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    owner_name: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    connection_type: Mapped[str] = mapped_column(String(50), default="xlsx_import")
    external_id: Mapped[str | None] = mapped_column(String(512))
    classification: Mapped[str] = mapped_column(String(50), default="internal")
    sync_frequency_minutes: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    records: Mapped[list["Record"]] = relationship(back_populates="source")
    sync_runs: Mapped[list["SyncRun"]] = relationship(back_populates="source")
    sheet_configs: Mapped[list["SourceSheetConfig"]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )
    image_bridge_config: Mapped["ImageBridgeConfig | None"] = relationship(
        back_populates="source", cascade="all, delete-orphan", uselist=False
    )
    record_images: Mapped[list["RecordImage"]] = relationship(back_populates="source")


class SourceSheetConfig(Base):
    """An approved tab in an external spreadsheet.

    Keeping this allow-list in the central database means the sync command
    cannot be pointed at arbitrary spreadsheets from a web request.
    """

    __tablename__ = "source_sheet_configs"
    __table_args__ = (UniqueConstraint("source_id", "sheet_name", name="uq_source_sheet_config"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), index=True)
    sheet_name: Mapped[str] = mapped_column(String(255))
    read_range: Mapped[str] = mapped_column(String(255), default="A:ZZ")
    header_row_number: Mapped[int] = mapped_column(Integer, default=1)
    # "register" (object descriptions) or "location" (storage-room list); set
    # by an import profile. None keeps the older whole-source rule.
    role: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    source: Mapped["DataSource"] = relationship(back_populates="sheet_configs")


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rows_read: Mapped[int] = mapped_column(Integer, default=0)
    rows_inserted: Mapped[int] = mapped_column(Integer, default=0)
    rows_updated: Mapped[int] = mapped_column(Integer, default=0)
    rows_skipped: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text)

    source: Mapped["DataSource"] = relationship(back_populates="sync_runs")


class Record(Base):
    __tablename__ = "records"
    __table_args__ = (UniqueConstraint("source_id", "source_sheet", "source_row_key", name="uq_record_source_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), index=True)
    source_sheet: Mapped[str] = mapped_column(String(255), index=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    source_row_key: Mapped[str] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    raw_hash: Mapped[str] = mapped_column(String(64), index=True)
    registration_no: Mapped[str | None] = mapped_column(String(255), index=True)
    previous_registration_no: Mapped[str | None] = mapped_column(String(255), index=True)
    title_description: Mapped[str | None] = mapped_column(Text)
    dimensions_text: Mapped[str | None] = mapped_column(Text)
    material: Mapped[str | None] = mapped_column(String(500), index=True)
    period: Mapped[str | None] = mapped_column(String(500), index=True)
    provenance: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(2048))
    status_data_check: Mapped[str | None] = mapped_column(String(100), index=True)
    status_photographed: Mapped[str | None] = mapped_column(String(100), index=True)
    status_antique: Mapped[str | None] = mapped_column(String(100), index=True)
    status_storage: Mapped[str | None] = mapped_column(String(100), index=True)
    raw_data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    source: Mapped["DataSource"] = relationship(back_populates="records")
    images: Mapped[list["RecordImage"]] = relationship(
        back_populates="record", cascade="all, delete-orphan", order_by="RecordImage.position, RecordImage.id"
    )


class ImageBridgeConfig(Base):
    """One approved Drive folder containing an image manifest for a source.

    The folder is created and maintained by a Google Apps Script owned by the
    data owner.  Central Data Hub only reads it through its service account.
    """

    __tablename__ = "image_bridge_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), unique=True, index=True)
    drive_folder_id: Mapped[str] = mapped_column(String(512))
    manifest_file_name: Mapped[str] = mapped_column(String(255), default="central-data-hub-images.json")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    source: Mapped["DataSource"] = relationship(back_populates="image_bridge_config")


class RecordImage(Base):
    """A durable central copy of one image belonging to a record.

    ``Record.image_url`` remains as a backwards-compatible primary preview.
    This table intentionally allows more than one image per record.
    """

    __tablename__ = "record_images"
    __table_args__ = (
        UniqueConstraint("record_id", "origin", "remote_file_id", name="uq_record_image_remote"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("records.id"), index=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("data_sources.id"), index=True)
    image_url: Mapped[str] = mapped_column(String(2048))
    storage_path: Mapped[str | None] = mapped_column(String(1024))
    original_filename: Mapped[str | None] = mapped_column(String(512))
    content_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    origin: Mapped[str] = mapped_column(String(50), default="manual")
    remote_file_id: Mapped[str | None] = mapped_column(String(512))
    source_sheet: Mapped[str | None] = mapped_column(String(255))
    position: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    record: Mapped["Record"] = relationship(back_populates="images")
    source: Mapped["DataSource | None"] = relationship(back_populates="record_images")


class DataQualityIssue(Base):
    __tablename__ = "data_quality_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), index=True)
    record_id: Mapped[int | None] = mapped_column(ForeignKey("records.id"), index=True)
    source_sheet: Mapped[str | None] = mapped_column(String(255))
    source_row_number: Mapped[int | None] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(20), default="warning")
    code: Mapped[str] = mapped_column(String(100), index=True)
    message: Mapped[str] = mapped_column(Text)
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LocationMatchReview(Base):
    """A staff decision about linking an object record to a storage record.

    The two source records remain independent.  This table stores only the
    reviewed relationship so a location is never inferred or merged silently.
    """

    __tablename__ = "location_match_reviews"
    __table_args__ = (
        UniqueConstraint("object_record_id", "location_record_id", name="uq_location_match_pair"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    object_record_id: Mapped[int] = mapped_column(ForeignKey("records.id"), index=True)
    location_record_id: Mapped[int] = mapped_column(ForeignKey("records.id"), index=True)
    decision: Mapped[str] = mapped_column(String(20), default="approved", index=True)
    note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    # Username of the staff member who made the decision (None before user accounts).
    reviewed_by: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuditLog(Base):
    """Append-only record of central-copy edits made through the admin page."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    action: Mapped[str] = mapped_column(String(30), index=True)
    entity_type: Mapped[str] = mapped_column(String(50), index=True)
    entity_id: Mapped[str] = mapped_column(String(100), index=True)
    actor: Mapped[str] = mapped_column(String(100), default="local-admin")
    before_data: Mapped[dict | None] = mapped_column(JSON)
    after_data: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    """A staff account. Roles: "admin" (everything), "reviewer" (decides
    location matches and data-quality issues), "viewer" (read only)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ObjectMovement(Base):
    """One recorded move of an object: where it went, when, and who recorded it.

    Moves are attached to a record (normally the storage-room row, which has the
    position). They are never deleted: a wrong entry is cancelled with a reason.
    The registration number is copied so the history stays readable even if the
    source row later disappears and ``record_id`` is cleared.
    """

    __tablename__ = "object_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    record_id: Mapped[int | None] = mapped_column(ForeignKey("records.id"), index=True)
    registration_no: Mapped[str | None] = mapped_column(String(255), index=True)
    # A key of services.movements.MOVEMENT_STATUSES, e.g. "in_storage" or "loan".
    status: Mapped[str] = mapped_column(String(32), index=True)
    # The storage room (a storage-room list's source id), with its name copied so
    # the history stays readable if that source is removed.
    room_id: Mapped[int | None] = mapped_column(Integer)
    room_name: Mapped[str | None] = mapped_column(String(255))
    position: Mapped[str | None] = mapped_column(String(255))
    # Where it went when not in a storage room: exhibition, conservator or borrower.
    place_text: Mapped[str | None] = mapped_column(String(500))
    due_date: Mapped[date | None] = mapped_column(Date)
    moved_at: Mapped[date] = mapped_column(Date, index=True)
    note: Mapped[str | None] = mapped_column(Text)
    document_ref: Mapped[str | None] = mapped_column(String(255))
    recorded_by: Mapped[str] = mapped_column(String(100))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[str | None] = mapped_column(String(100))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
