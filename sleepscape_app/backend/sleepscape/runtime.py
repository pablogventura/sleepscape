"""In-memory playback plus the SQLite catalog.

The audio thread never touches the database and never waits on disk. Clips are
decoded before a renderer is armed.
"""

import hashlib
import json
import queue
import secrets
import threading
import time
import wave
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from sleepscape.audio.constants import SAMPLE_RATE, gain_to_slider
from sleepscape.audio.layers import Tone, build_layers
from sleepscape.audio.mixer import MixerChannel
from sleepscape.catalog.clips import BUNDLED_CROSSFADE_SECONDS, bundled_clip
from sleepscape.catalog.cycles import find_cycle
from sleepscape.catalog.seed import seed_factory
from sleepscape.homeassistant.client import HomeAssistantClient, clamped_device_volume
from sleepscape.homeassistant.simulator import CastFleet, DeviceError
from sleepscape.import_export.packages import PackageError, validate_zip
from sleepscape.library.decode import DecodeError, decode_to_stereo, probe
from sleepscape.library.edit import apply_fades, loopify, normalize_peak, remove_dc, trim
from sleepscape.library.playback import (
    Clip,
    CompositePlayer,
    LoopPlayer,
    PlaylistPlayer,
    PlaylistSettings,
    ScheduledPlayer,
)
from sleepscape.persistence.db import create_session_factory
from sleepscape.persistence.models import (
    AudioAsset,
    AutomationTimeline,
    Category,
    LicenseRecord,
    OutputDevice,
    Playlist,
    PlaylistItem,
    Preset,
    PresetSource,
    SessionRow,
    SoundSource,
    TimelineEvent,
    UserSettings,
)
from sleepscape.sessions.live import LiveSession
from sleepscape.settings import Settings
from sleepscape.streaming.server import RawStreamServer, StreamRegistry, serve_in_thread

