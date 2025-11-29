#!/usr/bin/env python3
"""
toaster_mcp_server.py - Dummy toaster MCP server with SSE transport
Standard library only (Python 3.9+)
"""

import json
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Any
import queue
import ssl

# ============== Toaster State Machine ==============

class Toaster:
    STATES = ["idle", "loaded", "toasting", "done"]

    def __init__(self):
        self.state = "idle"
        self.bread_type = None
        self.level = None
        self.progress = 0
        self.slots = []
        self._lock = threading.Lock()
        self._toasting_thread = None

    def load(self, slots: list, bread_type: str) -> dict:
        with self._lock:
            if self.state != "idle":
                return {"error": f"Cannot load while {self.state}"}
            self.slots = slots
            self.bread_type = bread_type
            self.state = "loaded"
            return {"status": "loaded", "slots": slots, "bread_type": bread_type}

    def start(self, level: int) -> dict:
        with self._lock:
            if self.state != "loaded":
                return {"error": f"Cannot start while {self.state}"}
            self.level = level
            self.state = "toasting"
            self.progress = 0

        # Simulate toasting in background
        self._toasting_thread = threading.Thread(target=self._toast_cycle)
        self._toasting_thread.start()
        return {"status": "toasting", "level": level, "eta_sec": level * 10}

    def _toast_cycle(self):
        duration = self.level * 10  # seconds
        for i in range(duration):
            time.sleep(1)
            with self._lock:
                self.progress = int((i + 1) / duration * 100)
        with self._lock:
            self.state = "done"
            self.progress = 100

    def eject(self) -> dict:
        with self._lock:
            if self.state not in ["done", "loaded"]:
                return {"error": f"Cannot eject while {self.state}"}
            result = {
                "status": "ejected",
                "bread_type": self.bread_type,
                "slots": self.slots
            }
            self.state = "idle"
            self.bread_type = None
            self.level = None
            self.progress = 0
            self.slots = []
            return result

    def get_status(self) -> dict:
        with self._lock:
            return {
                "state": self.state,
                "bread_type": self.bread_type,
                "level": self.level,
                "progress": self.progress,
                "slots": self.slots
            }


# Global toaster instance
toaster = Toaster()

# ============== MCP Protocol ==============

TOOLS = [
    {
        "name": "load_bread",
        "description": "Load bread slices into toaster slots",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slots": {
                    "type": "array",
                    "items": {"type": "integer", "enum": [1, 2]},
                    "description": "Which slots to load (1, 2, or both)"
                },
                "bread_type": {
                    "type": "string",
                    "enum": ["white", "wheat", "sourdough", "bagel"],
                    "description": "Type of bread"
                }
            },
            "required": ["slots", "bread_type"]
        }
    },
    {
        "name": "start_toasting",
        "description": "Start toasting with specified browning level",
        "inputSchema": {
            "type": "object",
            "properties": {
                "level": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 7,
                    "description": "Browning level: 1=light, 7=dark"
                }
            },
            "required": ["level"]
        }
    },
    {
        "name": "eject",
        "description": "Pop up and eject the toast",
        "inputSchema": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "get_status",
        "description": "Get current toaster state and progress",
        "inputSchema": {
            "type": "object",
            "properties": {}
        }
    }
]

def handle_tool_call(name: str, arguments: dict) -> Any:
    if name == "load_bread":
        return toaster.load(arguments["slots"], arguments["bread_type"])
    elif name == "start_toasting":
        return toaster.start(arguments["level"])
    elif name == "eject":
        return toaster.eject()
    elif name == "get_status":
        return toaster.get_status()
    else:
        return {"error": f"Unknown tool: {name}"}

def handle_jsonrpc(request: dict) -> dict:
    method = request.get("method", "")
    req_id = request.get("id")

    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "toaster-mcp", "version": "1.0.0"}
        }
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = request.get("params", {})
        tool_name = params.get("name")
        tool_args = params.get("arguments", {})
        tool_result = handle_tool_call(tool_name, tool_args)
        result = {
            "content": [{"type": "text", "text": json.dumps(tool_result)}]
        }
    elif method == "notifications/initialized":
        return None  # No response for notifications
    else:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}
        }

    return {"jsonrpc": "2.0", "id": req_id, "result": result}

# ============== HTTP/SSE Server ==============

class MCPHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        print(f"[HTTP] {args[0]}")

    def log_request_details(self, method):
        """Log detailed information about the incoming request"""
        print(f"\n{'='*60}")
        print(f"[REQUEST] {method} {self.path}")
        print(f"[CLIENT] {self.client_address[0]}:{self.client_address[1]}")
        print(f"[HEADERS]")
        for header, value in self.headers.items():
            print(f"  {header}: {value}")
        print(f"{'='*60}\n")

    def do_GET(self):
        self.log_request_details("GET")
        if self.path == "/mcp" or self.path == "/mcp/sse":
            self.handle_sse()
        else:
            print(f"[ERROR] 404 - Path not found: {self.path}")
            print(f"[INFO] Expected paths for GET: /mcp or /mcp/sse")
            self.send_error(404)

    def do_POST(self):
        self.log_request_details("POST")
        if self.path == "/mcp" or self.path == "/mcp/message" or self.path == "/mcp/sse":
            self.handle_message()
        else:
            print(f"[ERROR] 404 - Path not found: {self.path}")
            print(f"[INFO] Expected paths for POST: /mcp, /mcp/message, or /mcp/sse")
            self.send_error(404)

    def handle_sse(self):
        """SSE endpoint for server→client messages"""
        print(f"[SSE] Opening SSE connection")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        # Send initial endpoint info
        endpoint_event = {
            "type": "endpoint",
            "url": f"https://{self.headers['Host']}/mcp/message"
        }
        print(f"[SSE] Sending endpoint info: {endpoint_event}")
        self.wfile.write(f"event: endpoint\ndata: {json.dumps(endpoint_event)}\n\n".encode())
        self.wfile.flush()

        # Keep connection alive
        try:
            while True:
                time.sleep(30)
                print(f"[SSE] Sending keepalive")
                self.wfile.write(": keepalive\n\n".encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            print(f"[SSE] Connection closed by client")

    def handle_message(self):
        """Handle JSON-RPC messages from client"""
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode()

        print(f"[REQUEST BODY] {body}")

        try:
            request = json.loads(body)
            print(f"[MCP] ← {request.get('method', 'unknown')}")
            print(f"[MCP REQUEST] {json.dumps(request, indent=2)}")

            response = handle_jsonrpc(request)

            if response is None:
                print(f"[MCP RESPONSE] 204 No Content (notification)")
                self.send_response(204)
                self.end_headers()
                return

            response_body = json.dumps(response).encode()
            print(f"[MCP RESPONSE] {json.dumps(response, indent=2)}")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", len(response_body))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(response_body)

        except json.JSONDecodeError as e:
            self.send_error(400, f"Invalid JSON: {e}")

    def do_OPTIONS(self):
        """Handle CORS preflight"""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()


def main():
    host = "0.0.0.0"
    port = 8080
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain('toaster-mcp-server.pem')

    server = HTTPServer((host, port), MCPHandler)
    server.socket = context.wrap_socket(server.socket, server_side=True)

    print(f"🍞 Toaster MCP Server running at https://{host}:{port}/mcp")
    print(f"   SSE endpoint: https://{host}:{port}/mcp/sse")
    print(f"   Message endpoint: https://{host}:{port}/mcp/message (or /mcp/sse)")
    print(f"   Tools: {[t['name'] for t in TOOLS]}")
    print(f"   Ctrl+C to stop")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
