"""A reader of a ticks.jsonl that is still being written sees whole rows only: the writer appends a row and flushes, which a reader on the same
file may see half done (a plain append of 120 bytes was seen cut in 3 of 5696 reads on an idle host; a row over the 8 KB buffer is written in
several calls). `support.ticks_rows` is what the simulator tests read the live file with; the product's own live reader, the importer's
`--follow`, waits for the newline in the same way. Run: cd libs/navcore && uv run python tests/test_ticks_rows.py"""

import json
import tempfile
from pathlib import Path

from support import check, finish, ticks_rows

path = Path(tempfile.mkdtemp(prefix="ticks-rows-")) / "ticks.jsonl"
row = json.dumps({"t": 1.0, "event": "plan", "path": [[0.1, 0.2]] * 400})
half = len(row) // 2
with open(path, "w") as f:
    f.write(row + "\n" + row[:half])        # the writer stopped between two writes of the second row
    f.flush()
    try:
        [json.loads(line) for line in path.read_text().splitlines()]
        plain = None
    except json.JSONDecodeError as exc:
        plain = exc
    check("must fail: the whole file split into lines and parsed meets the half row", plain is not None)
    check("the rows read are the whole ones: the half row waits for its end", ticks_rows(path) == [json.loads(row)], len(ticks_rows(path)))
    f.write(row[half:] + "\n")
    f.flush()
    check("... and is read once it is complete", ticks_rows(path) == [json.loads(row)] * 2)
check("a file that is not there yet has no rows", ticks_rows(path.with_name("none.jsonl")) == [])
finish("TICKS ROWS")
