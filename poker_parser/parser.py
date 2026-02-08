from __future__ import annotations

import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TextIO
from typing import Iterator

from .models import (
    ActionState,
    ParseConfig,
    ParseContext,
    ParseErrorRecord,
    ParseResult,
    ParseRunSummary,
    ParsedHand,
    PlayerState,
    RoundState,
)
from .ohh_mapper import build_ohh
from .validator import validate_ohh, ValidationException
from .writer import ErrorWriter, HandWriter


HEADER_RE = re.compile(
    r"^Hand #(?P<game>\d+) - (?P<variant>.+?) - "
    r"\$(?P<sb>\d+(?:\.\d+)?)/\$(?P<bb>\d+(?:\.\d+)?) - "
    r"(?P<start>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) UTC$"
)
VARIANT_RE = re.compile(r"^(?P<game_type>[A-Za-z]+) \((?P<bet_limit>[^)]+)\)$")
TABLE_RE = re.compile(
    r"^(?P<table_name>.+?) (?P<table_size>\d+)-max Seat #(?P<button>\d+) is the button$"
)
SEAT_RE = re.compile(r"^Seat (?P<seat>\d+): (?P<name>.+?) \(\$(?P<stack>\d+(?:\.\d+)?)\)$")

FLOP_RE = re.compile(r"^\*\*\* FLOP \*\*\* \[(?P<cards>[^\]]+)\]$")
TURN_RE = re.compile(r"^\*\*\* TURN \*\*\* \[[^\]]+\] \[(?P<cards>[^\]]+)\]$")
RIVER_RE = re.compile(r"^\*\*\* RIVER \*\*\* \[[^\]]+\] \[(?P<cards>[^\]]+)\]$")

POST_SB_RE = re.compile(
    r"^(?P<name>.+?) posts the small blind \$(?P<amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$"
)
POST_BB_RE = re.compile(
    r"^(?P<name>.+?) posts the big blind \$(?P<amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$"
)
POST_ANTE_RE = re.compile(
    r"^(?P<name>.+?) posts ante \$(?P<amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$"
)
POST_DEAD_RE = re.compile(
    r"^(?P<name>.+?) posts dead \$(?P<amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$"
)
POST_GENERIC_RE = re.compile(
    r"^(?P<name>.+?) posts \$(?P<amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$"
)
FOLD_RE = re.compile(r"^(?P<name>.+?) folds$")
CHECK_RE = re.compile(r"^(?P<name>.+?) checks$")
CALL_RE = re.compile(r"^(?P<name>.+?) calls \$(?P<amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$")
BET_RE = re.compile(r"^(?P<name>.+?) bets \$(?P<amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$")
RAISE_RE = re.compile(
    r"^(?P<name>.+?) raises \$(?P<amount>\d+(?:\.\d+)?) to "
    r"\$(?P<to_amount>\d+(?:\.\d+)?)(?P<allin> and is all-in)?$"
)
SHOW_RE = re.compile(r"^(?P<name>.+?):? shows \[(?P<cards>[^\]]+)\]$")
MUCK_RE = re.compile(r"^(?P<name>.+?):? mucks(?: \[(?P<cards>[^\]]+)\])?$")
DOES_NOT_SHOW_RE = re.compile(r"^(?P<name>.+?) does not show$")
UNCALLED_RE = re.compile(r"^Uncalled bet \(\$(?P<amount>\d+(?:\.\d+)?)\) returned to (?P<name>.+)$")

