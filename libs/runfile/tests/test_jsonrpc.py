"""The lab's JSON-RPC 2.0 replies (runfile/jsonrpc.py, RFC-0033 §3): one table of codes for every socket server, the request's id
echoed in every reply to a request that has one, a line that is not JSON answered, not dropped.
Run: cd libs/runfile && uv run python tests/test_jsonrpc.py"""

import json

from helpers import Checks
from runfile import jsonrpc

check = Checks("JSON-RPC")


class Refusal(Exception):
    """What robotgate.GateError is to answer(): an exception that says its own -32000 reply (`to_rpc`)."""

    def to_rpc(self):
        return {"code": -32000, "message": "held", "data": {"gate": "held", "protocol": 1}}


def call(method, params):
    if method == "refuse":
        raise Refusal()
    if method == "echo":
        return params
    if method == "boom":
        return {}["missing"]
    raise jsonrpc.UnknownMethod(method)


ok = jsonrpc.answer(b'{"jsonrpc": "2.0", "id": 7, "method": "echo", "params": {"a": 1}}', call)
check("a result carries the request's id", ok == {"jsonrpc": "2.0", "id": 7, "result": {"a": 1}}, ok)
unknown = jsonrpc.answer(json.dumps({"id": 8, "method": "no.such"}), call)
check("an unknown method is -32601, the id echoed, the method named", unknown["id"] == 8 and unknown["error"]["code"] == -32601
      and "no.such" in unknown["error"]["message"], unknown)
inside = jsonrpc.answer(json.dumps({"id": 9, "method": "boom"}), call)
check("a KeyError inside a handler is -32603 (internal), named as KeyError, never 'no method'", inside["id"] == 9
      and inside["error"]["code"] == -32603 and "KeyError" in inside["error"]["message"]
      and "no method" not in inside["error"]["message"], inside)
bad = jsonrpc.answer(b"{not json", call)
check("a line that is not JSON is -32700 with id null (its id cannot be read)", bad["id"] is None and bad["error"]["code"] == -32700, bad)
noname = jsonrpc.answer(json.dumps({"id": 10, "params": {}}), call)
check("a request without a method is -32600, the id echoed", noname["id"] == 10 and noname["error"]["code"] == -32600, noname)
listed = jsonrpc.answer(b"[1, 2]", call)
check("a request that is not an object is -32600 with id null", listed["id"] is None and listed["error"]["code"] == -32600, listed)
bad_params = jsonrpc.answer(json.dumps({"id": 14, "method": "echo", "params": [1, 2]}), call)
check("params that are not an object are -32600 (not an internal error), the id echoed", bad_params["id"] == 14
      and bad_params["error"]["code"] == -32600 and "params" in bad_params["error"]["message"], bad_params)
try:
    jsonrpc.read_request(json.dumps({"id": 15, "params": {}}))
    read = None
except jsonrpc.BadRequest as e:
    read = e.reply
check("read_request is what answer reads a line with: a line that is no request is a BadRequest holding the reply to send",
      read is not None and read["id"] == 15 and read["error"]["code"] == -32600
      and jsonrpc.read_request(b'{"id": 16, "method": "echo", "params": {"a": 1}}') == ("echo", 16, {"a": 1}), read)
no_params = jsonrpc.answer(json.dumps({"id": 11, "method": "echo"}), call)
check("no params is an empty object", no_params["result"] == {}, no_params)
refused = jsonrpc.error(12, jsonrpc.REFUSED, "held", {"gate": "held"})
check("a refusal the server means (the gate's) is -32000 with its data", refused == {"jsonrpc": "2.0", "id": 12, "error": {
      "code": -32000, "message": "held", "data": {"gate": "held"}}}, refused)
refusal = jsonrpc.answer(json.dumps({"id": 13, "method": "refuse"}), call)
check("an exception that carries its own reply (to_rpc) is answered as that -32000, the id echoed", refusal == {
      "jsonrpc": "2.0", "id": 13, "error": {"code": -32000, "message": "held", "data": {"gate": "held", "protocol": 1}}}, refusal)
check("UnknownMethod is a KeyError (a caller that catches KeyError for 'no method' still does)",
      issubclass(jsonrpc.UnknownMethod, KeyError))

check.done()
