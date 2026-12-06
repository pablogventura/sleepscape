"""Insert the factory catalog without touching customized or user rows unless reset."""

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from sleepscape.catalog.factory import PROCEDURAL_LICENSE, factory_categories, factory_presets, factory_sources
from sleepscape.catalog.third_party import license_records
from sleepscape.persistence.models import (
    CatalogPackage,
    Category,
    LicenseRecord,
    Preset,
    PresetSource,
    SoundSource,
)


def _sha(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(raw).hexdigest()


def seed_factory(session: Session, reset: bool = False) -> None:
    for item in [PROCEDURAL_LICENSE, *license_records()]:
        license_row = session.get(LicenseRecord, item["id"])
        if license_row is None:
            session.add(LicenseRecord(**item))
        else:
            for key, value in item.items():
                if key != "id":
                    setattr(license_row, key, value)
    for item in factory_categories():
        row = session.get(Category, item["id"])
        if row is None:
            session.add(Category(**item))
        elif reset or row.origin == "factory":
            row.name = item["name"]
            row.name_en = item["name_en"]
            row.icon = item["icon"]
            row.sort_order = item["sort_order"]
    for item in factory_sources():
        recipe = item["recipe"]
        source_row = session.get(SoundSource, item["id"])
        fields = dict(
            name=item["name"],
            name_en=item["name_en"],
            type="procedural",
            category_id=item["category_id"],
            icon=item["icon"],
            description=item["description"],
            description_en=item["description_en"],
            origin="factory",
            factory_key=item["id"],
            config={"recipe": recipe},
            sort_order=item["sort_order"],
            license_id=item["license_id"],
            content_sha256=_sha(recipe),
        )
        if source_row is None:
            session.add(SoundSource(id=item["id"], customized=False, favorite=False, **fields))
        elif reset or (source_row.origin == "factory" and not source_row.customized):
            for key, value in fields.items():
                setattr(source_row, key, value)
            if reset:
                source_row.customized = False
    for item in factory_presets():
        preset = session.get(Preset, item["id"])
        if preset is None or reset or preset.origin == "factory":
            if preset is None:
                preset = Preset(id=item["id"], origin="factory", factory_key=item["id"])
                session.add(preset)
            preset.name = item["name"]
            preset.name_en = item["name_en"]
            preset.description = item["description"]
            preset.description_en = item["description_en"]
            preset.icon = item["icon"]
            preset.master_gain = item["master_gain"]
            preset.fade_seconds = 3.0
            preset.origin = "factory"
            preset.factory_key = item["id"]
            session.flush()
            for existing in list(session.scalars(select(PresetSource).where(PresetSource.preset_id == preset.id))):
                session.delete(existing)
            for index, source in enumerate(item["sources"]):
                session.add(
                    PresetSource(
                        id=f"{preset.id}_{index}",
                        preset_id=preset.id,
                        source_id=source["source_id"],
                        gain=source["gain"],
                    )
                )
    if session.get(CatalogPackage, "pkg_factory") is None:
        session.add(CatalogPackage(id="pkg_factory", name="SleepScape factory", version="1", origin="factory"))
