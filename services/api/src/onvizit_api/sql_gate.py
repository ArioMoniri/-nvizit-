"""The SQL explorer's gate: which text may reach the database at all (:mod:`onvizit_api.sql_explorer`).

The gate is the first of three layers. The database is the second and decides on its own: the query runs in
a READ ONLY transaction as ``onvizit_readonly``, a role with SELECT on the masked views of the ``explorer``
schema and nothing else, under a statement timeout. The third is the views themselves: no raw TC number,
phone, name or patient text is in any of them.

What passes here is one read statement and nothing else:

- one statement (a trailing ``;`` is dropped), beginning with SELECT, WITH, VALUES or TABLE;
- no word that writes, locks or makes a table (INSERT, UPDATE, DELETE, MERGE, INTO, FOR SHARE ...);
- every function called is on :data:`ALLOWED_FUNCTIONS`, a closed list of pure built-ins, in
  ``pg_catalog`` when qualified. A function that is not on the list is refused, whatever it does: so
  ``pg_sleep``, ``set_config``, ``dblink``, the large-object and file functions, advisory locks,
  ``nextval`` and the ``*_to_xml`` functions that run a query given as text never run;
- no positional parameter, no ``U&`` escape and no backslash outside a string.

The tokenizer knows PostgreSQL's comments (nested ``/* */``), strings (``'...'``, ``E'...'``, dollar quotes)
and quoted identifiers, so a word inside a string or comment is never taken for a keyword, and a keyword
hidden in quotes is still seen as the identifier it is. Anything it cannot read is refused.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_SQL_CHARS = 20_000

#: Words that begin the one statement the explorer runs.
STARTS = frozenset({"select", "with", "values", "table"})

#: Words that write, lock or create something, wherever they stand (unquoted). ``into`` covers SELECT INTO,
#: ``share`` and ``update`` the row locks (FOR SHARE, FOR KEY SHARE, FOR [NO KEY] UPDATE).
FORBIDDEN_WORDS = frozenset(
    {
        "insert",
        "update",
        "delete",
        "merge",
        "into",
        "share",
        "nowait",
        "copy",
        "create",
        "alter",
        "drop",
        "truncate",
        "grant",
        "revoke",
        "set",
        "reset",
        "lock",
        "call",
        "do",
        "execute",
        "prepare",
        "deallocate",
        "discard",
        "listen",
        "notify",
        "unlisten",
        "vacuum",
        "analyze",
        "analyse",
        "cluster",
        "reindex",
        "refresh",
        "comment",
        "security",
        "load",
        "import",
        "checkpoint",
        "begin",
        "commit",
        "rollback",
        "savepoint",
        "release",
        "explain",
        "declare",
    }
)

#: Grammar words that may be followed by ``(`` without being a function call.
STRUCTURAL = frozenset(
    {
        "all",
        "and",
        "any",
        "array",
        "as",
        "between",
        "by",
        "case",
        "cast",
        "coalesce",
        "cube",
        "distinct",
        "else",
        "except",
        "exists",
        "extract",
        "filter",
        "from",
        "greatest",
        "group",
        "grouping",
        "having",
        "ilike",
        "in",
        "intersect",
        "is",
        "join",
        "lateral",
        "least",
        "like",
        "limit",
        "materialized",
        "not",
        "nullif",
        "offset",
        "on",
        "or",
        "over",
        "overlay",
        "position",
        "rollup",
        "row",
        "select",
        "sets",
        "similar",
        "some",
        "substring",
        "then",
        "trim",
        "union",
        "using",
        "values",
        "when",
        "where",
        "window",
        "with",
        "within",
    }
)

#: Built-ins the explorer may call: aggregates, window functions, text, numbers, dates, arrays and JSON.
#: Each one only computes from its arguments: none sleeps, reads a file or the network, takes a lock,
#: changes a setting or a sequence, or runs SQL given as text. Those that build a long text from a number
#: (``repeat``, ``lpad``, ``rpad``) are left out: one call could ask the pod for a gigabyte.
ALLOWED_FUNCTIONS = frozenset(
    """
    count sum avg min max bool_and bool_or every string_agg array_agg json_agg jsonb_agg json_object_agg
    jsonb_object_agg percentile_cont percentile_disc mode stddev stddev_pop stddev_samp variance var_pop
    var_samp corr covar_pop covar_samp
    row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value
    lower upper initcap length char_length character_length octet_length bit_length left right
    ltrim rtrim btrim replace translate split_part strpos starts_with concat concat_ws format reverse
    md5 encode to_hex regexp_replace regexp_match regexp_matches regexp_split_to_array
    regexp_split_to_table regexp_count regexp_like regexp_substr regexp_instr string_to_array
    array_to_string array_length array_position array_positions array_append array_prepend array_cat
    array_remove array_replace cardinality unnest array_dims array_lower array_upper quote_ident
    quote_literal quote_nullable
    to_char to_date to_timestamp to_number now clock_timestamp statement_timestamp transaction_timestamp
    date_trunc date_part date_bin age make_date make_time make_timestamp make_timestamptz make_interval
    justify_days justify_hours justify_interval isfinite timezone date
    abs ceil ceiling floor round trunc sign mod power sqrt cbrt exp ln log log10 pi div width_bucket
    num_nulls num_nonnulls pg_typeof
    jsonb_array_length json_array_length jsonb_typeof json_typeof jsonb_each jsonb_each_text json_each
    json_each_text jsonb_object_keys json_object_keys jsonb_array_elements jsonb_array_elements_text
    json_array_elements json_array_elements_text jsonb_extract_path jsonb_extract_path_text
    json_extract_path json_extract_path_text jsonb_build_object json_build_object jsonb_build_array
    json_build_array to_jsonb to_json jsonb_pretty jsonb_strip_nulls json_strip_nulls jsonb_path_query
    jsonb_path_exists jsonb_path_match jsonb_path_query_array jsonb_path_query_first row_to_json
    array_to_json
    generate_series generate_subscripts
    """.split()
)


class SqlRejected(ValueError):
    """The text may not run. ``reason`` is a code; ``word`` the word that decided it, when there is one."""

    def __init__(self, reason: str, word: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.word = word


@dataclass(frozen=True)
class Token:
    kind: str  # word, qword (quoted identifier), string, number, punct, op
    text: str
    #: The identifier as PostgreSQL resolves it: lower-cased when unquoted, as written when quoted.
    value: str = ""
    #: Offset just after the token in the text.
    end: int = 0


_WORD = re.compile(r"[A-Za-z_\u0080-\uffff][A-Za-z0-9_$\u0080-\uffff]*")
_NUMBER = re.compile(r"(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d+)?")
_DOLLAR_TAG = re.compile(r"\$([A-Za-z_\u0080-\uffff][A-Za-z0-9_\u0080-\uffff]*)?\$")
_OP_CHARS = set("+-*/<>=~!@#%^&|`?")


def _string_end(sql: str, i: int, backslash: bool) -> int:
    """Index after the closing quote of the string whose opening ``'`` is at ``i``."""
    j = i + 1
    n = len(sql)
    while j < n:
        ch = sql[j]
        if backslash and ch == "\\":
            j += 2
            continue
        if ch == "'":
            if j + 1 < n and sql[j + 1] == "'":
                j += 2
                continue
            return j + 1
        j += 1
    raise SqlRejected("unterminated_string")


