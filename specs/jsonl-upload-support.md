# Feature: JSONL File Upload Support

## Feature Description
Extend the existing file-upload pipeline (currently CSV and JSON) to also accept `.jsonl` (JSON Lines / newline-delimited JSON) files. Each line of a `.jsonl` file is parsed as an independent JSON object and the full set of lines is converted into a single new SQLite table, exactly like today's CSV and JSON uploads. Because JSONL records commonly contain nested objects and nested arrays (e.g. log-style or event-style data), the feature also introduces a deterministic, reusable flattening scheme: nested object fields are joined with a configurable delimiter (`__` by default), and list items are addressed by their index appended after the same delimiter (e.g. `tags__0`, `tags__1`, or `customer__address__city` for nested objects). The delimiter and any other JSONL-related constants live in a new constants module so they can be changed in one place. The upload modal UI is updated to advertise `.jsonl` support, and new fixture files are added under the server test assets directory so the new conversion logic (flat records, nested records, malformed lines, empty files) is fully covered by automated tests.

## User Story
As a data analyst using the Natural Language SQL Interface
I want to upload `.jsonl` files (including ones with nested objects/arrays) directly into a queryable table
So that I can run natural language queries against line-delimited JSON data (e.g. logs, event streams, API export dumps) without needing to pre-process it into CSV or a JSON array myself.

## Problem Statement
The app today only accepts `.csv` and `.json` uploads (`app/server/server.py:77-90`), and `.json` uploads must be a single top-level JSON array of flat objects (`app/server/core/file_processor.py:116-120`) — there is no support for line-delimited JSON, and no handling at all for nested objects or nested lists (pandas would silently store Python objects in `object` columns, which `to_sql` cannot reliably persist to SQLite). JSONL is a very common export/interchange format (e.g. application logs, event streams, ML dataset dumps) and frequently contains nested structures, so users hit a dead end today: they can't upload such files without manually flattening and converting them outside the app first.

## Solution Statement
Add a third upload path, `.jsonl`, that:
1. Extends the server's allowed-extension check and dispatch logic to route `.jsonl` files to a new `convert_jsonl_to_sqlite` function in `core/file_processor.py`.
2. Parses the file line-by-line (skipping blank lines), requiring each non-blank line to be a JSON object, and produces a clear, line-numbered error for malformed lines or non-object lines — mirroring the existing error-message conventions (`"Error converting JSON to SQLite: ..."` style).
3. Recursively flattens each parsed record so nested dict keys are joined with a delimiter (`__`) and list items are addressed by index using the same delimiter (`field__0`, `field__0__sub_field`, ...), using a new shared `flatten_json_object` utility.
4. Reuses the existing "write DataFrame to SQLite + introspect schema/sample/row-count" logic by extracting it into a small shared helper so CSV, JSON, and JSONL converters stop duplicating that block three times.
5. Stores the flattening delimiter (and the set of allowed upload extensions) in a new `core/constants.py` module, so the delimiter is defined in exactly one place and can be changed later without touching parsing logic.
6. Updates the client upload modal (drop-zone copy + `accept` attribute) so users know `.jsonl` is supported, and updates the README's feature/usage/security copy to match.
7. Adds new `.jsonl` fixture files under `app/server/tests/assets/` (flat records, nested records with lists, a malformed-line file, and an empty file) and corresponding unit tests in `app/server/tests/core/test_file_processor.py`, following the exact same fixture-driven test pattern already used for CSV/JSON.

No new third-party libraries are required — everything is implemented with the Python standard library (`json`) plus the `pandas`/`sqlite3` stack already in use.

## Relevant Files
Use these files to implement the feature:

