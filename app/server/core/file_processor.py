import json
import pandas as pd
import sqlite3
import io
import re
from typing import Dict, Any, List
from .sql_security import (
    execute_query_safely,
    validate_identifier,
    SQLSecurityError
)
from .constants import NESTED_KEY_DELIMITER

def sanitize_table_name(table_name: str) -> str:
    """
    Sanitize table name for SQLite by removing/replacing bad characters
    and validating against SQL injection
    """
    # Remove file extension if present
    if '.' in table_name:
        table_name = table_name.rsplit('.', 1)[0]

    # Replace bad characters with underscores
    sanitized = re.sub(r'[^a-zA-Z0-9_]', '_', table_name)

    # Ensure it starts with a letter or underscore
    if sanitized and not sanitized[0].isalpha() and sanitized[0] != '_':
        sanitized = '_' + sanitized

    # Ensure it's not empty
    if not sanitized:
        sanitized = 'table'

    # Validate the sanitized name
    try:
        validate_identifier(sanitized, "table")
    except SQLSecurityError:
        # If validation fails, use a safe default
        sanitized = f"table_{hash(table_name) % 100000}"

    return sanitized

def flatten_json_object(obj: Any, parent_key: str = "", delimiter: str = NESTED_KEY_DELIMITER) -> Dict[str, Any]:
    """
    Recursively flatten a JSON-like object (nested dicts/lists) into a single-level
    dict, joining nested object keys and list indices with `delimiter`
    (e.g. `customer__address__city`, `items__0__sku`).
    """
    items: Dict[str, Any] = {}

    if isinstance(obj, dict):
        if not obj:
            items[parent_key] = None
            return items
        for key, value in obj.items():
            new_key = f"{parent_key}{delimiter}{key}" if parent_key else str(key)
            items.update(flatten_json_object(value, new_key, delimiter))
    elif isinstance(obj, list):
        if not obj:
            items[parent_key] = None
            return items
        for index, value in enumerate(obj):
            new_key = f"{parent_key}{delimiter}{index}" if parent_key else str(index)
            items.update(flatten_json_object(value, new_key, delimiter))
    else:
        items[parent_key] = obj

    return items

def _write_dataframe_to_sqlite(df: pd.DataFrame, table_name: str) -> Dict[str, Any]:
    """
    Write a DataFrame to the SQLite database and introspect the resulting table,
    shared by all file-format converters (CSV, JSON, JSONL).
    """
    # Clean column names
    df.columns = [col.lower().replace(' ', '_').replace('-', '_') for col in df.columns]

    # Connect to SQLite database
    conn = sqlite3.connect("db/database.db")

    # Write DataFrame to SQLite
    df.to_sql(table_name, conn, if_exists='replace', index=False)

    # Get schema information using safe query execution
    cursor_info = execute_query_safely(
        conn,
        "PRAGMA table_info({table})",
        identifier_params={'table': table_name}
    )
    columns_info = cursor_info.fetchall()

    schema = {}
    for col in columns_info:
        schema[col[1]] = col[2]  # column_name: data_type

    # Get sample data using safe query execution
    cursor_sample = execute_query_safely(
        conn,
        "SELECT * FROM {table} LIMIT 5",
        identifier_params={'table': table_name}
    )
    sample_rows = cursor_sample.fetchall()
    column_names = [col[1] for col in columns_info]
    sample_data = [dict(zip(column_names, row)) for row in sample_rows]

    # Get row count using safe query execution
    cursor_count = execute_query_safely(
        conn,
        "SELECT COUNT(*) FROM {table}",
        identifier_params={'table': table_name}
    )
    row_count = cursor_count.fetchone()[0]

    conn.close()

    return {
        'table_name': table_name,
        'schema': schema,
        'row_count': row_count,
        'sample_data': sample_data
    }

def convert_csv_to_sqlite(csv_content: bytes, table_name: str) -> Dict[str, Any]:
    """
    Convert CSV file content to SQLite table
    """
    try:
        # Sanitize table name
        table_name = sanitize_table_name(table_name)

        # Read CSV into pandas DataFrame
        df = pd.read_csv(io.BytesIO(csv_content))

        return _write_dataframe_to_sqlite(df, table_name)

    except Exception as e:
        raise Exception(f"Error converting CSV to SQLite: {str(e)}")

def convert_json_to_sqlite(json_content: bytes, table_name: str) -> Dict[str, Any]:
    """
    Convert JSON file content to SQLite table
    """
    try:
        # Sanitize table name
        table_name = sanitize_table_name(table_name)

        # Parse JSON
        data = json.loads(json_content.decode('utf-8'))

        # Ensure it's a list of objects
        if not isinstance(data, list):
            raise ValueError("JSON must be an array of objects")

        if not data:
            raise ValueError("JSON array is empty")

        # Convert to pandas DataFrame
        df = pd.DataFrame(data)

        return _write_dataframe_to_sqlite(df, table_name)

    except Exception as e:
        raise Exception(f"Error converting JSON to SQLite: {str(e)}")

def convert_jsonl_to_sqlite(jsonl_content: bytes, table_name: str) -> Dict[str, Any]:
    """
    Convert JSONL (newline-delimited JSON) file content to SQLite table.
    Each non-blank line must be a JSON object; nested objects/lists are
    flattened using `flatten_json_object` before being loaded into a DataFrame.
    """
    try:
        # Sanitize table name
        table_name = sanitize_table_name(table_name)

        lines = jsonl_content.decode('utf-8').splitlines()

        records: List[Dict[str, Any]] = []
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON on line {line_number}: {str(e)}")

            if not isinstance(record, dict):
                raise ValueError(f"Line {line_number}: JSONL records must be JSON objects")

            records.append(flatten_json_object(record))

        if not records:
            raise ValueError("JSONL file is empty")

        # Convert to pandas DataFrame (pandas unions keys across ragged records)
        df = pd.DataFrame(records)

        return _write_dataframe_to_sqlite(df, table_name)

    except Exception as e:
        raise Exception(f"Error converting JSONL to SQLite: {str(e)}")
