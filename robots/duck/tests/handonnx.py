"""A tiny ONNX written by hand (protobuf wire format), so the tests need no onnx package: obs (1, width) -> MatMul(W) -> Add(b) -> action (1, 3)."""

import json
import struct
from pathlib import Path


def varint(n):
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def vi(num, n):
    return varint(num << 3) + varint(n)


def ld(num, data):
    return varint(num << 3 | 2) + varint(len(data)) + data


def text(num, s):
    return ld(num, s.encode())


def tensor(name, dims, values):
    return b"".join(vi(1, d) for d in dims) + vi(2, 1) + text(8, name) + ld(9, struct.pack(f"<{len(values)}f", *values))


def value_info(name, dims):
    shape = b"".join(ld(1, vi(1, d)) for d in dims)
    return text(1, name) + ld(2, ld(1, vi(1, 1) + ld(2, shape)))


DECLARED = {"robot": "duck", "layer": "local_controller"}


def write_onnx(path, weights, bias, input_name="obs", output_name="action", width=1343, meta=None, declare=True):
    """A model with the duck's declaration (ADR-0028 decision 3): in its metadata when it has some, else in a sidecar; declare=False, none."""
    nodes = ld(1, text(1, input_name) + text(1, "w") + text(2, "mm") + text(4, "MatMul")) + \
        ld(1, text(1, "mm") + text(1, "b") + text(2, output_name) + text(4, "Add"))
    graph = nodes + text(2, "g") + ld(5, tensor("w", [width, 3], weights)) + ld(5, tensor("b", [1, 3], bias)) + \
        ld(11, value_info(input_name, [1, width])) + ld(12, value_info(output_name, [1, 3]))
    if meta and declare:
        meta = {**meta, **DECLARED}
    props = b"".join(ld(14, text(1, k) + text(2, v)) for k, v in (meta or {}).items())
    path.write_bytes(vi(1, 8) + text(2, "test") + ld(7, graph) + ld(8, text(1, "") + vi(2, 17)) + props)
    if declare and not meta:
        Path(str(path) + ".json").write_text(json.dumps(DECLARED))
    return path