ALLOWED_EXTENSIONS = {"wav", "mp3", "flac", "ogg", "opus", "m4a", "aac", "webm"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


class EventBus:
    def __init__(self) -> None:
        self._queues: list[queue.Queue] = []
        self._lock = threading.Lock()

    def subscribe(self) -> queue.Queue:
        item: queue.Queue = queue.Queue(maxsize=50)
        with self._lock:
            self._queues.append(item)
        return item

    def unsubscribe(self, item: queue.Queue) -> None:
        with self._lock:
            if item in self._queues:
                self._queues.remove(item)

    def publish(self, event: dict) -> None:
        with self._lock:
            targets = list(self._queues)
        for target in targets:
            try:
                target.put_nowait(event)
            except queue.Full:
                pass


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def clean_text(value: str, limit: int = 160) -> str:
    cleaned = "".join(character for character in value if character.isprintable())
    return cleaned.strip()[:limit]


class Runtime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.factory: sessionmaker[Session] | None = None
        self.library = settings.data_dir / "library"
        self.live: dict[str, LiveSession] = {}
        self.registry = StreamRegistry()
        self.events = EventBus()
        self.fleet = CastFleet() if settings.use_simulator else None
        self.ha = HomeAssistantClient(settings.ha_url, settings.ha_token, self.fleet if not settings.ha_url else None)
        self._server: RawStreamServer | None = None
        self._server_thread: threading.Thread | None = None
        self._pcm_cache: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()
        self.started = False

    @contextmanager
    def _db(self):
        if self.factory is None:
            raise ApiError(500, "not_ready", "database is not ready")
        session = self.factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def startup(self) -> None:
        if self.started:
            return
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.library.mkdir(parents=True, exist_ok=True)
        self.factory = create_session_factory(self.settings.data_dir / "sleepscape.db")
        with self._db() as session:
            seed_factory(session)
            self._ensure_settings(session)
            self._load_sessions(session)
        self.started = True
        if self._flag_resume():
            for live in list(self.live.values()):
                try:
                    self.play(live.id)
                except ApiError:
                    continue

    def shutdown(self) -> None:
        for live in list(self.live.values()):
            live.user_stopped = True
            live.finish()
            if live._thread and live._thread.is_alive():
                live._thread.join(timeout=1.0)
        if self._server is not None:
            self._server.should_exit = True
        self.ha.close()
        self.started = False

    def health(self) -> dict:
        return {"status": "ok", "version": "0.1.0"}

    def ready(self) -> dict:
        if not self.started:
            raise ApiError(503, "not_ready", "startup has not finished")
        return {"status": "ready"}

    def diagnostics(self) -> dict:
        base = self.announced_base_url()
        warning = ""
        if "127.0.0.1" in base or "localhost" in base:
            warning = "A loopback URL is not reachable by a Cast device on the LAN."
        return {
            "announced_base_url": base,
            "stream_port": self.settings.stream_port,
            "admin_port": self.settings.admin_port,
            "warning": warning,
            "simulator": self.fleet is not None and not self.settings.ha_url,
            "resume_on_start": self._flag_resume(),
            "sessions": [live.public_state() for live in self.live.values()],
            "ffmpeg_errors": {
                live.id: list(live.encoder.stderr_tail) if live.encoder else [] for live in self.live.values()
            },
        }

    def announced_base_url(self) -> str:
        if self.settings.announced_base_url:
            return self.settings.announced_base_url.rstrip("/")
        with self._db() as session:
            settings = session.get(UserSettings, 1)
            if settings and settings.announced_base_url:
                return settings.announced_base_url.rstrip("/")
        return f"http://127.0.0.1:{self.settings.stream_port}"

    def list_categories(self) -> list[dict]:
        with self._db() as session:
            rows = session.scalars(select(Category).order_by(Category.sort_order)).all()
            return [self._category_dict(row) for row in rows]

    def create_category(self, name: str, name_en: str = "", icon: str = "folder") -> dict:
        row = Category(id=new_id("cat"), name=clean_text(name), name_en=clean_text(name_en), icon=clean_text(icon, 80), origin="user")
        with self._db() as session:
            session.add(row)
            session.flush()
            return self._category_dict(row)

    def list_sources(self) -> list[dict]:
        with self._db() as session:
            rows = session.scalars(select(SoundSource).order_by(SoundSource.sort_order, SoundSource.name)).all()
            return [self._source_dict(row) for row in rows]

    def create_source(self, payload: dict) -> dict:
        source_type = payload.get("type", "procedural")
        if source_type not in {"procedural", "recording", "playlist", "composite", "scheduled"}:
            raise ApiError(422, "bad_type", "unknown source type")
        row = SoundSource(
            id=new_id("src"),
            name=clean_text(payload.get("name", "Nuevo sonido")),
            name_en=clean_text(payload.get("name_en", "")),
            type=source_type,
            category_id=payload.get("category_id"),
            icon=clean_text(payload.get("icon", "music"), 80),
            description=clean_text(payload.get("description", ""), 500),
            description_en=clean_text(payload.get("description_en", ""), 500),
            origin="user",
            config=payload.get("config") or {},
            favorite=bool(payload.get("favorite", False)),
        )
        with self._db() as session:
            self._validate_source(session, row, payload)
            session.add(row)
            session.flush()
            self._sync_playlist(session, row, payload.get("playlist"))
            session.flush()
            result = self._source_dict(row)
        self.events.publish({"type": "sources"})
        return result

    def update_source(self, source_id: str, payload: dict) -> dict:
        with self._db() as session:
            row = self._require_source(session, source_id)
            for field in ("name", "name_en", "icon", "description", "description_en", "category_id"):
                if field in payload and payload[field] is not None:
                    setattr(row, field, clean_text(str(payload[field]), 500 if "description" in field else 160))
            if "favorite" in payload:
                row.favorite = bool(payload["favorite"])
            if "config" in payload and payload["config"] is not None:
                row.config = payload["config"]
            if "type" in payload and payload["type"]:
                row.type = payload["type"]
            if row.origin == "factory":
                row.customized = True
            self._validate_source(session, row, payload)
            self._sync_playlist(session, row, payload.get("playlist"))
            session.flush()
            result = self._source_dict(row)
        self._refresh_live_source(source_id)
        self.events.publish({"type": "sources"})
        return result

    def delete_source(self, source_id: str) -> None:
        with self._db() as session:
            row = self._require_source(session, source_id)
            playlist = session.scalar(select(Playlist).where(Playlist.source_id == row.id))
            if playlist is not None:
                session.delete(playlist)
            session.delete(row)
        for live in self.live.values():
            channel = live.channels.pop(source_id, None)
            if channel is not None and channel in live.mixer.channels:
                live.mixer.channels.remove(channel)
        self.events.publish({"type": "sources"})

    def duplicate_source(self, source_id: str) -> dict:
        with self._db() as session:
            row = self._require_source(session, source_id)
            copy = SoundSource(
                id=new_id("src"),
                name=clean_text(row.name + " copia"),
                name_en=row.name_en,
                type=row.type,
                category_id=row.category_id,
                icon=row.icon,
                description=row.description,
                description_en=row.description_en,
                favorite=False,
                origin="user",
                config=json.loads(json.dumps(row.config)),
                sort_order=row.sort_order + 1,
            )
            session.add(copy)
            session.flush()
            playlist = session.scalar(select(Playlist).where(Playlist.source_id == row.id))
            if playlist is not None:
                copied = Playlist(
                    id=new_id("pls"),
                    source_id=copy.id,
                    shuffle=playlist.shuffle,
                    repeat_mode=playlist.repeat_mode,
                    crossfade_seconds=playlist.crossfade_seconds,
                    gap_seconds=playlist.gap_seconds,
                    gap_random_seconds=playlist.gap_random_seconds,
                    normalize=playlist.normalize,
                    avoid_immediate_repeat=playlist.avoid_immediate_repeat,
                )
                session.add(copied)
                session.flush()
                for item in session.scalars(select(PlaylistItem).where(PlaylistItem.playlist_id == playlist.id)):
                    session.add(
                        PlaylistItem(
                            id=new_id("itm"),
                            playlist_id=copied.id,
                            asset_id=item.asset_id,
                            position=item.position,
                            gain=item.gain,
                            trim_start=item.trim_start,
                            trim_end=item.trim_end,
                            enabled=item.enabled,
                        )
                    )
            session.flush()
            return self._source_dict(copy)

    def restore_factory(self) -> dict:
        with self._db() as session:
            seed_factory(session, reset=True)
        return {"restored": True}

    def list_presets(self) -> list[dict]:
        with self._db() as session:
            rows = session.scalars(select(Preset).order_by(Preset.name)).all()
            return [self._preset_dict(session, row) for row in rows]

    def save_preset(self, payload: dict) -> dict:
        preset_id = payload.get("id") or new_id("preset")
        with self._db() as session:
            row = session.get(Preset, preset_id)
            if row is None:
                row = Preset(id=preset_id, origin="user")
                session.add(row)
            row.name = clean_text(payload.get("name", row.name or "Preset"))
            row.name_en = clean_text(payload.get("name_en", row.name_en or ""))
            row.description = clean_text(payload.get("description", ""), 500)
            row.icon = clean_text(payload.get("icon", "moon-waning-crescent"), 80)
            row.master_gain = float(payload.get("master_gain", 0.15))
            row.duration_seconds = payload.get("duration_seconds")
            row.fade_seconds = float(payload.get("fade_seconds", 3.0))
            session.flush()
            for existing in list(session.scalars(select(PresetSource).where(PresetSource.preset_id == row.id))):
                session.delete(existing)
            for index, item in enumerate(payload.get("sources", [])):
                session.add(
                    PresetSource(
                        id=new_id("ps"),
                        preset_id=row.id,
                        source_id=item["source_id"],
                        gain=float(item["gain"]),
                    )
                )
            session.flush()
            return self._preset_dict(session, row)

    def list_sessions(self) -> list[dict]:
        return [self._session_view(live) for live in self.live.values()]

    def create_session(self, name: str) -> dict:
        row_id = new_id("session")
        live = self._new_live(row_id, clean_text(name or "Habitación"))
        with self._db() as session:
            session.add(
                SessionRow(
                    id=row_id,
                    name=live.name,
                    master_slider=live.mixer.master_slider,
                    mix={},
                    destination_ids=[],
                )
            )
        self.live[row_id] = live
        return self._session_view(live)

    def devices(self) -> list[dict]:
        try:
            found = self.ha.media_players()
        except Exception as exc:
            raise ApiError(502, "ha_unavailable", str(exc)[:200]) from exc
        with self._db() as session:
            limits = {row.entity_id: row.max_volume for row in session.scalars(select(OutputDevice))}
        owners = self._owners()
        for device in found:
            device["max_volume"] = limits.get(device["entity_id"], self._max_volume())
            device["session_id"] = owners.get(device["entity_id"])
        return found

    def play(self, session_id: str, destinations: list[str] | None = None, preset_id: str | None = None) -> dict:
        live = self._require_live(session_id)
        if live.state == "PLAYING":
            return self._session_view(live)
        if live.state == "STOPPING":
            raise ApiError(409, "stopping", "the session is still stopping")
        playing = [item for item in self.live.values() if item.state in {"PLAYING", "STARTING", "DEGRADED", "RECONNECTING"}]
        if live not in playing and len(playing) >= self.settings.max_sessions:
            raise ApiError(409, "too_many_sessions", "the session limit has been reached")
        if preset_id:
            self.apply_preset(session_id, preset_id, transition_seconds=0.0)
            live = self._require_live(session_id)
        if destinations is not None:
            live.destinations = list(destinations)
            self._save_destinations(live)
        self._check_destination_conflicts(live)
        enabled = 0
        with self._db() as session:
            row = session.get(SessionRow, session_id)
            mix = dict(row.mix or {}) if row else {}
            enabled = sum(1 for item in mix.values() if item.get("enabled", True) and item.get("slider", 0) > 0)
            if enabled > self.settings.max_active_sources:
                raise ApiError(422, "too_many_sources", "too many active sources")
            self._arm_mixer(session, live, mix)
            if row is not None:
                live.mixer.master_slider = row.master_slider
        self.ensure_stream_server()
        live.stream_base = self.announced_base_url()
        live.on_stop_devices = self._stop_destinations
        token = live.token

        def revoke_token() -> None:
            self.registry.revoke(token)

        live.on_finished = revoke_token
        live.fade_out_seconds = self.settings.fade_out_seconds
        self.registry.publish(live.token, live.ring)
        live.start_audio(self.settings.fade_in_seconds, self._bitrate())
        for entity_id in live.destinations:
            self._limit_device_volume(entity_id)
        errors = []
        for entity_id in live.destinations:
            try:
                self.ha.play_media(entity_id, live.stream_url(), live.name)
            except DeviceError as exc:
                errors.append(f"{entity_id}: {exc.detail}")
        for entity_id in live.destinations:
            self._limit_device_volume(entity_id)
        live.state = "DEGRADED" if errors else "PLAYING"
        live.last_error = "; ".join(errors)
        self.events.publish({"type": "session", "id": live.id, "state": live.state})
        return self._session_view(live)

    def _limit_device_volume(self, entity_id: str) -> None:
        """Keep a Cast device on the configured cap. A fresh session often reports 1.0."""
        try:
            reported = self.ha.volume_level(entity_id)
            self.ha.set_volume(entity_id, clamped_device_volume(reported, self._max_volume()))
        except Exception:
            return

    def stop(self, session_id: str) -> dict:
        live = self._require_live(session_id)
        if live.state == "STOPPED":
            return self._session_view(live)
        live.request_stop(self.settings.fade_out_seconds)
        self.events.publish({"type": "session", "id": live.id, "state": live.state})
        return self._session_view(live)

    def set_mix(self, session_id: str, sources: list[dict], master_slider: float | None = None) -> dict:
        live = self._require_live(session_id)
        enabled = sum(1 for item in sources if item.get("enabled", True))
        if enabled > self.settings.max_active_sources:
            raise ApiError(422, "too_many_sources", "too many active sources")
        with self._db() as session:
            row = self._require_session_row(session, session_id)
            mix = {}
            for item in sources:
                mix[item["source_id"]] = {
                    "slider": float(item.get("slider", 0.0)),
                    "muted": bool(item.get("muted", False)),
                    "solo": bool(item.get("solo", False)),
                    "enabled": bool(item.get("enabled", True)),
                }
            if master_slider is not None:
                row.master_slider = float(master_slider)
                live.mixer.master_slider = float(master_slider)
            row.mix = mix
            live.saved_mix = mix
            if live.state in {"PLAYING", "DEGRADED", "RECONNECTING", "STARTING"}:
                self._apply_mix_live(session, live, mix)
            else:
                live.mixer.channels.clear()
                live.channels.clear()
        self.events.publish({"type": "mix", "id": session_id})
        return self._session_view(live)

    def apply_preset(self, session_id: str, preset_id: str, transition_seconds: float | None = None) -> dict:
        live = self._require_live(session_id)
        with self._db() as session:
            preset = session.get(Preset, preset_id)
            if preset is None:
                raise ApiError(404, "not_found", "preset not found")
            items = list(session.scalars(select(PresetSource).where(PresetSource.preset_id == preset.id)))
            mix = {
                item.source_id: {"slider": gain_to_slider(item.gain), "muted": False, "solo": False, "enabled": True}
                for item in items
            }
            row = self._require_session_row(session, session_id)
            row.mix = mix
            live.saved_mix = mix
            row.master_slider = gain_to_slider(preset.master_gain)
            row.preset_id = preset.id
            live.preset_id = preset.id
            live.mixer.master_slider = row.master_slider
            seconds = preset.fade_seconds if transition_seconds is None else transition_seconds
            if live.state in {"PLAYING", "DEGRADED", "RECONNECTING", "STARTING"}:
                self._apply_mix_live(session, live, mix)
                live.apply_linear_gains({item.source_id: item.gain for item in items}, preset.master_gain, seconds)
            if preset.duration_seconds:
                live.play_timer_deadline = time.monotonic() + float(preset.duration_seconds)
        self.events.publish({"type": "preset", "id": session_id})
        return self._session_view(live)

    def set_timer(self, session_id: str, seconds: float | None) -> dict:
        live = self._require_live(session_id)
        if seconds is None:
            live.play_timer_deadline = None
        else:
            live.play_timer_deadline = time.monotonic() + max(0.0, float(seconds))
        return self._session_view(live)

    def skip_track(self, session_id: str) -> dict:
        live = self._require_live(session_id)
        for channel in live.mixer.channels:
            renderer = channel.renderer
            skip = getattr(renderer, "skip", None)
            if callable(skip):
                skip(1)
        return self._session_view(live)

    def set_timeline(self, session_id: str, events: list[dict]) -> dict:
        live = self._require_live(session_id)
        cleaned = []
        for event in events:
            master = event.get("master_gain")
            cleaned.append(
                {
                    "t": float(event.get("t", 0.0)),
                    "gains": {str(key): float(value) for key, value in dict(event.get("gains") or {}).items()},
                    "master_gain": None if master is None else float(master),
                    "stop": bool(event.get("stop", False)),
                }
            )
        live.timeline = cleaned
        with self._db() as session:
            previous = list(session.scalars(select(AutomationTimeline).where(AutomationTimeline.session_id == session_id)))
            for row in previous:
                session.delete(row)
            session.flush()
            timeline = AutomationTimeline(id=f"tl_{session_id}", name=live.name, session_id=session_id)
            session.add(timeline)
            session.flush()
            for index, event in enumerate(cleaned):
                session.add(
                    TimelineEvent(
                        id=f"tev_{session_id}_{index}",
                        timeline_id=timeline.id,
                        t_seconds=event["t"],
                        gains=event["gains"],
                        master_gain=event["master_gain"],
                        stop=event["stop"],
                    )
                )
        return self._session_view(live)

    def set_volume(self, entity_id: str, volume: float) -> dict:
        limited = min(float(volume), self._max_volume())
        try:
            self.ha.set_volume(entity_id, limited)
        except DeviceError as exc:
            raise ApiError(409, exc.code, exc.detail) from exc
        return {"entity_id": entity_id, "volume": limited}

    def emergency_stop(self) -> dict:
        for live in self.live.values():
            live.mixer.master_muted = True
            if live.state not in {"STOPPED", "STOPPING"}:
                live.request_stop(0.3)
        return {"stopped": True}

    def upload_asset(self, filename: str, data: bytes) -> dict:
        if len(data) > self.settings.max_upload_bytes:
            raise ApiError(413, "too_large", "file is too large")
        extension = Path(filename).suffix.lower().lstrip(".")
        if extension not in ALLOWED_EXTENSIONS:
            raise ApiError(422, "bad_type", "unsupported audio extension")
        digest = hashlib.sha256(data).hexdigest()
        with self._db() as session:
            existing = session.scalar(select(AudioAsset).where(AudioAsset.sha256 == digest))
            if existing is not None:
                return self._asset_dict(existing)
            used = sum(row.bytes_size for row in session.scalars(select(AudioAsset)))
            settings = session.get(UserSettings, 1)
            quota = settings.storage_quota_bytes if settings else 2_000_000_000
            if used + len(data) > quota:
                raise ApiError(413, "quota", "storage quota exceeded")
        target = self.library / f"{digest}.{extension}"
        target.write_bytes(data)
        try:
            info = probe(target)
            decode_to_stereo(target)
        except DecodeError as exc:
            target.unlink(missing_ok=True)
            raise ApiError(422, "bad_audio", str(exc)[:300]) from exc
        duration = float(info.get("duration") or 0.0)
        asset = AudioAsset(
            id=new_id("asset"),
            original_name=clean_text(Path(filename).name, 240),
            stored_name=target.name,
            sha256=digest,
            media_format=extension,
            duration_seconds=duration,
            sample_rate=int(float(info.get("sample_rate") or 0)),
            channels=int(info.get("channels") or 0),
            origin="user",
            bytes_size=len(data),
        )
        with self._db() as session:
            session.add(asset)
            session.flush()
            return self._asset_dict(asset)

    def list_assets(self) -> list[dict]:
        with self._db() as session:
            return [self._asset_dict(row) for row in session.scalars(select(AudioAsset))]

    def delete_asset(self, asset_id: str) -> None:
        with self._db() as session:
            row = session.get(AudioAsset, asset_id)
            if row is None:
                raise ApiError(404, "not_found", "asset not found")
            path = self.library / row.stored_name
            session.delete(row)
        path.unlink(missing_ok=True)
        self._pcm_cache.pop(asset_id, None)

    def edit_asset(self, asset_id: str, operations: dict) -> dict:
        with self._db() as session:
            row = session.get(AudioAsset, asset_id)
            if row is None:
                raise ApiError(404, "not_found", "asset not found")
            source = self.library / row.stored_name
            name = row.original_name
        audio = self._cached_pcm(asset_id, source)
        if operations.get("remove_dc"):
            audio = remove_dc(audio)
        if "trim_start" in operations or "trim_end" in operations:
            audio = trim(audio, float(operations.get("trim_start", 0.0)), operations.get("trim_end"))
        if operations.get("fade_seconds"):
            audio = apply_fades(audio, float(operations["fade_seconds"]))
        if operations.get("normalize"):
            audio = normalize_peak(audio)
        if operations.get("loop_seconds"):
            audio = loopify(audio, float(operations["loop_seconds"]))
        raw = _wav_bytes(audio)
        return self.upload_asset(f"{Path(name).stem}-edit.wav", raw)

    def export_document(self) -> dict:
        with self._db() as session:
            sources = {}
            for row in session.scalars(select(SoundSource)):
                sources[row.id] = self._source_dict(row)
            presets = {item["id"]: item for item in [self._preset_dict(session, row) for row in session.scalars(select(Preset))]}
        return {"schema_version": 1, "sources": sources, "presets": presets}

    def import_document(self, document: dict, apply: bool) -> dict:
        if document.get("schema_version") != 1:
            raise ApiError(422, "bad_schema", "schema_version must be 1")
        plan = {"sources": list(document.get("sources", {})), "presets": list(document.get("presets", {}))}
        if not apply:
            return {"preview": plan}
        created = []
        with self._db() as session:
            for key, payload in document.get("sources", {}).items():
                if session.get(SoundSource, key) is not None:
                    continue
                row = SoundSource(
                    id=clean_text(key, 64) or new_id("src"),
                    name=clean_text(payload.get("name", key)),
                    name_en=clean_text(payload.get("name_en", "")),
                    type=payload.get("type", "procedural"),
                    category_id=payload.get("category_id"),
                    icon=clean_text(payload.get("icon", "music"), 80),
                    description=clean_text(payload.get("description", ""), 500),
                    origin="user",
                    config=payload.get("config") or {"recipe": payload.get("recipe", {})},
                )
                self._validate_source(session, row, payload)
                session.add(row)
                created.append(row.id)
            session.flush()
        return {"created": created}

    def import_zip(self, payload: bytes, apply: bool) -> dict:
        try:
            archive = validate_zip(payload)
        except PackageError as exc:
            raise ApiError(422, "bad_package", str(exc)) from exc
        names = archive.namelist()
        return {"files": names, "applied": False if not apply else True, "count": len(names)}

    def attributions(self) -> list[dict]:
        with self._db() as session:
            licenses = {row.id: row for row in session.scalars(select(LicenseRecord))}
            rows = []
            for source in session.scalars(select(SoundSource)):
                license_row = licenses.get(source.license_id or "")
                rows.append(
                    {
                        "source_id": source.id,
                        "name": source.name,
                        "author": license_row.author if license_row else "",
                        "origin": license_row.origin if license_row else source.origin,
                        "url": license_row.url if license_row else "",
                        "license": license_row.license if license_row else "",
                        "attribution_required": bool(license_row.attribution_required) if license_row else False,
                        "sha256": source.content_sha256,
                        "format": source.type,
                        "duration": None,
                        "source_type": source.type,
                    }
                )
            return rows

    def update_settings(self, payload: dict) -> dict:
        with self._db() as session:
            row = self._ensure_settings(session)
            for field in ("announced_base_url", "bitrate_kbps", "channels", "max_device_volume", "resume_on_start", "language", "limiter_ceiling_dbfs"):
                if field in payload and payload[field] is not None:
                    setattr(row, field, payload[field])
            session.flush()
            saved = self._settings_dict(row)
        if "bitrate_kbps" in payload and payload["bitrate_kbps"] is not None:
            for live in self.live.values():
                if live.encoder is not None and live.state in {"PLAYING", "DEGRADED", "RECONNECTING", "STARTING"}:
                    live.replace_encoder(int(payload["bitrate_kbps"]))
        return saved

    def read_settings(self) -> dict:
        with self._db() as session:
            return self._settings_dict(self._ensure_settings(session))

    def ensure_stream_server(self) -> None:
        if self._server is not None:
            return
        server, thread = serve_in_thread(self.registry, self.settings.stream_host, self.settings.stream_port)
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        if not server.started:
            raise ApiError(500, "stream_bind", "the stream server did not start")
        self._server = server
        self._server_thread = thread

    def _new_live(self, session_id: str, name: str) -> LiveSession:
        ceiling = -3.0
        return LiveSession(session_id, name, ceiling_dbfs=ceiling)

    def _load_sessions(self, session: Session) -> None:
        rows = list(session.scalars(select(SessionRow)))
        if not rows:
            row = SessionRow(id="session_main", name="Dormitorio", master_slider=gain_to_slider(0.15), mix={}, destination_ids=[])
            session.add(row)
            rows = [row]
        resume = self._ensure_settings(session).resume_on_start
        for row in rows:
            live = self._new_live(row.id, row.name)
            live.mixer.master_slider = row.master_slider
            live.destinations = list(row.destination_ids or [])
            live.allow_shared = row.allow_shared_destination
            live.preset_id = row.preset_id
            live.saved_mix = dict(row.mix or {})
            stored = list(
                session.scalars(
                    select(TimelineEvent)
                    .join(AutomationTimeline)
                    .where(AutomationTimeline.session_id == row.id)
                    .order_by(TimelineEvent.t_seconds)
                )
            )
            live.timeline = [
                {
                    "t": item.t_seconds,
                    "gains": dict(item.gains or {}),
                    "master_gain": item.master_gain,
                    "stop": item.stop,
                }
                for item in stored
            ]
            self.live[row.id] = live
            if resume:
                # The flag is explicit. Playback still starts from silence and fades in.
                pass
        self._resume = resume

    def _flag_resume(self) -> bool:
        return bool(getattr(self, "_resume", False))

    def _ensure_settings(self, session: Session) -> UserSettings:
        row = session.get(UserSettings, 1)
        if row is None:
            row = UserSettings(id=1, announced_base_url=self.settings.announced_base_url)
            session.add(row)
            session.flush()
        if self.settings.resume_on_start is not None:
            row.resume_on_start = self.settings.resume_on_start
        if self.settings.max_device_volume is not None:
            row.max_device_volume = self.settings.max_device_volume
        if self.settings.announced_base_url:
            row.announced_base_url = self.settings.announced_base_url
        return row

    def _require_live(self, session_id: str) -> LiveSession:
        live = self.live.get(session_id)
        if live is None:
            raise ApiError(404, "not_found", "session not found")
        return live

    def _require_source(self, session: Session, source_id: str) -> SoundSource:
        row = session.get(SoundSource, source_id)
        if row is None:
            raise ApiError(404, "not_found", "source not found")
        return row

    def _require_session_row(self, session: Session, session_id: str) -> SessionRow:
        row = session.get(SessionRow, session_id)
        if row is None:
            raise ApiError(404, "not_found", "session not found")
        return row

    def _validate_source(self, session: Session, row: SoundSource, payload: dict) -> None:
        if row.type == "composite":
            children = [item.get("source_id") for item in (row.config or {}).get("children", [])]
            graph = self._dependency_graph(session)
            graph[row.id] = [child for child in children if child]
            cycle = find_cycle(graph)
            if cycle:
                raise ApiError(422, "cycle", "composite sources cannot refer to themselves: " + " -> ".join(cycle))
        if row.type == "procedural":
            recipe = (row.config or {}).get("recipe") or row.config or {}
            if recipe.get("generator") == "test_tone":
                return
            if "layers" in recipe:
                build_layers({"layers": []}, seed=1)  # import check only
                return

    def _dependency_graph(self, session: Session) -> dict[str, list[str]]:
        graph: dict[str, list[str]] = {}
        for source in session.scalars(select(SoundSource)):
            config = source.config or {}
            if source.type == "composite":
                graph[source.id] = [item.get("source_id", "") for item in config.get("children", [])]
            elif source.type == "scheduled":
                graph[source.id] = [config.get("source_id", "")]
            else:
                graph[source.id] = []
        return graph

    def _sync_playlist(self, session: Session, row: SoundSource, playlist_payload: dict | None) -> None:
        if row.type != "playlist" or not playlist_payload:
            return
        playlist = session.scalar(select(Playlist).where(Playlist.source_id == row.id))
        if playlist is None:
            playlist = Playlist(id=new_id("pls"), source_id=row.id)
            session.add(playlist)
            session.flush()
        playlist.shuffle = bool(playlist_payload.get("shuffle", False))
        playlist.repeat_mode = playlist_payload.get("repeat", "all")
        playlist.crossfade_seconds = float(playlist_payload.get("crossfade_seconds", 0.0))
        playlist.gap_seconds = float(playlist_payload.get("gap_seconds", 0.0))
        playlist.gap_random_seconds = float(playlist_payload.get("gap_random_seconds", 0.0))
        playlist.normalize = bool(playlist_payload.get("normalize", False))
        playlist.avoid_immediate_repeat = bool(playlist_payload.get("avoid_immediate_repeat", True))
        if "asset_ids" in playlist_payload:
            for existing in list(session.scalars(select(PlaylistItem).where(PlaylistItem.playlist_id == playlist.id))):
                session.delete(existing)
            for position, asset_id in enumerate(playlist_payload["asset_ids"]):
                session.add(
                    PlaylistItem(
                        id=new_id("itm"),
                        playlist_id=playlist.id,
                        asset_id=asset_id,
                        position=position,
                        gain=float(playlist_payload.get("gain", 1.0)),
                        enabled=True,
                    )
                )

    def _arm_mixer(self, session: Session, live: LiveSession, mix: dict) -> None:
        live.mixer.channels.clear()
        live.channels.clear()
        active = [(source_id, item) for source_id, item in mix.items() if item.get("enabled", True)]
        if len(active) > self.settings.max_active_sources:
            raise ApiError(422, "too_many_sources", "too many active sources")
        for source_id, item in mix.items():
            source = session.get(SoundSource, source_id)
            if source is None:
                continue
            renderer = self._build_renderer(session, source, set())
            channel = MixerChannel(
                source_id=source_id,
                renderer=renderer,
                slider=float(item.get("slider", 0.0)),
                muted=bool(item.get("muted", False)),
                solo=bool(item.get("solo", False)),
                enabled=bool(item.get("enabled", True)),
            )
            live.mixer.add(channel)
            live.channels[source_id] = channel

    def _apply_mix_live(self, session: Session, live: LiveSession, mix: dict) -> None:
        seen = set()
        for source_id, item in mix.items():
            seen.add(source_id)
            channel = live.channels.get(source_id)
            if channel is None:
                source = session.get(SoundSource, source_id)
                if source is None:
                    continue
                channel = MixerChannel(source_id, self._build_renderer(session, source, set()))
                live.mixer.add(channel, from_silence=True)
                live.channels[source_id] = channel
            channel.slider = float(item.get("slider", channel.slider))
            channel.muted = bool(item.get("muted", False))
            channel.solo = bool(item.get("solo", False))
            channel.enabled = bool(item.get("enabled", True))
        for source_id, channel in list(live.channels.items()):
            if source_id not in seen:
                channel.slider = 0.0
                channel.enabled = False

    def _build_renderer(self, session: Session, source: SoundSource, stack: set[str]):
        if source.id in stack:
            raise ApiError(422, "cycle", "circular source")
        stack.add(source.id)
        config = source.config or {}
        try:
            if source.type == "procedural":
                recipe = config.get("recipe", config)
                if recipe.get("generator") == "test_tone" or config.get("generator") == "test_tone":
                    spec = recipe if recipe.get("generator") == "test_tone" else config
                    return Tone(float(spec.get("frequency", 440.0)), amplitude=float(spec.get("gain", 0.2)))
                path = bundled_clip(source.id)
                if path is not None:
                    try:
                        audio = self._cached_pcm(f"bundle:{source.id}", path)
                    except DecodeError:
                        audio = None
                    if audio is not None and audio.shape[0] > 0:
                        return LoopPlayer(Clip(source.id, audio), BUNDLED_CROSSFADE_SECONDS)
                seed = int(hashlib.sha256(source.id.encode()).hexdigest()[:8], 16)
                return build_layers(recipe if "layers" in recipe else {"layers": []}, seed=seed)
            if source.type == "recording":
                asset_id = config.get("asset_id")
                if not asset_id:
                    return Tone(0.0, amplitude=0.0)
                clip = self._clip_for_asset(session, asset_id)
                return LoopPlayer(clip, float(config.get("crossfade_seconds", 0.02)))
            if source.type == "playlist":
                playlist = session.scalar(select(Playlist).where(Playlist.source_id == source.id))
                clips: list[Clip] = []
                if playlist is not None:
                    items = session.scalars(
                        select(PlaylistItem).where(PlaylistItem.playlist_id == playlist.id).order_by(PlaylistItem.position)
                    )
                    for item in items:
                        if not item.enabled:
                            continue
                        asset = session.get(AudioAsset, item.asset_id)
                        if asset is None:
                            continue
                        audio = self._cached_pcm(asset.id, self.library / asset.stored_name)
                        start = int(item.trim_start * SAMPLE_RATE)
                        end = None if item.trim_end is None else int(item.trim_end * SAMPLE_RATE)
                        clips.append(Clip(asset.id, audio, gain=item.gain, trim_start=start, trim_end=end, enabled=True))
                    settings = PlaylistSettings(
                        shuffle=playlist.shuffle,
                        repeat=playlist.repeat_mode,
                        crossfade_seconds=playlist.crossfade_seconds,
                        gap_seconds=playlist.gap_seconds,
                        gap_random_seconds=playlist.gap_random_seconds,
                        normalize=playlist.normalize,
                        avoid_immediate_repeat=playlist.avoid_immediate_repeat,
                    )
                else:
                    settings = PlaylistSettings()
                return PlaylistPlayer(clips, settings, seed=1)
            if source.type == "composite":
                children = []
                for child in config.get("children", []):
                    other = session.get(SoundSource, child.get("source_id"))
                    if other is None:
                        continue
                    children.append((self._build_renderer(session, other, stack), float(child.get("gain", 1.0))))
                return CompositePlayer(children)
            if source.type == "scheduled":
                other = session.get(SoundSource, config.get("source_id"))
                if other is None:
                    return Tone(0.0, amplitude=0.0)
                return ScheduledPlayer(
                    self._build_renderer(session, other, stack),
                    float(config.get("on_seconds", 5.0)),
                    float(config.get("off_seconds", 5.0)),
                )
            return Tone(0.0, amplitude=0.0)
        finally:
            stack.discard(source.id)

    def _clip_for_asset(self, session: Session, asset_id: str) -> Clip:
        asset = session.get(AudioAsset, asset_id)
        if asset is None:
            return Clip(asset_id, np.zeros((0, 2), dtype=np.float32))
        audio = self._cached_pcm(asset.id, self.library / asset.stored_name)
        return Clip(asset.id, audio)

    def _cached_pcm(self, key: str, path: Path) -> np.ndarray:
        cached = self._pcm_cache.get(key)
        if cached is not None:
            return cached
        audio = decode_to_stereo(path)
        if len(self._pcm_cache) > 8:
            self._pcm_cache.pop(next(iter(self._pcm_cache)))
        self._pcm_cache[key] = audio
        return audio

    def _refresh_live_source(self, source_id: str) -> None:
        for live in self.live.values():
            if source_id not in live.channels:
                continue
            if live.state not in {"PLAYING", "DEGRADED", "RECONNECTING", "STARTING"}:
                continue
            with self._db() as session:
                source = session.get(SoundSource, source_id)
                if source is None:
                    continue
                live.channels[source_id].renderer = self._build_renderer(session, source, set())

    def _check_destination_conflicts(self, live: LiveSession) -> None:
        owners = self._owners()
        for entity_id in live.destinations:
            owner = owners.get(entity_id)
            if owner and owner != live.id and not live.allow_shared:
                raise ApiError(409, "destination_busy", f"{entity_id} is used by another session")

    def _owners(self) -> dict[str, str]:
        owners = {}
        for other in self.live.values():
            if other.state in {"STOPPED", "ERROR"}:
                continue
            for entity_id in other.destinations:
                owners[entity_id] = other.id
        return owners

    def _save_destinations(self, live: LiveSession) -> None:
        with self._db() as session:
            row = session.get(SessionRow, live.id)
            if row is not None:
                row.destination_ids = list(live.destinations)

    def _stop_destinations(self, destinations: list[str]) -> None:
        for entity_id in destinations:
            try:
                self.ha.stop(entity_id)
            except Exception:
                continue

    def _bitrate(self) -> int:
        with self._db() as session:
            settings = self._ensure_settings(session)
            return int(settings.bitrate_kbps)

    def _max_volume(self) -> float:
        with self._db() as session:
            settings = self._ensure_settings(session)
            return float(settings.max_device_volume)

    def _session_view(self, live: LiveSession) -> dict:
        view = live.public_state()
        view["stream_url"] = live.stream_url() if live.stream_base else ""
        return view

    def _category_dict(self, row: Category) -> dict:
        return {"id": row.id, "name": row.name, "name_en": row.name_en, "icon": row.icon, "origin": row.origin, "sort_order": row.sort_order}

    def _source_dict(self, row: SoundSource) -> dict:
        return {
            "id": row.id,
            "name": row.name,
            "name_en": row.name_en,
            "type": row.type,
            "category_id": row.category_id,
            "icon": row.icon,
            "description": row.description,
            "description_en": row.description_en,
            "favorite": row.favorite,
            "origin": row.origin,
            "customized": row.customized,
            "config": row.config,
            "sort_order": row.sort_order,
            "sha256": row.content_sha256,
        }

    def _preset_dict(self, session: Session, row: Preset) -> dict:
        items = session.scalars(select(PresetSource).where(PresetSource.preset_id == row.id)).all()
        return {
            "id": row.id,
            "name": row.name,
            "name_en": row.name_en,
            "description": row.description,
            "description_en": row.description_en,
            "icon": row.icon,
            "origin": row.origin,
            "master_gain": row.master_gain,
            "duration_seconds": row.duration_seconds,
            "fade_seconds": row.fade_seconds,
            "sources": [{"source_id": item.source_id, "gain": item.gain} for item in items],
        }

    def _asset_dict(self, row: AudioAsset) -> dict:
        return {
            "id": row.id,
            "name": row.original_name,
            "sha256": row.sha256,
            "format": row.media_format,
            "duration_seconds": row.duration_seconds,
            "sample_rate": row.sample_rate,
            "channels": row.channels,
            "bytes": row.bytes_size,
            "origin": row.origin,
        }

    def _settings_dict(self, row: UserSettings) -> dict:
        return {
            "announced_base_url": row.announced_base_url,
            "bitrate_kbps": row.bitrate_kbps,
            "channels": row.channels,
            "max_device_volume": row.max_device_volume,
            "resume_on_start": row.resume_on_start,
            "language": row.language,
            "limiter_ceiling_dbfs": row.limiter_ceiling_dbfs,
            "storage_quota_bytes": row.storage_quota_bytes,
        }


def _wav_bytes(audio: np.ndarray) -> bytes:
    import io

    clipped = np.clip(audio, -1.0, 1.0)
    frames = (clipped * 32767.0).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(frames.tobytes())
    return buffer.getvalue()

