from __future__ import annotations

import re
from decimal import Decimal


class ValidationException(Exception):
    pass


_CARD_RE = re.compile(r"^[AKQJT2-9][shdc]$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

_REQUIRED_TOP_LEVEL = {
    "spec_version",
    "site_name",
    "network_name",
    "internal_version",
    "game_number",
    "start_date_utc",
    "table_name",
    "table_handle",
    "table_skin",
    "game_type",
    "bet_limit",
    "table_size",
    "currency",
    "dealer_seat",
    "small_blind_amount",
    "big_blind_amount",
    "ante_amount",
    "hero_player_id",
    "flags",
    "players",
    "rounds",
    "pots",
}

_ALLOWED_ACTIONS = {
    "Dealt Cards",
    "Mucks Cards",
    "Shows Cards",
    "Post Ante",
    "Post SB",
    "Post BB",
    "Straddle",
    "Post Dead",
    "Post Extra Blind",
    "Fold",
    "Check",
    "Bet",
    "Raise",
    "Call",
    "Added Chips",
    "Sits Down",
    "Stands Up",
    "Add to Pot",
}


def validate_ohh(ohh: dict[str, object]) -> None:
    errors: list[str] = []

    missing = sorted(key for key in _REQUIRED_TOP_LEVEL if key not in ohh)
    if missing:
        errors.append(f"missing top-level keys: {', '.join(missing)}")

    if not _VERSION_RE.match(str(ohh.get("spec_version", ""))):
        errors.append("invalid spec_version format")
    if not _VERSION_RE.match(str(ohh.get("internal_version", ""))):
        errors.append("invalid internal_version format")
    if not _ISO_UTC_RE.match(str(ohh.get("start_date_utc", ""))):
        errors.append("invalid start_date_utc format")

    game_type = ohh.get("game_type")
    if game_type not in {"Holdem", "Omaha", "OmahaHiLo", "Stud", "StudHiLo", "Draw"}:
        errors.append(f"unsupported game_type: {game_type}")

    bet_limit = ohh.get("bet_limit")
    if not isinstance(bet_limit, dict):
        errors.append("bet_limit must be an object")
    else:
        bet_type = bet_limit.get("bet_type")
        if bet_type not in {"NL", "PL", "FL"}:
            errors.append(f"unsupported bet_limit.bet_type: {bet_type}")

    players = ohh.get("players")
    player_ids: set[int] = set()
    if not isinstance(players, list) or not players:
        errors.append("players must be a non-empty array")
    else:
        for idx, player in enumerate(players):
            if not isinstance(player, dict):
                errors.append(f"players[{idx}] must be object")
                continue
            player_id = player.get("id")
            seat = player.get("seat")
            if not isinstance(player_id, int):
                errors.append(f"players[{idx}].id must be int")
                continue
            if player_id in player_ids:
                errors.append(f"duplicate player id: {player_id}")
            player_ids.add(player_id)
            if not isinstance(seat, int):
                errors.append(f"players[{idx}].seat must be int")

    rounds = ohh.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        errors.append("rounds must be a non-empty array")
    else:
        for round_index, round_obj in enumerate(rounds):
            if not isinstance(round_obj, dict):
                errors.append(f"rounds[{round_index}] must be object")
                continue
            if round_obj.get("id") != round_index:
                errors.append(f"rounds[{round_index}] has non-sequential id")
            street = round_obj.get("street")
            if street not in {"Preflop", "Flop", "Turn", "River", "Showdown"}:
                errors.append(f"rounds[{round_index}] invalid street: {street}")
            cards = round_obj.get("cards")
            if cards is not None:
                if not isinstance(cards, list):
                    errors.append(f"rounds[{round_index}].cards must be list or null")
                else:
                    for card in cards:
                        if not _CARD_RE.match(str(card)):
                            errors.append(f"rounds[{round_index}] invalid board card: {card}")
            actions = round_obj.get("actions")
            if not isinstance(actions, list):
                errors.append(f"rounds[{round_index}].actions must be list")
                continue
            for action_index, action_obj in enumerate(actions):
                if not isinstance(action_obj, dict):
                    errors.append(f"rounds[{round_index}].actions[{action_index}] must be object")
                    continue
                if action_obj.get("action_number") != action_index:
                    errors.append(
                        f"rounds[{round_index}].actions[{action_index}] has non-sequential action_number"
                    )
                player_id = action_obj.get("player_id")
                if player_id is not None and player_id not in player_ids:
                    errors.append(
                        f"rounds[{round_index}].actions[{action_index}] references unknown player_id {player_id}"
                    )
                action_name = action_obj.get("action")
                if action_name not in _ALLOWED_ACTIONS:
                    errors.append(
                        f"rounds[{round_index}].actions[{action_index}] invalid action {action_name}"
                    )
                action_cards = action_obj.get("cards")
                if action_cards is not None:
                    if not isinstance(action_cards, list):
                        errors.append(
                            f"rounds[{round_index}].actions[{action_index}].cards must be list or null"
                        )
                    else:
                        for card in action_cards:
                            if not _CARD_RE.match(str(card)):
                                errors.append(
                                    f"rounds[{round_index}].actions[{action_index}] invalid action card {card}"
                                )

    pots = ohh.get("pots")
    if not isinstance(pots, list) or not pots:
        errors.append("pots must be a non-empty array")
    else:
        seen_pot_numbers: set[int] = set()
        for pot_index, pot_obj in enumerate(pots):
            if not isinstance(pot_obj, dict):
                errors.append(f"pots[{pot_index}] must be object")
                continue
            pot_number = pot_obj.get("number")
            if not isinstance(pot_number, int):
                errors.append(f"pots[{pot_index}].number must be int")
                continue
            if pot_number in seen_pot_numbers:
                errors.append(f"duplicate pot number {pot_number}")
            seen_pot_numbers.add(pot_number)

            amount = _to_decimal(pot_obj.get("amount"))
            rake = _to_decimal(pot_obj.get("rake")) or Decimal("0")
            if amount is None:
                errors.append(f"pots[{pot_index}].amount must be numeric")
            player_wins = pot_obj.get("player_wins")
            if not isinstance(player_wins, list):
                errors.append(f"pots[{pot_index}].player_wins must be list")
                continue
            total_wins = Decimal("0")
            for win_index, win_obj in enumerate(player_wins):
                if not isinstance(win_obj, dict):
                    errors.append(f"pots[{pot_index}].player_wins[{win_index}] must be object")
                    continue
                player_id = win_obj.get("player_id")
                if player_id not in player_ids:
                    errors.append(
                        f"pots[{pot_index}].player_wins[{win_index}] references unknown player_id {player_id}"
                    )
                win_amount = _to_decimal(win_obj.get("win_amount"))
                if win_amount is None:
                    errors.append(f"pots[{pot_index}].player_wins[{win_index}].win_amount invalid")
                    continue
                total_wins += win_amount
            if amount is not None:
                delta = abs((total_wins + rake) - amount)
                if delta > Decimal("0.02"):
                    errors.append(
                        f"pots[{pot_index}] amount mismatch: wins+rake={total_wins + rake} vs amount={amount}"
                    )

        if seen_pot_numbers and min(seen_pot_numbers) != 0:
            errors.append("pots must start at number 0")
        if seen_pot_numbers:
            expected_numbers = set(range(0, max(seen_pot_numbers) + 1))
            if seen_pot_numbers != expected_numbers:
                errors.append(
                    f"pot numbers must be contiguous from 0; got {sorted(seen_pot_numbers)}"
                )

    if errors:
        raise ValidationException("; ".join(errors))


def _to_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            return Decimal(value)
        except Exception:
            return None
    return None