MAIN_POT_RE = re.compile(
    r"^Main pot \$(?P<amount>\d+(?:\.\d+)?) \| Rake \$(?P<rake>\d+(?:\.\d+)?)"
    r"(?: \| Jackpot \$(?P<jackpot>\d+(?:\.\d+)?))?$"
)
SIDE_POT_RE = re.compile(
    r"^Side pot \((?P<number>\d+)\) \$(?P<amount>\d+(?:\.\d+)?) \| Rake \$(?P<rake>\d+(?:\.\d+)?)"
    r"(?: \| Jackpot \$(?P<jackpot>\d+(?:\.\d+)?))?$"
)
TOTAL_POT_RE = re.compile(
    r"^Total pot \$(?P<amount>\d+(?:\.\d+)?) \| Rake \$(?P<rake>\d+(?:\.\d+)?)"
    r"(?: \| Jackpot \$(?P<jackpot>\d+(?:\.\d+)?))?$"
)
COLLECTED_RE = re.compile(
    r"^(?P<name>.+?) collected \$(?P<amount>\d+(?:\.\d+)?) from (?P<pot>main pot|side pot-(?P<side>\d+))$"
)
SUMMARY_SEAT_RE = re.compile(r"^Seat (?P<seat>\d+): (?P<text>.+)$")
SUMMARY_WON_RE = re.compile(r"\bwon \$(?P<amount>\d+(?:\.\d+)?)\b")

HAND_NUMBER_PREFIX_RE = re.compile(r"^Hand #(?P<game>\d+)")


