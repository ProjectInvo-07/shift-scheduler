"""ShiftFlow HTTP server — stdlib REST API + static file server (no database)."""

from __future__ import annotations

import base64
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
from urllib.parse import parse_qs, unquote, urlparse

from backend.store import StateStore

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def make_handler(store: StateStore):
    """Build a request handler class bound to a specific StateStore instance."""

    class ShiftFlowHandler(SimpleHTTPRequestHandler):
        extensions_map = {
            **SimpleHTTPRequestHandler.extensions_map,
            **MIME_TYPES,
        }

        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=STATIC_DIR, **kwargs)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            if os.environ.get("SHIFTFLOW_QUIET") == "1":
                return
            super().log_message(format, *args)

        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            super().end_headers()

        def _send_json(self, status: int, data) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(
            self,
            status: int,
            body: bytes,
            content_type: str,
            filename: str | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if filename:
                self.send_header(
                    "Content-Disposition", f'attachment; filename="{filename}"'
                )
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ValueError("Invalid Content-Length header.") from exc
            if length == 0:
                return {}
            if length > 10 * 1024 * 1024:
                raise ValueError("Request body exceeds 10 MB limit.")
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Request body must be valid JSON.") from exc
            if not isinstance(data, dict):
                raise ValueError("Request JSON must be an object.")
            return data

        def _handle_api(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path).rstrip("/") or "/"
            qs = parse_qs(parsed.query)
            week_start = qs.get("weekStart", [None])[0]

            try:
                # Health
                if method == "GET" and path == "/api/health":
                    self._send_json(HTTPStatus.OK, {"status": "ok", "storage": "in-memory"})
                    return

                # State
                if method == "GET" and path == "/api/state":
                    self._send_json(HTTPStatus.OK, store.get_state(week_start))
                    return

                # Employees
                if path == "/api/employees":
                    if method == "GET":
                        self._send_json(HTTPStatus.OK, store.list_employees())
                        return
                    if method == "POST":
                        emp = store.create_employee(self._read_json_body())
                        self._send_json(HTTPStatus.CREATED, emp)
                        return

                if path.startswith("/api/employees/"):
                    emp_id = path[len("/api/employees/") :]
                    if "/" not in emp_id and emp_id:
                        if method == "PUT":
                            emp = store.update_employee(emp_id, self._read_json_body())
                            if emp is None:
                                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Employee not found."})
                            else:
                                self._send_json(HTTPStatus.OK, emp)
                            return
                        if method == "DELETE":
                            ok = store.delete_employee(emp_id)
                            if not ok:
                                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Employee not found."})
                            else:
                                self._send_json(HTTPStatus.OK, {"deleted": True, "id": emp_id})
                            return

                # Templates
                if path == "/api/templates":
                    if method == "GET":
                        self._send_json(HTTPStatus.OK, store.list_templates())
                        return
                    if method == "POST":
                        tpl = store.create_template(self._read_json_body())
                        self._send_json(HTTPStatus.CREATED, tpl)
                        return

                if path.startswith("/api/templates/"):
                    tpl_id = path[len("/api/templates/") :]
                    if "/" not in tpl_id and tpl_id:
                        if method == "PUT":
                            tpl = store.update_template(tpl_id, self._read_json_body())
                            if tpl is None:
                                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Template not found."})
                            else:
                                self._send_json(HTTPStatus.OK, tpl)
                            return
                        if method == "DELETE":
                            ok = store.delete_template(tpl_id)
                            if not ok:
                                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Template not found."})
                            else:
                                self._send_json(HTTPStatus.OK, {"deleted": True, "id": tpl_id})
                            return

                # Shift candidates (must be checked before /api/shifts/<id>)
                if method == "POST" and path == "/api/shifts/candidates":
                    cands = store.evaluate_candidates(self._read_json_body())
                    self._send_json(HTTPStatus.OK, {"candidates": cands})
                    return

                # Shifts
                if method == "POST" and path == "/api/shifts":
                    shift = store.create_shift(self._read_json_body())
                    self._send_json(HTTPStatus.CREATED, shift)
                    return

                if path.startswith("/api/shifts/"):
                    shift_id = path[len("/api/shifts/") :]
                    if "/" not in shift_id and shift_id:
                        if method == "PUT":
                            shift = store.update_shift(shift_id, self._read_json_body())
                            if shift is None:
                                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Shift not found."})
                            else:
                                self._send_json(HTTPStatus.OK, shift)
                            return
                        if method == "DELETE":
                            ok = store.delete_shift(shift_id)
                            if not ok:
                                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Shift not found."})
                            else:
                                self._send_json(HTTPStatus.OK, {"deleted": True, "id": shift_id})
                            return

                # Rotation endpoints
                if method == "GET" and path == "/api/rotation/matrix":
                    sw = int(qs.get("startWeek", ["1"])[0])
                    nw = int(qs.get("weeks", ["6"])[0])
                    self._send_json(HTTPStatus.OK, store.get_rotation_matrix(sw, nw))
                    return

                if method == "POST" and path == "/api/rotation/apply":
                    body = self._read_json_body()
                    res = store.apply_rotation(
                        start_week=body.get("startWeek"),
                        num_weeks=int(body.get("numWeeks", 1)),
                        overwrite=bool(body.get("overwrite", True)),
                        week_start_str=body.get("weekStart") or week_start,
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                if method == "POST" and path == "/api/rotation/preset":
                    body = self._read_json_body()
                    res = store.apply_rotation_preset(
                        preset_id=str(body.get("presetId", "")),
                        apply_weeks=int(body.get("applyWeeks", 6)),
                        week_start_str=body.get("weekStart") or week_start,
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                if method == "POST" and path == "/api/schedule/assign-week-shift":
                    body = self._read_json_body()
                    res = store.assign_week_shift(
                        week_start_str=str(body.get("weekStart") or week_start or ""),
                        employee_id=str(body.get("employeeId", "")),
                        shift_code=body.get("shiftCode"),
                        auto_swap=bool(body.get("autoSwap", True)),
                        cascade_future=bool(body.get("cascadeFuture", True)),
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                # Schedule operations
                if method == "POST" and path == "/api/schedule/auto-allocate":
                    body = self._read_json_body()
                    res = store.auto_allocate(
                        week_start_str=body.get("weekStart") or week_start,
                        scope=str(body.get("scope", "open")),
                        allow_overtime_fallback=body.get("allowOvertimeFallback"),
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                if method == "POST" and path == "/api/schedule/generate-week":
                    body = self._read_json_body()
                    res = store.generate_week_from_templates(
                        body.get("weekStart") or week_start
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                if method == "POST" and path == "/api/schedule/clear-assignments":
                    body = self._read_json_body()
                    res = store.clear_week_assignments(
                        body.get("weekStart") or week_start
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                # Settings & Reset
                if method == "PUT" and path == "/api/settings":
                    settings = store.update_settings(self._read_json_body())
                    self._send_json(HTTPStatus.OK, settings)
                    return

                if method == "POST" and path == "/api/reset":
                    state = store.reset_demo_data()
                    self._send_json(HTTPStatus.OK, state)
                    return

                # Week 1 Import & Sample Template
                if method == "GET" and path == "/api/import/template-csv":
                    csv_text = store.get_week1_template_csv()
                    self._send_bytes(
                        HTTPStatus.OK,
                        csv_text.encode("utf-8-sig"),
                        "text/csv; charset=utf-8",
                        filename="shiftflow-week1-template.csv",
                    )
                    return

                if method == "POST" and path == "/api/import/week1":
                    body = self._read_json_body()
                    filename = str(body.get("filename") or "week1.csv")
                    mode = str(body.get("mode") or "replace")
                    anchor_week = body.get("anchorWeek")
                    b64 = body.get("contentBase64")
                    txt = body.get("contentText")
                    if b64 is not None and str(b64).strip():
                        raw_b64 = str(b64).strip()
                        if "," in raw_b64 and raw_b64.lower().startswith("data:"):
                            raw_b64 = raw_b64.split(",", 1)[1]
                        try:
                            raw_bytes = base64.b64decode(raw_b64, validate=False)
                        except Exception as exc:
                            raise ValueError("Invalid base64 file content.") from exc
                    elif txt is not None:
                        raw_bytes = str(txt).encode("utf-8")
                    else:
                        raise ValueError("Missing file content (contentBase64 or contentText).")
                    res = store.import_week1_data(
                        filename=filename,
                        raw_bytes=raw_bytes,
                        mode=mode,
                        anchor_week=anchor_week,
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return

                # Exports
                if method == "GET" and path == "/api/export/rotation-csv":
                    sw = int(qs.get("startWeek", ["1"])[0])
                    nw = int(qs.get("weeks", ["6"])[0])
                    w_from, w_to, csv_text = store.export_rotation_csv(sw, nw)
                    self._send_bytes(
                        HTTPStatus.OK,
                        csv_text.encode("utf-8-sig"),
                        "text/csv; charset=utf-8",
                        filename=f"shiftflow-rotation-W{w_from}-W{w_to}.csv",
                    )
                    return

                if method == "GET" and path == "/api/export/csv":
                    ws, csv_text = store.export_csv(week_start)
                    self._send_bytes(
                        HTTPStatus.OK,
                        csv_text.encode("utf-8-sig"),
                        "text/csv; charset=utf-8",
                        filename=f"shiftflow-roster-{ws}.csv",
                    )
                    return

                if method == "GET" and path == "/api/export/json":
                    ws, data = store.export_json(week_start)
                    body = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
                    self._send_bytes(
                        HTTPStatus.OK,
                        body,
                        "application/json; charset=utf-8",
                        filename=f"shiftflow-roster-{ws}.json",
                    )
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown API endpoint: {method} {path}"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:  # pragma: no cover
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Server error: {exc}"})

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/"):
                self._handle_api("GET")
                return
            super().do_GET()

        def do_POST(self) -> None:
            if urlparse(self.path).path.startswith("/api/"):
                self._handle_api("POST")
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

        def do_PUT(self) -> None:
            if urlparse(self.path).path.startswith("/api/"):
                self._handle_api("PUT")
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

        def do_DELETE(self) -> None:
            if urlparse(self.path).path.startswith("/api/"):
                self._handle_api("DELETE")
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

    return ShiftFlowHandler


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    store: StateStore | None = None,
) -> ReusableThreadingHTTPServer:
    """Create a configured ShiftFlow HTTP server instance."""
    app_store = store if store is not None else StateStore()
    handler_cls = make_handler(app_store)
    return ReusableThreadingHTTPServer((host, port), handler_cls)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8000"))
    default_host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    host = os.environ.get("HOST", default_host)
    server = create_server(host=host, port=port)
    print(f"ShiftFlow server running at http://{host}:{port} (in-memory, no DB)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down ShiftFlow server.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
