from __future__ import annotations

from decimal import Decimal

from .models import ParseContext, ParsedHand


def build_ohh(parsed: ParsedHand, context: ParseContext) -> dict[str, object]:
    site_name = context.site_name or "Unknown Site"
    network_name = context.network_name or "Winning Poker Network"
    currency = context.currency or "USD"

    hero_player_id = _resolve_hero_player_id(parsed, context)
    pots = _build_pots(parsed)

    ohh_obj: dict[str, object] = {
        "spec_version": context.spec_version,
        "site_name": site_name,
        "network_name": network_name,
        "internal_version": context.internal_version,
        "game_number": parsed.game_number,
        "start_date_utc": parsed.start_date_utc,
        "table_name": parsed.table_name,
        "table_handle": None,
        "table_skin": None,
        "game_type": _normalize_game_type(parsed.header_game_type),
        "bet_limit": {
            "bet_type": _normalize_bet_type(parsed.header_bet_limit),
            "bet_cap": None,
        },
        "table_size": parsed.table_size,
        "currency": currency,
        "dealer_seat": parsed.dealer_seat,
        "small_blind_amount": parsed.small_blind_amount,
        "big_blind_amount": parsed.big_blind_amount,
        "ante_amount": parsed.ante_amount if parsed.ante_amount is not None else None,
        "hero_player_id": hero_player_id,
        "flags": [],
        "players": [
            {
                "id": player.id,
                "seat": player.seat,
                "name": player.name,
                "display": player.name,
                "starting_stack": player.starting_stack,
                "is_sitting_out": False,
            }
            for player in parsed.players
        ],
        "rounds": [
            {
                "id": round_id,
                "street": round_state.street,
                "cards": round_state.cards,
                "actions": [
                    {
                        "action_number": action_number,
                        "player_id": action.player_id,
                        "action": action.action,
                        "amount": action.amount,
                        "is_allin": action.is_allin,
                        "cards": action.cards,
                    }
                    for action_number, action in enumerate(round_state.actions)
                ],
            }
            for round_id, round_state in enumerate(parsed.rounds)
        ],
        "pots": pots,
    }

    return {"ohh": ohh_obj}


def _resolve_hero_player_id(parsed: ParsedHand, context: ParseContext) -> int | None:
    if context.hero_name is not None:
        for player in parsed.players:
            if player.name == context.hero_name:
                return player.id
        return None
    if context.hero_seat is not None:
        for player in parsed.players:
            if player.seat == context.hero_seat:
                return player.id
        return None
    return None


def _normalize_game_type(raw: str) -> str:
    lowered = raw.strip().lower()
    if lowered == "holdem":
        return "Holdem"
    return raw


def _normalize_bet_type(raw: str) -> str:
    lowered = raw.strip().lower()
    if lowered == "no limit":
        return "NL"
    if lowered == "pot limit":
        return "PL"
    if lowered == "fixed limit":
        return "FL"
    return raw


def _build_pots(parsed: ParsedHand) -> list[dict[str, object]]:
    collected_wins = dict(parsed.collected_wins)
    if not collected_wins and parsed.summary_wins:
        collected_wins = {0: list(parsed.summary_wins)}
    elif parsed.summary_wins and 0 not in collected_wins:
        collected_wins[0] = list(parsed.summary_wins)

    pot_numbers = set(parsed.pot_snapshots.keys()) | set(collected_wins.keys())
    if not pot_numbers:
        pot_numbers = {0}

    pots: list[dict[str, object]] = []
    for pot_number in sorted(pot_numbers):
        snapshot = parsed.pot_snapshots.get(pot_number, {})
        rake = _as_decimal(snapshot.get("rake"))
        if rake is None:
            rake = parsed.summary_total_rake if pot_number == 0 else Decimal("0")

        jackpot = _as_decimal(snapshot.get("jackpot"))
        win_entries = collected_wins.get(pot_number, [])
        player_wins = [
            {
                "player_id": player_id,
                "win_amount": win_amount,
                "cashout_amount": None,
                "cashout_fee": None,
                "bonus_amount": None,
                "contributed_rake": None,
            }
            for player_id, win_amount in win_entries
        ]
        if win_entries:
            amount = sum((win_amount for _, win_amount in win_entries), Decimal("0")) + (
                rake or Decimal("0")
            )
        else:
            amount = _as_decimal(snapshot.get("amount"))
            if amount is None and pot_number == 0 and parsed.summary_total_amount is not None:
                amount = parsed.summary_total_amount + (rake or Decimal("0"))
            if amount is None:
                amount = Decimal("0")

        pots.append(
            {
                "number": pot_number,
                "amount": amount,
                "rake": rake,
                "jackpot": jackpot,
                "player_wins": player_wins,
            }
        )

    return pots


def _as_decimal(value: object) -> Decimal | None:
    if isinstance(value, Decimal):
        return value
    return None