def tokenize(sql: str) -> list[Token]:
    out: list[Token] = []
    i, n = 0, len(sql)

    def add(kind: str, start: int, stop: int, value: str = "") -> None:
        out.append(Token(kind, sql[start:stop], value, stop))

    while i < n:
        ch = sql[i]
        if ch.isspace():
            i += 1
        elif sql.startswith("--", i):
            end = sql.find("\n", i)
            i = n if end < 0 else end + 1
        elif sql.startswith("/*", i):
            depth, j = 1, i + 2
            while depth:
                if j >= n:
                    raise SqlRejected("unterminated_comment")
                if sql.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                elif sql.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            i = j
        elif ch in "uU" and sql.startswith("&", i + 1):
            raise SqlRejected("unicode_escape")
        elif ch in "eE" and sql.startswith("'", i + 1):
            j = _string_end(sql, i + 1, backslash=True)
            add("string", i, j)
            i = j
        elif ch in "bBxXnN" and sql.startswith("'", i + 1):
            j = _string_end(sql, i + 1, backslash=False)
            add("string", i, j)
            i = j
        elif ch == "'":
            j = _string_end(sql, i, backslash=False)
            add("string", i, j)
            i = j
        elif ch == '"':
            j = i + 1
            while True:
                end = sql.find('"', j)
                if end < 0:
                    raise SqlRejected("unterminated_identifier")
                if sql.startswith('"', end + 1):
                    j = end + 2
                    continue
                break
            name = sql[i + 1 : end].replace('""', '"')
            if not name:
                raise SqlRejected("empty_identifier")
            add("qword", i, end + 1, name)
            i = end + 1
        elif ch == "$":
            tag = _DOLLAR_TAG.match(sql, i)
            if tag:
                close = sql.find(tag.group(0), tag.end())
                if close < 0:
                    raise SqlRejected("unterminated_string")
                j = close + len(tag.group(0))
                add("string", i, j)
                i = j
            else:
                raise SqlRejected("parameter")
        elif ch.isdigit() or (ch == "." and i + 1 < n and sql[i + 1].isdigit()):
            m = _NUMBER.match(sql, i)
            assert m is not None
            add("number", i, m.end())
            i = m.end()
        elif _WORD.match(sql, i):
            m = _WORD.match(sql, i)
            assert m is not None
            add("word", i, m.end(), m.group(0).lower())
            i = m.end()
        elif sql.startswith("::", i):
            add("punct", i, i + 2)
            i += 2
        elif ch in "(),;.[]:":
            add("punct", i, i + 1)
            i += 1
        elif ch in _OP_CHARS:
            j = i
            while j < n and sql[j] in _OP_CHARS and not sql.startswith(("--", "/*"), j):
                j += 1
            add("op", i, j)
            i = j
        elif ch == "\\":
            raise SqlRejected("backslash")
        else:
            raise SqlRejected("unreadable")
    return out


