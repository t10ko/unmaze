"""Highlight source code without third-party dependencies."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from unmaze.markup import esc


JS_TS_KEYWORDS = {
    "import", "from", "export", "default", "as", "type", "interface", "enum",
    "implements", "extends", "class", "function", "const", "let", "var",
    "return", "if", "else", "for", "of", "in", "while", "do", "switch", "case",
    "break", "continue", "try", "catch", "finally", "throw", "new", "async",
    "await", "typeof", "instanceof", "readonly", "private", "public",
    "protected", "static", "yield", "void", "delete", "super", "this",
}

PY_KEYWORDS = {
    "def", "class", "import", "from", "as", "return", "if", "elif", "else",
    "for", "in", "while", "try", "except", "finally", "raise", "with", "async",
    "await", "yield", "lambda", "pass", "break", "continue", "and", "or",
    "not", "is", "global", "nonlocal", "assert", "del", "match", "case",
}

GO_RS_JAVA_KEYWORDS = {
    "func", "package", "struct", "interface", "type", "defer", "go", "chan",
    "select", "map", "range", "fallthrough", "fn", "pub", "mod", "use", "impl",
    "trait", "mut", "let", "const", "static", "match", "where", "crate", "self",
    "super", "enum", "unsafe", "async", "await", "move", "ref", "return", "if",
    "else", "for", "in", "while", "loop", "break", "continue", "class", "void",
    "public", "private", "protected", "final", "new", "try", "catch", "throw",
}

SQL_KEYWORDS = {
    "CREATE", "ALTER", "DROP", "TABLE", "INDEX", "VIEW", "UNIQUE", "PRIMARY",
    "FOREIGN", "KEY", "REFERENCES", "INSERT", "INTO", "VALUES", "UPDATE", "SET",
    "DELETE", "SELECT", "FROM", "WHERE", "JOIN", "LEFT", "RIGHT", "INNER",
    "OUTER", "ON", "CONFLICT", "DO", "NOTHING", "RETURNING", "AND", "OR", "NOT",
    "IN", "IS", "NULL", "DEFAULT", "CHECK", "CONSTRAINT", "ORDER", "BY",
    "GROUP", "HAVING", "LIMIT", "OFFSET", "AS", "DISTINCT", "EXISTS", "CASE",
    "WHEN", "THEN", "ELSE", "END", "CASCADE", "IF", "WITH", "BEGIN", "COMMIT",
}

SQL_TYPES = {
    "TEXT", "VARCHAR", "CHAR", "INTEGER", "INT", "SMALLINT", "BIGINT",
    "BOOLEAN", "BOOL", "TIMESTAMPTZ", "TIMESTAMP", "DATE", "TIME", "UUID",
    "JSON", "JSONB", "NUMERIC", "DECIMAL", "REAL", "FLOAT", "SERIAL",
    "BIGSERIAL", "BYTEA",
}

COMMON_TYPES = {
    "string", "number", "boolean", "unknown", "any", "never", "object",
    "symbol", "bigint", "str", "int", "float", "bool", "bytes", "list", "dict",
    "tuple", "set", "u8", "u16", "u32", "u64", "usize", "i8", "i16", "i32",
    "i64", "isize", "f32", "f64",
}

LITERAL_CONSTS = {
    "true", "false", "null", "undefined", "True", "False", "None", "nil", "NaN",
}

TOKEN_SLASHS_RE = re.compile(
    r"(?P<cmt>//.*$|/\*.*?\*/)"
    r"|(?P<str>\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`)"
    r"|(?P<dec>@[A-Za-z_]\w*)"
    r"|(?P<num>\b(?:0x[0-9a-fA-F_]+|\d[\d_]*(?:\.[\d_]+)?)\b)"
    r"|(?P<ident>\b[A-Za-z_]\w*\b)"
)

TOKEN_HASH_RE = re.compile(
    r"(?P<cmt>#.*$)"
    r"|(?P<str>\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''|\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
    r"|(?P<dec>@[A-Za-z_]\w*)"
    r"|(?P<num>\b(?:0x[0-9a-fA-F_]+|\d[\d_]*(?:\.[\d_]+)?)\b)"
    r"|(?P<ident>\b[A-Za-z_]\w*\b)"
)

TOKEN_SQL_RE = re.compile(
    r"(?P<cmt>--.*$|/\*.*?\*/)"
    r"|(?P<str>'(?:[^']|'')*'|\"(?:[^\"\\]|\\.)*\")"
    r"|(?P<num>\b\d[\d_]*(?:\.[\d_]+)?\b|\$\d+)"
    r"|(?P<ident>\b[A-Za-z_]\w*\b)"
)

TOKEN_DATA_RE = re.compile(
    r"(?P<cmt>#.*$)"
    r"|(?P<key>^\s*\"(?:[^\"\\]|\\.)*\"(?=\s*:)|^\s*[A-Za-z0-9_.-]+(?=\s*:))"
    r"|(?P<str>\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
    r"|(?P<num>\b-?\d+(?:\.\d+)?\b)"
    r"|(?P<ident>\b(?:true|false|null|yes|no)\b)"
)


def detect_lang_family(file_path: str) -> str:
    ext = PurePosixPath(file_path).suffix.lower()
    if ext in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}:
        return "jsts"
    if ext in {".py", ".pyi"}:
        return "py"
    if ext in {".sql"}:
        return "sql"
    if ext in {".go", ".rs", ".java", ".kt", ".swift", ".c", ".h", ".cpp", ".hpp", ".cs", ".proto", ".scala"}:
        return "clike"
    if ext in {".json", ".yaml", ".yml", ".toml"}:
        return "data"
    if ext in {".sh", ".bash", ".zsh", ".rb", ".pl"}:
        return "hash"
    return "plain"


def highlight_code_line(text: str, lang: str) -> str:
    """Return XSS-safe HTML spans for a single source line."""
    if not text or lang == "plain":
        return esc(text)

    if lang == "sql":
        pattern = TOKEN_SQL_RE
        kw_set = SQL_KEYWORDS
    elif lang in {"py", "hash"}:
        pattern = TOKEN_HASH_RE
        kw_set = PY_KEYWORDS
    elif lang == "data":
        pattern = TOKEN_DATA_RE
        kw_set = set()
    else:
        pattern = TOKEN_SLASHS_RE
        kw_set = JS_TS_KEYWORDS if lang == "jsts" else GO_RS_JAVA_KEYWORDS

    out: list[str] = []
    pos = 0
    length = len(text)

    for m in pattern.finditer(text):
        start, end = m.span()
        if start > pos:
            out.append(esc(text[pos:start]))
        tok = m.group(0)
        group = m.lastgroup

        if group == "cmt":
            out.append(f'<span class="tok-cmt">{esc(tok)}</span>')
        elif group == "str":
            out.append(f'<span class="tok-str">{esc(tok)}</span>')
        elif group == "key":
            out.append(f'<span class="tok-fn">{esc(tok)}</span>')
        elif group == "dec":
            out.append(f'<span class="tok-typ">{esc(tok)}</span>')
        elif group == "num":
            out.append(f'<span class="tok-num">{esc(tok)}</span>')
        elif group == "ident":
            upper_tok = tok.upper()
            if lang == "sql":
                if upper_tok in SQL_KEYWORDS:
                    out.append(f'<span class="tok-kw">{esc(tok)}</span>')
                elif upper_tok in SQL_TYPES:
                    out.append(f'<span class="tok-typ">{esc(tok)}</span>')
                elif end < length and text[end] == "(":
                    out.append(f'<span class="tok-fn">{esc(tok)}</span>')
                else:
                    out.append(esc(tok))
            elif lang == "data":
                out.append(f'<span class="tok-num">{esc(tok)}</span>')
            else:
                if tok in kw_set:
                    out.append(f'<span class="tok-kw">{esc(tok)}</span>')
                elif tok in LITERAL_CONSTS:
                    out.append(f'<span class="tok-num">{esc(tok)}</span>')
                elif tok in COMMON_TYPES or (tok[0].isupper() and any(c.islower() for c in tok[1:])):
                    out.append(f'<span class="tok-typ">{esc(tok)}</span>')
                elif end < length and text[end] == "(":
                    out.append(f'<span class="tok-fn">{esc(tok)}</span>')
                else:
                    out.append(esc(tok))
        else:
            out.append(esc(tok))
        pos = end

    if pos < length:
        out.append(esc(text[pos:]))

    return "".join(out)