- `app/server/server.py` — `/api/upload` endpoint (lines 72-109): extension allow-list check (line 77) and format dispatch (lines 87-90) must be extended for `.jsonl`; imports at line 40 need the new converter.
- `app/server/core/file_processor.py` — houses `sanitize_table_name`, `convert_csv_to_sqlite`, `convert_json_to_sqlite`. New `convert_jsonl_to_sqlite` and `flatten_json_object` will live here; the duplicated "write to SQLite + introspect" tail (lines 56-99 and 128-171, nearly identical) will be extracted into a shared private helper used by all three converters.
- `app/server/core/sql_security.py` — `validate_identifier`, `execute_query_safely`, `SQLSecurityError`; reused unchanged by the new converter/shared helper exactly as CSV/JSON already use them.
- `app/server/core/data_models.py` — `FileUploadResponse` (lines 10-15). No schema change needed; JSONL responses reuse the exact same `table_name` / `table_schema` / `row_count` / `sample_data` / `error` contract.
- `app/server/tests/core/test_file_processor.py` — existing unit tests for `convert_csv_to_sqlite` / `convert_json_to_sqlite`, using the `test_db` (in-memory sqlite, patches `core.file_processor.sqlite3.connect`) and `test_assets_dir` fixtures. New JSONL tests + flatten-utility tests will be added here following the identical pattern.
- `app/server/tests/test_sql_injection.py` — has `test_integration_upload_malicious_filename` (lines 328-337) exercising `convert_csv_to_sqlite` with a SQL-injection-attempt filename; a parallel JSONL variant will be added near it.
- `app/server/tests/assets/` — existing fixtures (`test_users.csv`, `column_names.csv`, `invalid.csv`, `test_products.json`); new `.jsonl` fixtures are added here.
- `app/client/index.html` — upload modal markup: drop-zone copy (line 80: `"Drag and drop .csv or .json files here"`) and the file input's `accept` attribute (line 81: `accept=".csv,.json"`) both need `.jsonl` added.
- `README.md` — Features bullet (line 8), Usage step 1 (line 86), Security section copy (`"File upload validation (CSV and JSON only)"`, line 195) all reference the `.csv`/`.json` file types and need `.jsonl` added for consistency.

### New Files
- `app/server/core/constants.py` — new module holding `NESTED_KEY_DELIMITER = "__"` (the single, updatable delimiter used for both nested-object joins and list-index suffixes) and `ALLOWED_UPLOAD_EXTENSIONS = (".csv", ".json", ".jsonl")`.
- `app/server/tests/assets/test_events.jsonl` — flat (non-nested) JSONL fixture, 3-4 lines, for the straightforward success-path test.
- `app/server/tests/assets/test_orders.jsonl` — JSONL fixture with nested objects and a nested list of objects, used to verify the `__` / `_0`-style flattening (e.g. `customer__address__city`, `items__0__sku`, `items__1__sku`).
- `app/server/tests/assets/invalid.jsonl` — JSONL fixture with one syntactically malformed line, used to verify line-numbered error reporting.
- `app/server/tests/assets/empty.jsonl` — zero-byte / all-blank-lines JSONL fixture, used to verify the "empty file" error path.
- `app/server/tests/core/test_flatten.py` — focused unit tests for the new `flatten_json_object` utility in isolation (nested dicts, nested lists, lists of objects, empty dict/list values, deeply nested combinations), independent of the SQLite conversion pipeline.

## Implementation Plan
### Phase 1: Foundation
Create `core/constants.py` with the nested-key delimiter and the allowed-upload-extensions tuple. These are pure, dependency-free constants that both the server dispatch logic and the file processor will import, so they must exist before anything else is wired up.

### Phase 2: Core Implementation
Implement `flatten_json_object` (recursive dict/list flattener using the delimiter from `constants.py`) and `convert_jsonl_to_sqlite` in `core/file_processor.py`. Extract the duplicated SQLite-write/introspection tail out of `convert_csv_to_sqlite` and `convert_json_to_sqlite` into a shared private helper (e.g. `_write_dataframe_to_sqlite`) that all three converters call, so the new JSONL path reuses exactly the same schema-introspection, sample-data, and row-count logic (and the same SQL-injection-safe `execute_query_safely` calls) as CSV/JSON. Add fixture files and unit tests covering the flatten utility and the new converter's success/error paths.

### Phase 3: Integration
Wire `.jsonl` into `server.py`'s upload endpoint (extension check + dispatch using `ALLOWED_UPLOAD_EXTENSIONS` and the new converter), update the client upload modal copy/`accept` attribute, update the README, and add an integration-style malicious-filename test for the JSONL path mirroring the existing CSV one. Finish by running the full test suite to confirm zero regressions in the existing CSV/JSON behavior.

## Step by Step Tasks
IMPORTANT: Execute every step in order, top to bottom.

### 1. Create the constants module
- Create `app/server/core/constants.py` with:
  - `NESTED_KEY_DELIMITER = "__"` — the single source of truth for joining nested object keys and list indices (e.g. `parent__child`, `list_field__0`).
  - `ALLOWED_UPLOAD_EXTENSIONS = (".csv", ".json", ".jsonl")` — replaces the inline `('.csv', '.json')` tuple in `server.py`.
- Add a short docstring/comment noting these are intentionally centralized so they can be changed without touching parsing logic.

