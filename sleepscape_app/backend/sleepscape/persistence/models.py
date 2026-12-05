"""SQLite tables. Audio bytes live on disk, not in these rows."""

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    name_en: Mapped[str] = mapped_column(String(160), default="")
    icon: Mapped[str] = mapped_column(String(80), default="music")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    origin: Mapped[str] = mapped_column(String(16), default="user")


class LicenseRecord(Base):
    __tablename__ = "license_records"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    author: Mapped[str] = mapped_column(String(200), default="")
    origin: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    license: Mapped[str] = mapped_column(String(120))
    attribution_required: Mapped[bool] = mapped_column(Boolean, default=False)
    attribution: Mapped[str] = mapped_column(Text, default="")


class AudioAsset(Base):
    __tablename__ = "audio_assets"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    original_name: Mapped[str] = mapped_column(String(240))
    stored_name: Mapped[str] = mapped_column(String(240))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    media_format: Mapped[str] = mapped_column(String(16))
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    sample_rate: Mapped[int] = mapped_column(Integer, default=0)
    channels: Mapped[int] = mapped_column(Integer, default=0)
    origin: Mapped[str] = mapped_column(String(16), default="user")
    license_id: Mapped[str | None] = mapped_column(ForeignKey("license_records.id"), nullable=True)
    bytes_size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None))


class SoundSource(Base):
    __tablename__ = "sound_sources"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    name_en: Mapped[str] = mapped_column(String(160), default="")
    type: Mapped[str] = mapped_column(String(32))
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    icon: Mapped[str] = mapped_column(String(80), default="music")
    description: Mapped[str] = mapped_column(Text, default="")
    description_en: Mapped[str] = mapped_column(Text, default="")
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    origin: Mapped[str] = mapped_column(String(16), default="user")
    factory_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    customized: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    license_id: Mapped[str | None] = mapped_column(ForeignKey("license_records.id"), nullable=True)
    content_sha256: Mapped[str] = mapped_column(String(64), default="")


class Playlist(Base):
    __tablename__ = "playlists"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sound_sources.id"), unique=True)
    shuffle: Mapped[bool] = mapped_column(Boolean, default=False)
    repeat_mode: Mapped[str] = mapped_column(String(16), default="all")
    crossfade_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    gap_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    gap_random_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    fade_in_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    fade_out_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    normalize: Mapped[bool] = mapped_column(Boolean, default=False)
    avoid_immediate_repeat: Mapped[bool] = mapped_column(Boolean, default=True)
    items: Mapped[list["PlaylistItem"]] = relationship(cascade="all, delete-orphan")


class PlaylistItem(Base):
    __tablename__ = "playlist_items"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    playlist_id: Mapped[str] = mapped_column(ForeignKey("playlists.id"))
    asset_id: Mapped[str] = mapped_column(ForeignKey("audio_assets.id"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    gain: Mapped[float] = mapped_column(Float, default=1.0)
    trim_start: Mapped[float] = mapped_column(Float, default=0.0)
    trim_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Preset(Base):
    __tablename__ = "presets"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    name_en: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    description_en: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str] = mapped_column(String(80), default="moon-waning-crescent")
    origin: Mapped[str] = mapped_column(String(16), default="user")
    factory_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    master_gain: Mapped[float] = mapped_column(Float, default=0.15)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    fade_seconds: Mapped[float] = mapped_column(Float, default=3.0)
    sources: Mapped[list["PresetSource"]] = relationship(cascade="all, delete-orphan")


class PresetSource(Base):
    __tablename__ = "preset_sources"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    preset_id: Mapped[str] = mapped_column(ForeignKey("presets.id"))
    source_id: Mapped[str] = mapped_column(ForeignKey("sound_sources.id"))
    gain: Mapped[float] = mapped_column(Float, default=0.1)


class SessionRow(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    master_slider: Mapped[float] = mapped_column(Float, default=0.47)
    preset_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mix: Mapped[dict] = mapped_column(JSON, default=dict)
    destination_ids: Mapped[list] = mapped_column(JSON, default=list)
    allow_shared_destination: Mapped[bool] = mapped_column(Boolean, default=False)
    timeline_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class OutputDevice(Base):
    __tablename__ = "output_devices"
    entity_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    max_volume: Mapped[float] = mapped_column(Float, default=0.4)


class AutomationTimeline(Base):
    __tablename__ = "automation_timelines"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    civil_note: Mapped[str] = mapped_column(Text, default="")
    events: Mapped[list["TimelineEvent"]] = relationship(cascade="all, delete-orphan")


class TimelineEvent(Base):
    __tablename__ = "timeline_events"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    timeline_id: Mapped[str] = mapped_column(ForeignKey("automation_timelines.id"))
    t_seconds: Mapped[float] = mapped_column(Float)
    gains: Mapped[dict] = mapped_column(JSON, default=dict)
    master_gain: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop: Mapped[bool] = mapped_column(Boolean, default=False)


class UserSettings(Base):
    __tablename__ = "user_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    announced_base_url: Mapped[str] = mapped_column(String(240), default="")
    bitrate_kbps: Mapped[int] = mapped_column(Integer, default=128)
    channels: Mapped[int] = mapped_column(Integer, default=2)
    max_device_volume: Mapped[float] = mapped_column(Float, default=0.4)
    resume_on_start: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(8), default="es")
    limiter_ceiling_dbfs: Mapped[float] = mapped_column(Float, default=-3.0)
    storage_quota_bytes: Mapped[int] = mapped_column(Integer, default=2_000_000_000)
    calibration_note: Mapped[str] = mapped_column(Text, default="")


class CatalogPackage(Base):
    __tablename__ = "catalog_packages"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(32), default="1")
    origin: Mapped[str] = mapped_column(String(16), default="factory")
    installed_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None))