class ParseException(Exception):
    def __init__(self, code: str, message: str, line_number: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.line_number = line_number


@dataclass(frozen=True)
class _HandBlock:
    start_line: int
    text: str
    end_byte_offset: int


def parse_hand(raw_hand: str, context: ParseContext) -> ParseResult:
    hand_number = _extract_hand_number(raw_hand)
    try:
        parsed = _parse_hand_block(raw_hand)
        ohh_object = build_ohh(parsed, context)
        validate_ohh(ohh_object["ohh"])
        return ParseResult(success=True, hand_number=parsed.game_number, ohh_object=ohh_object)
    except ValidationException as exc:
        error = ParseErrorRecord(
            input_file=context.source_path.name,
            hand_number=hand_number,
            error_code="VALIDATION_ERROR",
            message=str(exc),
            line_number=None,
            raw_excerpt=_excerpt(raw_hand),
        )
        return ParseResult(success=False, hand_number=hand_number, error=error)
    except ParseException as exc:
        absolute_line = (
            context.hand_start_line + exc.line_number - 1 if exc.line_number is not None else None
        )
        error = ParseErrorRecord(
            input_file=context.source_path.name,
            hand_number=hand_number,
            error_code=exc.code,
            message=exc.message,
            line_number=absolute_line,
            raw_excerpt=_excerpt(raw_hand),
        )
        return ParseResult(success=False, hand_number=hand_number, error=error)


def parse_files(paths: list[Path], config: ParseConfig) -> ParseRunSummary:
    summary = ParseRunSummary(files_processed=len(paths))
    errors_path = config.errors_path or Path(f"{config.output_path}.errors.jsonl")
    total_bytes = sum(path.stat().st_size for path in paths if path.is_file())
    processed_bytes_so_far = 0
    progress_printer = _ProgressPrinter(
        enabled=config.show_progress,
        update_interval_seconds=config.progress_update_interval_seconds,
    )
    progress_printer.maybe_render(
        processed_bytes=0,
        total_bytes=total_bytes,
        file_index=0,
        total_files=len(paths),
        file_name="starting",
        hands_seen=0,
        hands_written=0,
        hands_failed=0,
        force=True,
    )

    if config.site_name is None:
        summary.warnings.append("site_name not provided; defaulting to 'Unknown Site'.")
    if config.network_name is None:
        summary.warnings.append("network_name not provided; defaulting to 'Winning Poker Network'.")
    if config.currency is None:
        summary.warnings.append(
            "currency not provided; inferring from filename token (fallback USD)."
        )

    with HandWriter(config.output_path, config.output_format) as hand_writer, ErrorWriter(
        errors_path
    ) as error_writer:
        for file_index, path in enumerate(paths, start=1):
            file_size = path.stat().st_size if path.is_file() else 0
            currency = _resolve_currency(config.currency, path)
            for block in _iter_hand_blocks(path):
                summary.hands_seen += 1
                context = ParseContext(
                    source_path=path,
                    hand_start_line=block.start_line,
                    hero_name=config.hero_name,
                    hero_seat=config.hero_seat,
                    site_name=config.site_name,
                    network_name=config.network_name,
                    currency=currency,
                    spec_version=config.spec_version,
                    internal_version=config.internal_version,
                )
                result = parse_hand(block.text, context)
                if result.success and result.ohh_object is not None:
                    hand_writer.write(result.ohh_object)
                    summary.hands_written += 1
                    continue

                summary.hands_failed += 1
                if result.error is not None:
                    summary.add_error(result.error.error_code)
                    error_writer.write(result.error)
                else:
                    generic_error = ParseErrorRecord(
                        input_file=path.name,
                        hand_number=result.hand_number,
                        error_code="UNKNOWN_ERROR",
                        message="unknown parser failure",
                        line_number=None,
                        raw_excerpt=_excerpt(block.text),
                    )
                    summary.add_error(generic_error.error_code)
                    error_writer.write(generic_error)

                progress_printer.maybe_render(
                    processed_bytes=min(processed_bytes_so_far + block.end_byte_offset, total_bytes),
                    total_bytes=total_bytes,
                    file_index=file_index,
                    total_files=len(paths),
                    file_name=path.name,
                    hands_seen=summary.hands_seen,
                    hands_written=summary.hands_written,
                    hands_failed=summary.hands_failed,
                )

            processed_bytes_so_far += file_size
            progress_printer.maybe_render(
                processed_bytes=min(processed_bytes_so_far, total_bytes),
                total_bytes=total_bytes,
                file_index=file_index,
                total_files=len(paths),
                file_name=path.name,
                hands_seen=summary.hands_seen,
                hands_written=summary.hands_written,
                hands_failed=summary.hands_failed,
                force=True,
            )

    progress_printer.finish()
    return summary


def _resolve_currency(config_currency: str | None, path: Path) -> str:
    if config_currency:
        return config_currency
    match = re.search(r"_([A-Z]{3})_", path.name)
    if match:
        return match.group(1)
    return "USD"


def _iter_hand_blocks(path: Path) -> Iterator[_HandBlock]:
    current_lines: list[str] = []
    current_start = 0
    bytes_read = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            line_bytes = len(raw_line.encode("utf-8", errors="replace"))
            bytes_read += line_bytes
            line = raw_line.rstrip("\n").rstrip("\r")
            if line.startswith("Hand #"):
                if current_lines:
                    yield _HandBlock(
                        start_line=current_start,
                        text="\n".join(current_lines),
                        end_byte_offset=bytes_read - line_bytes,
                    )
                current_start = line_number
                current_lines = [line]
            elif current_lines:
                current_lines.append(line)
        if current_lines:
            yield _HandBlock(
                start_line=current_start,
                text="\n".join(current_lines),
                end_byte_offset=bytes_read,
            )


def _parse_hand_block(raw_hand: str) -> ParsedHand:
    lines = [line.rstrip("\r") for line in raw_hand.splitlines()]
    if not lines:
        raise ParseException("EMPTY_HAND", "empty hand block", 1)

    header_match = HEADER_RE.match(lines[0])
    if not header_match:
        raise ParseException("BAD_HEADER", f"invalid header line: {lines[0]}", 1)

    game_number = header_match.group("game")
    variant = header_match.group("variant")
    small_blind_amount = _to_decimal(header_match.group("sb"), line_number=1)
    big_blind_amount = _to_decimal(header_match.group("bb"), line_number=1)
    start_date_utc = _to_iso_utc(header_match.group("start"), line_number=1)

    variant_match = VARIANT_RE.match(variant)
    if not variant_match:
        raise ParseException("BAD_VARIANT", f"unsupported game variant: {variant}", 1)
    game_type = variant_match.group("game_type")
    bet_limit = variant_match.group("bet_limit")

    if len(lines) < 2:
        raise ParseException("MISSING_TABLE_LINE", "missing table line", 2)
    table_match = TABLE_RE.match(lines[1])
    if not table_match:
        raise ParseException("BAD_TABLE_LINE", f"invalid table line: {lines[1]}", 2)

    table_name = table_match.group("table_name")
    table_size = int(table_match.group("table_size"))
    dealer_seat = int(table_match.group("button"))

    idx = 2
    raw_seats: list[tuple[int, str, Decimal]] = []
    while idx < len(lines):
        seat_match = SEAT_RE.match(lines[idx])
        if not seat_match:
            break
        raw_seats.append(
            (
                int(seat_match.group("seat")),
                seat_match.group("name"),
                _to_decimal(seat_match.group("stack"), line_number=idx + 1),
            )
        )
        idx += 1
    if not raw_seats:
        raise ParseException("NO_SEATS", "no seat records found", idx + 1)

    raw_seats_sorted = sorted(raw_seats, key=lambda item: item[0])
    players: list[PlayerState] = [
        PlayerState(id=player_id, seat=seat, name=name, starting_stack=stack)
        for player_id, (seat, name, stack) in enumerate(raw_seats_sorted)
    ]
    seat_to_player_id = {player.seat: player.id for player in players}
    name_to_player_id = {player.name: player.id for player in players}

    rounds: list[RoundState] = [RoundState(street="Preflop", cards=[])]
    current_round_idx = 0
    in_summary = False

    ante_amount: Decimal | None = None
    pot_snapshots: dict[int, dict[str, Decimal | None]] = {}
    collected_wins: dict[int, list[tuple[int, Decimal]]] = defaultdict(list)
    summary_total_amount: Decimal | None = None
    summary_total_rake: Decimal | None = None
    summary_wins: list[tuple[int, Decimal]] = []

    for line_idx in range(idx, len(lines)):
        line_number = line_idx + 1
        line = lines[line_idx].strip()
        if not line:
            continue

        if line == "*** SUMMARY ***":
            in_summary = True
            continue
        if line == "*** HOLE CARDS ***":
            current_round_idx = _ensure_preflop_round(rounds)
            in_summary = False
            continue
        if line == "*** SHOW DOWN ***":
            current_round_idx = _add_round(rounds, "Showdown", [])
            in_summary = False
            continue
        if (flop_match := FLOP_RE.match(line)) is not None:
            cards = _parse_cards(flop_match.group("cards"), line_number)
            current_round_idx = _add_round(rounds, "Flop", cards)
            in_summary = False
            continue
        if (turn_match := TURN_RE.match(line)) is not None:
            cards = _parse_cards(turn_match.group("cards"), line_number)
            current_round_idx = _add_round(rounds, "Turn", cards)
            in_summary = False
            continue
        if (river_match := RIVER_RE.match(line)) is not None:
            cards = _parse_cards(river_match.group("cards"), line_number)
            current_round_idx = _add_round(rounds, "River", cards)
            in_summary = False
            continue

        if in_summary:
            if (total_match := TOTAL_POT_RE.match(line)) is not None:
                summary_total_amount = _to_decimal(total_match.group("amount"), line_number)
                summary_total_rake = _to_decimal(total_match.group("rake"), line_number)
                continue
            if (seat_summary_match := SUMMARY_SEAT_RE.match(line)) is not None:
                seat = int(seat_summary_match.group("seat"))
                text = seat_summary_match.group("text")
                won_match = SUMMARY_WON_RE.search(text)
                if won_match and seat in seat_to_player_id:
                    summary_wins.append(
                        (
                            seat_to_player_id[seat],
                            _to_decimal(won_match.group("amount"), line_number),
                        )
                    )
                continue
            continue

        if (main_pot_match := MAIN_POT_RE.match(line)) is not None:
            pot_snapshots[0] = {
                "amount": _to_decimal(main_pot_match.group("amount"), line_number),
                "rake": _to_decimal(main_pot_match.group("rake"), line_number),
                "jackpot": _optional_decimal(main_pot_match.group("jackpot"), line_number),
            }
            continue
        if (side_pot_match := SIDE_POT_RE.match(line)) is not None:
            pot_number = int(side_pot_match.group("number"))
            pot_snapshots[pot_number] = {
                "amount": _to_decimal(side_pot_match.group("amount"), line_number),
                "rake": _to_decimal(side_pot_match.group("rake"), line_number),
                "jackpot": _optional_decimal(side_pot_match.group("jackpot"), line_number),
            }
            continue

        if (collected_match := COLLECTED_RE.match(line)) is not None:
            player_name = collected_match.group("name")
            if player_name not in name_to_player_id:
                raise ParseException(
                    "UNKNOWN_PLAYER",
                    f"unknown player in collected line: {player_name}",
                    line_number,
                )
            amount = _to_decimal(collected_match.group("amount"), line_number)
            side_number = collected_match.group("side")
            pot_number = int(side_number) if side_number else 0
            collected_wins[pot_number].append((name_to_player_id[player_name], amount))
            continue

        if DOES_NOT_SHOW_RE.match(line) is not None:
            continue
        if UNCALLED_RE.match(line) is not None:
            continue

        action = _parse_action_line(
            line=line,
            line_number=line_number,
            name_to_player_id=name_to_player_id,
            rounds=rounds,
            current_round_idx=current_round_idx,
            ante_amount=ante_amount,
        )
        if action is not None:
            if action.action == "Post Ante":
                ante_amount = action.amount if action.amount is not None else ante_amount
            rounds[current_round_idx].actions.append(action)
            continue

        raise ParseException("UNRECOGNIZED_LINE", f"unrecognized line: {line}", line_number)

    return ParsedHand(
        game_number=game_number,
        start_date_utc=start_date_utc,
        table_name=table_name,
        table_size=table_size,
        dealer_seat=dealer_seat,
        small_blind_amount=small_blind_amount,
        big_blind_amount=big_blind_amount,
        ante_amount=ante_amount,
        players=players,
        rounds=rounds,
        pot_snapshots=pot_snapshots,
        collected_wins=dict(collected_wins),
        summary_total_amount=summary_total_amount,
        summary_total_rake=summary_total_rake,
        summary_wins=summary_wins,
        header_game_type=game_type,
        header_bet_limit=bet_limit,
    )


def _parse_action_line(
    *,
    line: str,
    line_number: int,
    name_to_player_id: dict[str, int],
    rounds: list[RoundState],
    current_round_idx: int,
    ante_amount: Decimal | None,
) -> ActionState | None:
    def make_action(
        player_name: str,
        action_name: str,
        amount: Decimal | None,
        is_allin: bool = False,
        cards: list[str] | None = None,
    ) -> ActionState:
        if player_name not in name_to_player_id:
            raise ParseException(
                "UNKNOWN_PLAYER",
                f"unknown player in action line: {player_name}",
                line_number,
            )
        return ActionState(
            player_id=name_to_player_id[player_name],
            action=action_name,
            amount=amount,
            is_allin=is_allin,
            cards=cards,
            line_number=line_number,
        )

    if (match := POST_SB_RE.match(line)) is not None:
        return make_action(
            player_name=match.group("name"),
            action_name="Post SB",
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := POST_BB_RE.match(line)) is not None:
        return make_action(
            player_name=match.group("name"),
            action_name="Post BB",
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := POST_ANTE_RE.match(line)) is not None:
        return make_action(
            player_name=match.group("name"),
            action_name="Post Ante",
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := POST_DEAD_RE.match(line)) is not None:
        return make_action(
            player_name=match.group("name"),
            action_name="Post Dead",
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := POST_GENERIC_RE.match(line)) is not None:
        return make_action(
            player_name=match.group("name"),
            action_name="Post Extra Blind",
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := FOLD_RE.match(line)) is not None:
        return make_action(player_name=match.group("name"), action_name="Fold", amount=Decimal("0"))
    if (match := CHECK_RE.match(line)) is not None:
        return make_action(player_name=match.group("name"), action_name="Check", amount=Decimal("0"))
    if (match := CALL_RE.match(line)) is not None:
        return make_action(
            player_name=match.group("name"),
            action_name="Call",
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := BET_RE.match(line)) is not None:
        action_name = "Bet"
        if rounds[current_round_idx].street == "Preflop":
            action_name = "Raise"
        return make_action(
            player_name=match.group("name"),
            action_name=action_name,
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := RAISE_RE.match(line)) is not None:
        return make_action(
            player_name=match.group("name"),
            action_name="Raise",
            amount=_to_decimal(match.group("amount"), line_number),
            is_allin=bool(match.group("allin")),
        )
    if (match := SHOW_RE.match(line)) is not None:
        cards = _parse_cards(match.group("cards"), line_number)
        return make_action(
            player_name=match.group("name"),
            action_name="Shows Cards",
            amount=Decimal("0"),
            cards=cards,
        )
    if (match := MUCK_RE.match(line)) is not None:
        cards_group = match.group("cards")
        cards = _parse_cards(cards_group, line_number) if cards_group else None
        return make_action(
            player_name=match.group("name"),
            action_name="Mucks Cards",
            amount=Decimal("0"),
            cards=cards,
        )
    return None


def _add_round(rounds: list[RoundState], street: str, cards: list[str]) -> int:
    rounds.append(RoundState(street=street, cards=cards))
    return len(rounds) - 1


def _ensure_preflop_round(rounds: list[RoundState]) -> int:
    if rounds and rounds[0].street == "Preflop":
        return 0
    rounds.insert(0, RoundState(street="Preflop", cards=[]))
    return 0


def _parse_cards(card_group: str, line_number: int) -> list[str]:
    cards = [card.strip() for card in card_group.split(" ") if card.strip()]
    if not cards:
        raise ParseException("BAD_CARDS", "empty cards group", line_number)
    return cards


def _to_decimal(value: str, line_number: int) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ParseException("BAD_DECIMAL", f"invalid decimal value: {value}", line_number) from exc


def _optional_decimal(value: str | None, line_number: int) -> Decimal | None:
    if value is None:
        return None
    return _to_decimal(value, line_number)


def _to_iso_utc(raw_value: str, line_number: int) -> str:
    try:
        parsed = datetime.strptime(raw_value, "%Y/%m/%d %H:%M:%S")
    except ValueError as exc:
        raise ParseException("BAD_DATE", f"invalid date value: {raw_value}", line_number) from exc
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_hand_number(raw_hand: str) -> str | None:
    first_line = raw_hand.splitlines()[0] if raw_hand.splitlines() else ""
    match = HAND_NUMBER_PREFIX_RE.match(first_line)
    if not match:
        return None
    return match.group("game")


def _excerpt(raw_hand: str, max_chars: int = 240) -> str:
    cleaned = raw_hand.replace("\n", "\\n")
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[:max_chars]}..."


