from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Diagnostic:
    level: str  # 'error' | 'warning'
    message: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)