def _is_word(t: Token, *values: str) -> bool:
    return t.kind == "word" and t.value in values


def _closing(tokens: list[Token], i: int) -> int:
    """Index of the ``)`` that closes the ``(`` at ``i``."""
    depth = 0
    for j in range(i, len(tokens)):
        if tokens[j].text == "(" and tokens[j].kind == "punct":
            depth += 1
        elif tokens[j].text == ")" and tokens[j].kind == "punct":
            depth -= 1
            if depth == 0:
                return j
    raise SqlRejected("unbalanced_parentheses")


def _is_cte_columns(tokens: list[Token], paren: int) -> bool:
    """``name (a, b) AS [NOT] [MATERIALIZED] (``: the column list of a WITH query, not a call."""
    j = _closing(tokens, paren) + 1
    if j >= len(tokens) or not _is_word(tokens[j], "as"):
        return False
    j += 1
    while j < len(tokens) and _is_word(tokens[j], "not", "materialized"):
        j += 1
    return j < len(tokens) and tokens[j].text == "(" and tokens[j].kind == "punct"


def check(sql: str) -> str:
    """The statement to run (``sql`` without its trailing semicolons), or :class:`SqlRejected`."""
    if len(sql) > MAX_SQL_CHARS:
        raise SqlRejected("too_long")
    tokens = tokenize(sql)
    while tokens and tokens[-1].kind == "punct" and tokens[-1].text == ";":
        tokens.pop()
    if not tokens:
        raise SqlRejected("empty")
    if any(t.kind == "punct" and t.text == ";" for t in tokens):
        raise SqlRejected("multiple_statements")
    depth = 0
    for t in tokens:
        if t.kind == "punct" and t.text == "(":
            depth += 1
        elif t.kind == "punct" and t.text == ")":
            depth -= 1
            if depth < 0:
                raise SqlRejected("unbalanced_parentheses")
    if depth:
        raise SqlRejected("unbalanced_parentheses")
    first = next((t for t in tokens if not (t.kind == "punct" and t.text == "(")), None)
    if first is None or first.kind != "word" or first.value not in STARTS:
        raise SqlRejected("not_a_query", first.text if first is not None else "")
    for t in tokens:
        if t.kind == "word" and t.value in FORBIDDEN_WORDS:
            raise SqlRejected("forbidden_word", t.text)
    for i, t in enumerate(tokens[:-1]):
        nxt = tokens[i + 1]
        if t.kind not in ("word", "qword") or not (nxt.kind == "punct" and nxt.text == "("):
            continue
        if t.kind == "word" and t.value in STRUCTURAL:
            continue
        prev = tokens[i - 1] if i else None
        if prev is not None and (_is_word(prev, "as") or (prev.kind == "punct" and prev.text == "::")):
            continue  # a type with a modifier (CAST(x AS numeric(10, 2)), x::varchar(8)) or an alias list
        if _is_cte_columns(tokens, i + 1):
            continue
        if prev is not None and prev.kind == "punct" and prev.text == ".":
            schema = tokens[i - 2] if i >= 2 else None
            if schema is None or schema.kind not in ("word", "qword") or schema.value != "pg_catalog":
                raise SqlRejected("function_not_allowed", t.text)
        if t.value not in ALLOWED_FUNCTIONS:
            raise SqlRejected("function_not_allowed", t.text)
    # What follows the last token is whitespace, comments and semicolons: it is left out.
    return sql[: tokens[-1].end]