class _ProgressPrinter:
    def __init__(self, *, enabled: bool, update_interval_seconds: float):
        self.enabled = enabled
        self.update_interval_seconds = max(update_interval_seconds, 0.05)
        self._last_emit_ts = 0.0
        self._active = False
        self._stream, self._is_tty = self._select_stream()

    def maybe_render(
        self,
        *,
        processed_bytes: int,
        total_bytes: int,
        file_index: int,
        total_files: int,
        file_name: str,
        hands_seen: int,
        hands_written: int,
        hands_failed: int,
        force: bool = False,
    ) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        if not force and now - self._last_emit_ts < self.update_interval_seconds:
            return
        self._last_emit_ts = now
        self._active = True

        percent = 100.0 if total_bytes <= 0 else (processed_bytes / total_bytes) * 100.0
        message = (
            f"Progress {percent:6.2f}% | file {file_index}/{total_files} "
            f"| hands {hands_seen} (ok {hands_written}, failed {hands_failed}) | {file_name}"
        )
        if self._is_tty:
            self._stream.write(f"\r{message}")
        else:
            self._stream.write(f"{message}\n")
        self._stream.flush()

    def finish(self) -> None:
        if self.enabled and self._active:
            if self._is_tty:
                self._stream.write("\n")
                self._stream.flush()

    def _select_stream(self) -> tuple[TextIO, bool]:
        stderr_is_tty = hasattr(sys.stderr, "isatty") and sys.stderr.isatty()
        if stderr_is_tty:
            return sys.stderr, True
        stdout_is_tty = hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
        if stdout_is_tty:
            return sys.stdout, True
        return sys.stdout, False
