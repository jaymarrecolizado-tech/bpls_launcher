"""The record stored for each portal login."""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field


@dataclass
class LoginRecord:
    name: str
    link: str
    category: str = ""
    username: str = ""
    password: str = ""
    notes: str = ""
    municipality: str = ""
    province: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LoginRecord":
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})

    def touch(self) -> None:
        self.updated_at = time.time()

    @property
    def has_credentials(self) -> bool:
        return bool(self.username or self.password)
