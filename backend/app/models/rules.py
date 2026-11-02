"""SQL snippets for CHECK constraints that several tables share (DatabaseSchema.md §2)."""


def inside_istanbul(column: str) -> str:
    """The point lies in a generous Istanbul box; its job is to reject swapped lon/lat."""
    return (
        f"ST_X({column}::geometry) BETWEEN 27.9 AND 30.0"
        f" AND ST_Y({column}::geometry) BETWEEN 40.7 AND 41.7"
    )


def http_link(column: str) -> str:
    """Only http(s) links reach the UI; OpenStreetMap data is open to anyone."""
    return f"{column} ~* '^https?://' AND char_length({column}) <= 2000"


def max_length(column: str, limit: int) -> str:
    return f"char_length({column}) <= {limit}"