### 2. Implement the JSON flattening utility
- In `app/server/core/file_processor.py`, add `flatten_json_object(obj: Any, parent_key: str = "", delimiter: str = NESTED_KEY_DELIMITER) -> Dict[str, Any]`:
  - If `obj` is a `dict`: recurse into each `key, value` pair, building `new_key = f"{parent_key}{delimiter}{key}"` when `parent_key` is non-empty, else `key`.
  - If `obj` is a `list`: recurse into each `index, value` pair, building `new_key = f"{parent_key}{delimiter}{index}"`.
  - If `obj` is a scalar (`str`, `int`, `float`, `bool`, `None`): set `items[parent_key] = obj` (base case).
  - Handle empty dict/list values explicitly by storing `None` under `parent_key` (so an empty nested object/array doesn't silently vanish from the flattened record).
  - Import `NESTED_KEY_DELIMITER` from `core.constants`.
- Add `app/server/tests/core/test_flatten.py` with unit tests for: flat dict (no-op), one level of nesting, multiple levels of nesting, a list of scalars, a list of nested objects, a dict containing a list containing dicts (combined case), an empty nested dict, an empty list, and `None`/missing values.

### 3. Extract the shared SQLite-write helper
- In `app/server/core/file_processor.py`, extract the identical tail shared by `convert_csv_to_sqlite` (lines 54-99) and `convert_json_to_sqlite` (lines 125-171) into a private helper, e.g. `_write_dataframe_to_sqlite(df: pd.DataFrame, table_name: str) -> Dict[str, Any]`, that: cleans column names (`lower()`, `replace(' ', '_')`, `replace('-', '_')`), opens the `sqlite3.connect("db/database.db")` connection, writes with `to_sql(..., if_exists='replace', index=False)`, introspects schema via `PRAGMA table_info` (through `execute_query_safely`), fetches up to 5 sample rows and the total row count, closes the connection, and returns the `{table_name, schema, row_count, sample_data}` dict.
- Update `convert_csv_to_sqlite` and `convert_json_to_sqlite` to call this helper after their format-specific parsing, preserving their existing `sanitize_table_name` calls and exception wrapping (`"Error converting CSV to SQLite: ..."` / `"Error converting JSON to SQLite: ..."`) exactly as before.
- Run the existing `tests/core/test_file_processor.py` suite after this refactor, before adding any JSONL code, to confirm the extraction is behavior-preserving.

### 4. Implement `convert_jsonl_to_sqlite`
- In `app/server/core/file_processor.py`, add `convert_jsonl_to_sqlite(jsonl_content: bytes, table_name: str) -> Dict[str, Any]`:
  - `table_name = sanitize_table_name(table_name)`.
  - Decode content as UTF-8 and split into lines; skip lines that are empty/whitespace-only.
  - If there are no non-blank lines, `raise ValueError("JSONL file is empty")`.
  - For each non-blank line (tracking a 1-based line number for error messages):
    - `json.loads(line)`; on `json.JSONDecodeError`, raise `ValueError(f"Invalid JSON on line {line_number}: {str(e)}")`.
    - If the parsed value is not a `dict`, raise `ValueError(f"Line {line_number}: JSONL records must be JSON objects")`.
    - Flatten the record via `flatten_json_object(record)`.
  - Build a `pd.DataFrame` from the list of flattened records (pandas will union column keys across rows and fill missing fields with `NaN`, matching how ragged JSONL naturally behaves).
  - Call `_write_dataframe_to_sqlite(df, table_name)` and return its result.
  - Wrap the whole function body in `try/except Exception as e: raise Exception(f"Error converting JSONL to SQLite: {str(e)}")`, matching the CSV/JSON error-wrapping convention exactly.

### 5. Add JSONL test fixtures
- `app/server/tests/assets/test_events.jsonl`: 3-4 flat log-style records, e.g. `{"event": "login", "user_id": 1, "timestamp": "2026-01-01T00:00:00Z"}` per line, with at least one field name containing a space or hyphen to exercise column-name cleaning.
- `app/server/tests/assets/test_orders.jsonl`: 2-3 records with a nested object (e.g. `"customer": {"name": ..., "address": {"city": ..., "zip": ...}}`) and a nested list of objects (e.g. `"items": [{"sku": "A1", "qty": 2}, {"sku": "B2", "qty": 1}]`), so flattened columns include `customer__name`, `customer__address__city`, `items__0__sku`, `items__1__qty`, etc.
- `app/server/tests/assets/invalid.jsonl`: a valid first line followed by a syntactically broken second line (e.g. truncated JSON), to test the line-numbered error path.
- `app/server/tests/assets/empty.jsonl`: an empty file (and/or a file containing only blank lines), to test the "JSONL file is empty" error path.

### 6. Add `convert_jsonl_to_sqlite` unit tests
- In `app/server/tests/core/test_file_processor.py`, add a `test_convert_jsonl_to_sqlite_success` test using `test_events.jsonl`: assert `row_count`, `schema` columns, and sample data values, following the exact assertion style used for `test_convert_csv_to_sqlite_success` / `test_convert_json_to_sqlite_success`.
- Add `test_convert_jsonl_to_sqlite_nested_flattening` using `test_orders.jsonl`: assert the flattened column names appear in `result['schema']` (e.g. `customer__name`, `customer__address__city`, `items__0__sku`, `items__1__sku`), and assert sample data has the expected flattened values (including a `None`/`NaN` check for any field that doesn't exist on every row, if applicable).
- Add `test_convert_jsonl_to_sqlite_malformed_line` using `invalid.jsonl`: assert `pytest.raises(Exception)` and that the message contains `"Error converting JSONL to SQLite"` and references the offending line number.
- Add `test_convert_jsonl_to_sqlite_empty_file` using `empty.jsonl`: assert `pytest.raises(Exception)` with `"JSONL file is empty"` in the message.
- Add `test_convert_jsonl_to_sqlite_non_object_line`: pass raw bytes like `b'[1, 2, 3]\n{"a": 1}'` directly (no fixture file needed) and assert the error mentions records must be JSON objects.
- Reuse the existing `test_db` and `test_assets_dir` fixtures already defined at the top of the file — no new fixtures needed.

### 7. Wire JSONL into the upload endpoint
- In `app/server/server.py`:
  - Import `ALLOWED_UPLOAD_EXTENSIONS` from `core.constants` and `convert_jsonl_to_sqlite` from `core.file_processor` (alongside the existing `convert_csv_to_sqlite`, `convert_json_to_sqlite` import on line 40).
  - Replace the inline `file.filename.endswith(('.csv', '.json'))` check (line 77) with `file.filename.endswith(ALLOWED_UPLOAD_EXTENSIONS)`, and update the error message to `"Only .csv, .json, and .jsonl files are supported"`.
  - Update the dispatch block (lines 87-90) to check `.csv` first, then `.jsonl` (before the generic `.json` check, so `.jsonl` files aren't mis-routed), then fall through to `.json`.

### 8. Add a malicious-filename integration test for JSONL
- In `app/server/tests/test_sql_injection.py`, add `test_integration_upload_malicious_jsonl_filename` (mirroring `test_integration_upload_malicious_filename` at lines 328-337): call `convert_jsonl_to_sqlite` directly with simple valid JSONL bytes and a SQL-injection-attempt filename, and assert the resulting table name is sanitized (no `'`/`;`) and passes `validate_identifier`.

### 9. Update the client upload modal
- In `app/client/index.html`:
  - Update the drop-zone paragraph (line 80) to `"Drag and drop .csv, .json, or .jsonl files here"`.
  - Update the file input's `accept` attribute (line 81) to `accept=".csv,.json,.jsonl"`.

### 10. Update README documentation
- Update the Features bullet (line 8) to mention `.jsonl`.
- Update the Usage section (line 86) to mention `.jsonl`.
- Update the API Endpoints description (line 138, `POST /api/upload - Upload CSV/JSON file`) to include JSONL.
- Update the Security section copy (line 195, `"File upload validation (CSV and JSON only)"`) to include JSONL.

### 11. Full validation pass
- Run the full backend test suite (`cd app/server && uv run pytest`) and confirm all existing CSV/JSON tests plus all new JSONL/flatten tests pass with zero regressions.
- Manually start the app (`./scripts/start.sh`), open the upload modal, and drag-and-drop one of the new `.jsonl` fixtures (or a copy of one placed somewhere accessible) to confirm the end-to-end flow creates a table with correctly flattened column names and that the UI copy mentions `.jsonl`.

## Testing Strategy
### Unit Tests
- `flatten_json_object`: flat dict passthrough, single-level nesting, multi-level nesting, list of scalars, list of objects, combined dict-of-list-of-dicts, empty dict/list edge cases (`app/server/tests/core/test_flatten.py`).
- `convert_jsonl_to_sqlite`: success with flat records, success with nested records (verifying exact flattened column names/values), malformed-line error, empty-file error, non-object-line error (`app/server/tests/core/test_file_processor.py`).
- `_write_dataframe_to_sqlite` extraction: implicitly covered by re-running all existing CSV/JSON tests unchanged after the refactor — no new tests needed here since behavior must stay identical.

### Integration Tests
- `test_integration_upload_malicious_jsonl_filename` in `tests/test_sql_injection.py`, verifying `sanitize_table_name` protects the JSONL path exactly like the CSV path.
- Manual end-to-end check via the running app (drop a `.jsonl` file in the upload modal, confirm table creation, schema display, and sample data rendering in the UI).

### Edge Cases
- Blank lines interspersed between valid JSONL records (must be skipped, not treated as errors).
- A line that parses as valid JSON but is a list/string/number instead of an object (must raise a clear error).
- Deeply nested objects/lists (3+ levels) producing long flattened column names like `a__b__c__0__d`.
- Ragged records where different lines have different keys (pandas should union columns and fill missing values with `NaN`/`None`).
- Empty nested object (`{}`) or empty list (`[]`) as a field value — should not crash and should produce a `None` value under that flattened key.
- Uploading a `.jsonl` file with the same base filename as an existing table (should `replace` the table, matching existing CSV/JSON overwrite behavior).
- Malicious/SQL-injection-style filenames for `.jsonl` uploads (must sanitize identically to CSV/JSON).

## Acceptance Criteria
- Uploading a `.jsonl` file via `POST /api/upload` succeeds and creates a new SQLite table, returning the same `FileUploadResponse` shape (`table_name`, `table_schema`, `row_count`, `sample_data`) as CSV/JSON uploads.
- Nested object fields in JSONL records are flattened into columns using the `NESTED_KEY_DELIMITER` constant (`__`) from `core/constants.py`, e.g. `customer__address__city`.
- List fields (including lists of nested objects) are flattened into columns using the delimiter plus a zero-based index, e.g. `items__0__sku`, `items__1__sku`.
- The delimiter is defined exactly once, in `core/constants.py`, and changing it there changes the behavior of `flatten_json_object` with no other code changes required.
- Malformed JSONL lines produce a clear error identifying the offending line number; an empty JSONL file produces a clear "file is empty" error; a non-object line produces a clear error.
- The `.csv` and `.json` upload paths are unaffected — all pre-existing tests in `app/server/tests/` continue to pass unchanged.
- The client upload modal's drop-zone text and file-input `accept` attribute both advertise `.jsonl` support.
- The README's Features, Usage, API Endpoints, and Security sections all mention `.jsonl` support.
- New `.jsonl` fixture files exist under `app/server/tests/assets/` covering flat records, nested records, a malformed file, and an empty file, and are exercised by passing automated tests.
- `cd app/server && uv run pytest` passes with zero failures.

## Validation Commands
Execute every command to validate the feature works correctly with zero regressions.
- `cd app/server && uv run pytest` - Run the full server test suite (CSV, JSON, JSONL, flatten, and SQL-injection tests) and confirm zero failures.
- `cd app/server && uv run pytest tests/core/test_file_processor.py -v` - Confirm CSV/JSON/JSONL conversion tests all pass individually with verbose output.
- `cd app/server && uv run pytest tests/core/test_flatten.py -v` - Confirm the flattening utility behaves correctly in isolation.
- `cd app/server && uv run pytest tests/test_sql_injection.py -v` - Confirm the malicious-filename JSONL test (and all existing security tests) pass.
- `cd app/client && npm run build` - Confirm the client still type-checks/builds after the `index.html` copy changes.

## Notes
- No new dependencies are required; the implementation uses only the Python standard library (`json`) plus the already-installed `pandas`/`sqlite3` stack, per the constraint to use stdlib and existing project libraries only.
- The flattening scheme intentionally reuses the *same* delimiter constant for both nested-object joins and list-index suffixes (rather than introducing a second constant), per the feature request's phrasing ("use delimiter and specify by index") — e.g. a list field `tags` becomes `tags__0`, `tags__1`, not `tags_0`/`tags_1`. If a future need arises to distinguish object-nesting from list-indexing visually, a second constant can be added to `core/constants.py` without touching the flattening algorithm's structure.
- Existing `.json` uploads are intentionally left unchanged (still require a flat top-level array) — flattening is scoped to the new `.jsonl` path only, since changing `.json` behavior would be a breaking change for existing JSON uploads and isn't requested by the feature.
- Because `pd.DataFrame` unions keys across dict records automatically, ragged JSONL (rows with different field sets) is handled for free by the existing `pd.DataFrame(records)` construction — no extra reconciliation code is needed.
- Table overwrite semantics (`if_exists='replace'`) are unchanged and apply to JSONL uploads exactly as they do today for CSV/JSON.
