#!/usr/bin/env python3
"""Scripted ACP agent used by the tests (JSON-RPC over stdio, one message per line).

Behaviour is selected by markers in the prompt text:

* ``CRASH``      exit immediately without answering
* ``ERROR``      answer the prompt request with a JSON-RPC error
* ``PERMISSION`` ask the client for permission, report the chosen outcome
* ``FS``         ask the client for ``fs/read_text_file``, report the error code
* ``SLOW``       stream a chunk, then wait until ``session/cancel`` (stopReason cancelled)
* ``HANG``       ignore cancel as well (client must give up)
* ``JSON:<name>`` reply with canned JSON/text from the ``CANNED`` table (used for world generation)
* anything else  echo ``echo:<last 40 chars of prompt>`` in two streamed chunks
"""
import json
import os
import sys
import threading

CANNED = {
    "themes": '{"themes": ["Sunken Library", "Neon Swamp", "Salt Mine", "Glass Desert", "Moth Court"]}',
    "single_theme": "Sunken Library",
    "title": "The Drowned Stacks",
    "plot": "A librarian descends to recover the last dry book.",
    "mechanics": json.dumps({"mechanics": [
        {"name": "Ink", "description": "Ink runs out", "rules": "lose 1 per step"},
        {"name": "Damp", "description": "Pages swell", "rules": "none"}]}),
    "items": json.dumps({"items": [
        {"name": "Quill", "description": "Writes", "mechanic": "Ink", "ascii_symbol": "/", "rarity": "common"},
        {"name": "Ledger", "description": "Heavy", "mechanic": "Damp", "ascii_symbol": "LONG", "rarity": "rare"}]}),
}

out_lock = threading.Lock()
cancelled = threading.Event()
sessions = 0


def send(obj):
    with out_lock:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()


def chunk(session_id, text):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {
        "sessionId": session_id,
        "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}})


responses = {}
response_events = {}


def call_client(method, params, rid):
    event = threading.Event()
    response_events[rid] = event
    send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
    event.wait(10)
    return responses.pop(rid, {})


def canned_for(text):
    low = text.lower()
    if "5 different" in low:
        return CANNED["themes"]
    if "unique theme" in low:
        return CANNED["single_theme"]
    if "compelling title" in low:
        return CANNED["title"]
    if "plot" in low and "mechanics" not in low:
        return CANNED["plot"]
    if "game mechanics" in low and "items for a game" not in low:
        return CANNED["mechanics"]
    if "items for a game" in low:
        return CANNED["items"]
    return None


def handle_prompt(req):
    params = req["params"]
    sid = params["sessionId"]
    text = " ".join(p.get("text", "") for p in params["prompt"])
    cancelled.clear()
    if "CRASH" in text:
        os._exit(3)
    if "ERROR" in text:
        send({"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32603, "message": "boom"}})
        return
    if "PERMISSION" in text:
        res = call_client("session/request_permission", {
            "sessionId": sid,
            "toolCall": {"toolCallId": "t1", "title": "rm -rf", "kind": "execute", "status": "pending"},
            "options": [{"optionId": "a", "name": "Allow", "kind": "allow_once"},
                        {"optionId": "r", "name": "Reject", "kind": "reject_once"}]}, 9001)
        outcome = res.get("result", {}).get("outcome", {})
        chunk(sid, f"outcome={outcome.get('outcome')}:{outcome.get('optionId')}")
    elif "FS" in text:
        res = call_client("fs/read_text_file", {"sessionId": sid, "path": "/etc/passwd"}, 9002)
        chunk(sid, f"fs_error={res.get('error', {}).get('code')}")
    elif "SLOW" in text or "HANG" in text:
        chunk(sid, "working")
        if "HANG" in text:
            threading.Event().wait(30)
        cancelled.wait(30)
        send({"jsonrpc": "2.0", "id": req["id"], "result": {"stopReason": "cancelled"}})
        return
    else:
        canned = canned_for(text)
        if canned is not None:
            half = len(canned) // 2
            chunk(sid, canned[:half])
            chunk(sid, canned[half:])
        else:
            chunk(sid, "echo:")
            chunk(sid, text[-40:])
    send({"jsonrpc": "2.0", "id": req["id"], "result": {"stopReason": "end_turn"}})


def main():
    global sessions
    for line in sys.stdin:
        msg = json.loads(line)
        method = msg.get("method")
        if method is None:  # response to one of our requests
            responses[msg["id"]] = msg
            ev = response_events.get(msg["id"])
            if ev:
                ev.set()
        elif method == "initialize":
            send({"jsonrpc": "2.0", "id": msg["id"], "result": {
                "protocolVersion": 1, "agentInfo": {"name": "fake-agent", "version": "0"},
                "agentCapabilities": {}, "authMethods": []}})
        elif method == "session/new":
            sessions += 1
            send({"jsonrpc": "2.0", "id": msg["id"], "result": {
                "sessionId": f"s{sessions}",
                "configOptions": [{"id": "model", "name": "Model", "type": "select", "currentValue": "fast",
                                   "options": [{"value": "fast", "name": "Fast"}, {"value": "smart", "name": "Smart"}]},
                                  {"id": "mode", "name": "Mode", "type": "select", "currentValue": "auto",
                                   "options": [{"value": "default", "name": "Manual"}, {"value": "auto", "name": "Auto"}]}]}})
        elif method == "session/set_config_option":
            send({"jsonrpc": "2.0", "id": msg["id"], "result": {"configOptions": []}})
        elif method == "session/prompt":
            threading.Thread(target=handle_prompt, args=(msg,), daemon=True).start()
        elif method == "session/cancel":
            cancelled.set()
        elif "id" in msg:
            send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "unknown"}})


if __name__ == "__main__":
    main()
