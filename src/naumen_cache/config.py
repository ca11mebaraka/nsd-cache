from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class SettingsError(RuntimeError):
    """Scheduler configuration could not be read or written."""


class SchedulerSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    enabled: bool = False
    interval_seconds: int = Field(default=300, ge=10, le=86_400)


@dataclass(frozen=True)
class Config:
    data_dir: Path
    source: Literal["none", "mock"] = "none"
    web_dir: Path | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "cache.sqlite3"

    @property
    def token_path(self) -> Path:
        return self.data_dir / "access.token"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def settings_path(self) -> Path:
        return self.data_dir / "scheduler.json"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "audit.log"

    @property
    def assets(self) -> Path:
        if self.web_dir is not None:
            return self.web_dir
        packaged = Path(__file__).parent / "web"
        if (packaged / "index.html").is_file():
            return packaged
        return Path("frontend/dist")

    def read_settings(self) -> SchedulerSettings:
        try:
            return SchedulerSettings.model_validate_json(
                self.settings_path.read_text(encoding="utf-8")
            )
        except FileNotFoundError:
            return SchedulerSettings()
        except (OSError, ValidationError) as exc:
            raise SettingsError("invalid scheduler settings file") from exc

    def write_settings(self, settings: SchedulerSettings) -> None:
        temporary = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.data_dir, delete=False
            ) as file:
                temporary = Path(file.name)
                json.dump(settings.model_dump(), file)
                file.write("\n")
            temporary.replace(self.settings_path)
        except OSError as exc:
            raise SettingsError("scheduler settings could not be saved") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
