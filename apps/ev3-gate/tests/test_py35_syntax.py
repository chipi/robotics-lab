"""The brick program is written for Python 3.5 (believed to be ev3dev's last release; not verified on a brick). This host runs 3.12, which
would accept what 3.5 cannot, so the file is held to 3.5 by its tokens and its tree: no f-strings, no `:=`, no variable annotations, no
`from __future__ import annotations`, no numeric underscores, and none of the newer standard library the brick would lack
(dataclasses, secrets, `capture_output`, removeprefix/removesuffix). The checker is itself checked against a sample of each.
Run: make test-ev3"""

import ast
import io
import tokenize

from ev3test import PROGRAM, check, finish

BANNED_MODULES = {"dataclasses", "secrets", "zoneinfo", "tomllib", "contextvars"}      # 3.6 to 3.11
BANNED_ATTRS = {"removeprefix", "removesuffix"}


def problems(source: str) -> list:
    out = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        name = tokenize.tok_name.get(tok.type, "")
        if name.startswith("FSTRING"):
            out.append(f"line {tok.start[0]}: an f-string")
        elif tok.type == tokenize.STRING and "f" in tok.string[:tok.string.index(tok.string[-1])].lower():     # 3.11 and older tokenize it whole
            out.append(f"line {tok.start[0]}: an f-string")
        elif tok.type == tokenize.OP and tok.string == ":=":
            out.append(f"line {tok.start[0]}: the walrus operator")
        elif tok.type == tokenize.NUMBER and "_" in tok.string:
            out.append(f"line {tok.start[0]}: an underscore in a number")
    try:
        tree = ast.parse(source, feature_version=(3, 5))
    except SyntaxError as exc:
        return out + [f"line {exc.lineno}: not Python 3.5 syntax: {exc.msg}"]
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign):
            out.append(f"line {node.lineno}: a variable annotation")
        elif isinstance(node, ast.ImportFrom) and node.module == "__future__" and any(a.name == "annotations" for a in node.names):
            out.append(f"line {node.lineno}: from __future__ import annotations")
        elif isinstance(node, ast.Import) and any(a.name.split(".")[0] in BANNED_MODULES for a in node.names):
            out.append(f"line {node.lineno}: an import the brick's Python lacks")
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in BANNED_MODULES:
            out.append(f"line {node.lineno}: an import the brick's Python lacks")
        elif isinstance(node, ast.Attribute) and node.attr in BANNED_ATTRS:
            out.append(f"line {node.lineno}: .{node.attr}() is 3.9")
        elif isinstance(node, ast.keyword) and node.arg in {"capture_output"}:
            out.append(f"line {node.value.lineno}: capture_output= is 3.7")
        elif isinstance(node, (ast.NamedExpr, ast.Match)):
            out.append(f"line {node.lineno}: syntax newer than 3.5")
        elif isinstance(node, ast.FormattedValue):
            out.append(f"line {node.lineno}: an f-string")
    return out


# the checker catches each thing it is for
SAMPLES = {
    "an f-string": 'x = 1\ny = f"{x}"\n',
    "an rf-string": 'x = 1\ny = rf"{x}"\n',
    "the walrus": "if (n := 3):\n    pass\n",
    "a variable annotation": "x: int = 3\n",
    "the future import": "from __future__ import annotations\n",
    "a number with an underscore": "x = 1_000\n",
    "dataclasses": "import dataclasses\n",
    "secrets": "from secrets import token_hex\n",
    "removeprefix": "'abc'.removeprefix('a')\n",
    "capture_output": "import subprocess\nsubprocess.run(['x'], capture_output=True)\n",
}
for what, src in SAMPLES.items():
    check(f"the checker flags {what}", len(problems(src)) > 0, problems(src))
check("and passes a 3.5 line (format, a function annotation)", problems("def f(a: int) -> str:\n    return '{}'.format(a)\n") == [])

found = problems(open(PROGRAM).read())
check(f"the brick program ({PROGRAM}) has nothing newer than Python 3.5", found == [], found)
finish("test_py35_syntax")
