from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ParseContext:
    source_path: Path
    hand_start_line: int
    hero_name: str | None = None
    hero_seat: int | None = None
    site_name: str | None = None
    network_name: str | None = None
    currency: str | None = None
    spec_version: str = "1.4.7"
    internal_version: str = "1.0.0"


@dataclass(frozen=True)
class ParseConfig:
    input_paths: list[Path]
    output_path: Path
    output_format: str = "jsonl"
    errors_path: Path | None = None
    hero_name: str | None = None
    hero_seat: int | None = None
    site_name: str | None = None
    network_name: str | None = None
    currency: str | None = None
    spec_version: str = "1.4.7"
    internal_version: str = "1.0.0"
    show_progress: bool = False
    progress_update_interval_seconds: float = 0.5


@dataclass(frozen=True)
class ParseErrorRecord:
    input_file: str
    hand_number: str | None
    error_code: str
    message: str
    line_number: int | None
    raw_excerpt: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "input_file": self.input_file,
            "hand_number": self.hand_number,
            "error_code": self.error_code,
            "message": self.message,
            "line_number": self.line_number,
            "raw_excerpt": self.raw_excerpt,
        }


@dataclass(frozen=True)
class ParseResult:
    success: bool
    hand_number: str | None
    ohh_object: dict[str, Any] | None = None
    error: ParseErrorRecord | None = None


@dataclass
class ParseRunSummary:
    files_processed: int = 0
    hands_seen: int = 0
    hands_written: int = 0
    hands_failed: int = 0
    error_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def add_error(self, code: str) -> None:
        self.error_counts[code] = self.error_counts.get(code, 0) + 1

    def as_dict(self) -> dict[str, Any]:
        return {
            "files_processed": self.files_processed,
            "hands_seen": self.hands_seen,
            "hands_written": self.hands_written,
            "hands_failed": self.hands_failed,
            "error_counts": dict(self.error_counts),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class PlayerState:
    id: int
    seat: int
    name: str
    starting_stack: Decimal


@dataclass(frozen=True)
class ActionState:
    player_id: int
    action: str
    amount: Decimal | None
    is_allin: bool
    cards: list[str] | None
    line_number: int


@dataclass
class RoundState:
    street: str
    cards: list[str]
    actions: list[ActionState] = field(default_factory=list)


@dataclass
class ParsedHand:
    game_number: str
    start_date_utc: str
    table_name: str
    table_size: int
    dealer_seat: int
    small_blind_amount: Decimal
    big_blind_amount: Decimal
    ante_amount: Decimal | None
    players: list[PlayerState]
    rounds: list[RoundState]
    pot_snapshots: dict[int, dict[str, Decimal | None]]
    collected_wins: dict[int, list[tuple[int, Decimal]]]
    summary_total_amount: Decimal | None
    summary_total_rake: Decimal | None
    summary_wins: list[tuple[int, Decimal]]
    header_game_type: str
    header_bet_limit: str
