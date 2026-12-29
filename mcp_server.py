import json
import sys
import urllib.request

BASE_URL = "http://127.0.0.1:5056"


def _post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


TOOLS = [
    {
        "name": "find",
        "description": "Search and rank sources by trust, role fit, and freshness.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "role": {"type": "string", "default": "general"},
                "freshness": {"type": "string", "default": ""},
            },
            "required": ["query"],
        },
    },
    {
        "name": "inspect",
        "description": "Inspect a page outline, raw token count, and security/claim warnings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "query": {"type": "string", "default": ""},
            },
            "required": ["url"],
        },
    },
    {
        "name": "open_slice",
        "description": "Open a sanitized section slice with token savings and claim verification.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "slice_id": {"type": "string"},
            },
            "required": ["url", "slice_id"],
        },
    },
]


def handle_message(msg: dict):
    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "quackathon-agent-search", "version": "1.0.0"},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params", {})
        name = params.get("name")
        args = params.get("arguments", {})
        try:
            if name == "find":
                data = _post("/find", args)
            elif name == "inspect":
                data = _post("/inspect", args)
            elif name == "open_slice":
                data = _post("/open", args)
            else:
                return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"content": [{"type": "text", "text": json.dumps(data, indent=2)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True},
            }
    if msg_id is not None:
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        resp = handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()