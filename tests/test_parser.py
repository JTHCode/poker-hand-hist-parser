from __future__ import annotations

import unittest
import uuid
import shutil
from pathlib import Path

from poker_parser.models import ParseConfig, ParseContext
from poker_parser.parser import parse_files, parse_hand


REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_FIXTURE = REPO_ROOT / "raw_example_hh.txt"
LARGE_FIXTURE = REPO_ROOT / "HisHands_WPN_2025-12-09_NL10_USD_16337.txt"


def _split_hands(text: str) -> list[str]:
    hands: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.startswith("Hand #"):
            if current:
                hands.append("\n".join(current))
            current = [line]
        elif current:
            current.append(line)
    if current:
        hands.append("\n".join(current))
    return hands


class ParserTests(unittest.TestCase):
    def _make_test_dir(self) -> Path:
        root = REPO_ROOT / ".test_output"
        root.mkdir(exist_ok=True)
        test_dir = root / f"run_{uuid.uuid4().hex}"
        test_dir.mkdir(exist_ok=True)
        return test_dir

    def test_parse_raw_fixture_count_and_failures(self) -> None:
        tmp_dir = self._make_test_dir()
        try:
            output_path = tmp_dir / "out.jsonl"
            errors_path = tmp_dir / "errors.jsonl"
            config = ParseConfig(
                input_paths=[RAW_FIXTURE],
                output_path=output_path,
                output_format="jsonl",
                errors_path=errors_path,
            )
            summary = parse_files([RAW_FIXTURE], config)
            self.assertEqual(summary.hands_seen, 143)
            self.assertEqual(summary.hands_written, 143)
            self.assertEqual(summary.hands_failed, 0)
            self.assertTrue(output_path.exists())
            self.assertTrue(errors_path.exists())
            with output_path.open("r", encoding="utf-8") as handle:
                lines = [line for line in handle.read().splitlines() if line.strip()]
            self.assertEqual(len(lines), 143)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_parse_raw_fixture_contains_all_in_actions(self) -> None:
        with RAW_FIXTURE.open("r", encoding="utf-8") as handle:
            hand_blocks = _split_hands(handle.read())

        parsed_any = False
        found_all_in = False
        for block in hand_blocks[:90]:
            result = parse_hand(
                block,
                ParseContext(
                    source_path=RAW_FIXTURE,
                    hand_start_line=1,
                    currency="USD",
                ),
            )
            self.assertTrue(result.success, msg=result.error.message if result.error else "")
            parsed_any = True
            rounds = result.ohh_object["ohh"]["rounds"]  # type: ignore[index]
            for round_obj in rounds:
                for action in round_obj["actions"]:
                    if action["is_allin"] is True:
                        found_all_in = True
                        break
                if found_all_in:
                    break
            if found_all_in:
                break

        self.assertTrue(parsed_any)
        self.assertTrue(found_all_in)

    def test_side_pot_hand_parses_from_large_fixture(self) -> None:
        if not LARGE_FIXTURE.exists():
            self.skipTest("large fixture file not present")

        with LARGE_FIXTURE.open("r", encoding="utf-8", errors="replace") as handle:
            hand_blocks = _split_hands(handle.read())

        side_pot_block = None
        for block in hand_blocks:
            if "side pot-1" in block and "Side pot (1)" in block:
                side_pot_block = block
                break
        if side_pot_block is None:
            self.skipTest("no side pot block found in large fixture")

        result = parse_hand(
            side_pot_block,
            ParseContext(source_path=LARGE_FIXTURE, hand_start_line=1, currency="USD"),
        )
        self.assertTrue(result.success, msg=result.error.message if result.error else "")
        pots = result.ohh_object["ohh"]["pots"]  # type: ignore[index]
        self.assertGreaterEqual(len(pots), 2)
        pot_numbers = [pot["number"] for pot in pots]
        self.assertIn(0, pot_numbers)
        self.assertIn(1, pot_numbers)

    def test_parse_files_continues_after_bad_hand(self) -> None:
        with RAW_FIXTURE.open("r", encoding="utf-8") as handle:
            hand_blocks = _split_hands(handle.read())

        bad_hand = "Hand #BAD - Holdem (No Limit) - $0.05/$0.10 - BOGUS UTC\n*** SUMMARY ***"
        mixed = "\n\n".join([hand_blocks[0], bad_hand, hand_blocks[1]])

        tmp_dir = self._make_test_dir()
        try:
            input_path = tmp_dir / "mixed.txt"
            output_path = tmp_dir / "mixed.jsonl"
            errors_path = tmp_dir / "mixed.errors.jsonl"
            input_path.write_text(mixed, encoding="utf-8")

            summary = parse_files(
                [input_path],
                ParseConfig(
                    input_paths=[input_path],
                    output_path=output_path,
                    output_format="jsonl",
                    errors_path=errors_path,
                ),
            )

            self.assertEqual(summary.hands_seen, 3)
            self.assertEqual(summary.hands_written, 2)
            self.assertEqual(summary.hands_failed, 1)
            self.assertTrue(errors_path.exists())
            with errors_path.open("r", encoding="utf-8") as handle:
                error_lines = [line for line in handle.read().splitlines() if line.strip()]
            self.assertEqual(len(error_lines), 1)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
