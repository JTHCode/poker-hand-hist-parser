# poker_parser

Parse Winning Poker Network (WPN) Texas Hold'em cash hand history text files into Open Hand History (OHH) JSON objects.

This project is designed for:
- Large WPN text files (streaming parse, one hand at a time)
- OHH-style output records
- Fault isolation (bad hands are logged and skipped, parse continues)

## Requirements

- Python 3.11+ (tested on Python 3.13)
- No third-party packages required

## Project Layout

- `poker_parser/cli.py`: CLI argument handling
- `poker_parser/parser.py`: WPN text parsing + streaming file iteration
- `poker_parser/ohh_mapper.py`: maps parsed hand model to OHH object
- `poker_parser/validator.py`: always-on structural/data validation
- `poker_parser/writer.py`: output writers (`jsonl`, `ohh`, `json`) + error JSONL
- `poker_parser/models.py`: dataclasses/types for parse flow
- `tests/test_parser.py`: unit/integration-style parser tests

## Quick Start

From repo root:

```powershell
python -m poker_parser parse raw_example_hh.txt --output out.jsonl
```

This writes:
- `out.jsonl`: parsed hands
- `out.jsonl.errors.jsonl`: parse/validation errors (if any)

## CLI Usage

```text
python -m poker_parser parse <input...> --output <file> [options]
```

### Required

- `parse`: command
- `inputs`: one or more file paths or directory paths
- `--output`: output file path

### Options

- `--format {jsonl,ohh,json}` (default: `jsonl`)
- `--hero-name <name>`: set `hero_player_id` by player name when found
- `--hero-seat <seat>`: set `hero_player_id` by seat when found
- `--site-name <name>`
- `--network-name <name>`
- `--currency <ISO4217>`
- `--errors <path>`: custom error output path (default `<output>.errors.jsonl`)
- `--no-progress`: disable live progress indicator
- `--progress-interval <seconds>`: progress refresh interval (default `0.5`)

## Example Commands

### Parse one file (default JSONL)

```powershell
python -m poker_parser parse raw_example_hh.txt --output parsed.jsonl
```

### Parse multiple files

```powershell
python -m poker_parser parse `
  HisHands_WPN_2025-10-28_NL10_USD_9667.txt `
  HisHands_WPN_2025-11-26_NL10_USD_13975.txt `
  HisHands_WPN_2025-12-09_NL10_USD_16337.txt `
  --output all_hands.jsonl
```

### Parse using OHH stream format (`.ohh`-style, blank line separated objects)

```powershell
python -m poker_parser parse raw_example_hh.txt --output parsed.ohh --format ohh
```

### Parse as a single JSON array document

```powershell
python -m poker_parser parse raw_example_hh.txt --output parsed.json --format json
```

### Override hero/site/network/currency metadata

```powershell
python -m poker_parser parse raw_example_hh.txt --output parsed.jsonl `
  --hero-name rayco2013 `
  --site-name "America's Cardroom" `
  --network-name "Winning Poker Network" `
  --currency USD
```

## Output and Error Model

Each successful hand output record is:

```json
{"ohh": { "...": "..." }}
```

Error records are JSONL with this shape:

- `input_file`
- `hand_number`
- `error_code`
- `message`
- `line_number`
- `raw_excerpt`

The parser prints a run summary:
- `files_processed`
- `hands_seen`
- `hands_written`
- `hands_failed`
- `error_counts` (if any)
- `warnings` (if defaults were inferred)

## Validation Behavior

Validation is always on before writing a hand.

Current validator checks include:
- required OHH top-level fields
- version/date formats
- street/action ordering and action legality
- card token format
- player references
- pot numbering and basic pot arithmetic consistency

Invalid hands are written to the error file and skipped from main output.

## Supported WPN Patterns

Implemented parsing includes:
- header/table/seat lines
- small blind / big blind / ante / dead blind / generic posted blind lines
- fold/check/call/bet/raise (+ `and is all-in`)
- flop/turn/river/showdown sections
- shown/mucked cards
- uncalled bet return lines
- main pot + side pot lines
- collected win lines from main/side pots
- fallback summary winner extraction

## Running Tests

```powershell
python -m unittest discover -s tests -v
```

Current test coverage includes:
- raw fixture full parse count
- all-in action detection
- side-pot parsing on large fixture
- per-hand fail-and-continue behavior

## Modification Requirements and Considerations

When changing parser logic, treat these as required guardrails:

1. Keep parsing streaming
- Do not load giant hand-history files into memory as one string in `parse_files`.
- Preserve hand-by-hand iteration from `parser._iter_hand_blocks`.

2. Preserve fail-and-continue behavior
- Bad hands must not abort the file run.
- Keep structured errors in `<output>.errors.jsonl`.

3. Use `Decimal` for money
- Never switch monetary parsing/calculation to float in parser/mapping/validator.
- Pot amount logic should remain deterministic (`wins + rake` consistency).

4. Keep OHH mapping and nullability stable
- Maintain OHH field names and required top-level keys.
- Keep `hero_player_id` nullable unless explicitly provided by CLI options.
- Keep `spec_version` and `internal_version` handling intentional when updated.

5. If you add new action line patterns
- Add regex + mapping in `parser.py`.
- Ensure action name is allowed in `validator.py` (`_ALLOWED_ACTIONS`) if needed.
- Add/adjust tests in `tests/test_parser.py`.

6. If you change output formats/writer behavior
- Ensure `jsonl`, `ohh`, and `json` still behave as documented.
- Keep error file generation behavior stable.

7. Validate with real fixtures before merging
- Run tests.
- Run at least one full parse on `raw_example_hh.txt`.
- Prefer also validating on one large WPN file.

## Notes

- This implementation targets WPN cash-game Hold'em hand histories present in this repo.
- Tournament-specific fields (`tournament_info`, `tournament_bounties`) are intentionally omitted for cash hands.
- If you add tournament support, update parser/mapping/validator and tests together.
