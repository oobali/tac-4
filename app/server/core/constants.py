# Centralized constants for file upload/conversion.
# Kept in one place so behavior (delimiter, allowed extensions) can change
# without touching parsing logic elsewhere.

NESTED_KEY_DELIMITER = "__"

ALLOWED_UPLOAD_EXTENSIONS = (".csv", ".json", ".jsonl")
