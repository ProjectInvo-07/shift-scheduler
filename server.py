"""ShiftFlow HTTP server — stdlib REST API, static file server, and WSGI entrypoint (no database)."""

from __future__ import annotations

import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
import sys
from urllib.parse import parse_qs, unquote

from backend.store import StateStore

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.abspath(os.path.join(BASE_DIR, "static"))
MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB (supports base64 .xlsx uploads)

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
}


def _base_headers(
    content_type: str,
    content_length: int,
    filename: str | None = None,
) -> list[tuple[str, str]]:
    headers = [
        ("Content-Type", content_type),
        ("Content-Length", str(content_length)),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
    ]
    if filename:
        headers.append(("Content-Disposition", f'attachment; filename="{filename}"'))
    return headers


def _json_response(status: int, data) -> tuple[int, list[tuple[str, str]], bytes]:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return int(status), _base_headers("application/json; charset=utf-8", len(body)), body


def _bytes_response(
    status: int,
    body: bytes,
    content_type: str,
    filename: str | None = None,
) -> tuple[int, list[tuple[str, str]], bytes]:
    return int(status), _base_headers(content_type, len(body), filename=filename), body


def _parse_json_body(body_bytes: bytes) -> dict:
    if not body_bytes:
        return {}
    if len(body_bytes) > MAX_BODY_BYTES:
        raise ValueError("Request body exceeds 10 MB limit.")
    try:
        data = json.loads(body_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Request body must be valid JSON.") from exc
    if not isinstance(data, dict):
        raise ValueError("Request JSON must be an object.")
    return data


def _serve_static(raw_path: str) -> tuple[int, list[tuple[str, str]], bytes]:
    decoded = unquote(raw_path or "/")
    rel = decoded.lstrip("/")
    if not rel or rel.endswith("/"):
        rel = rel + "index.html"
    rel = rel.replace("\\", "/")
    candidate = os.path.abspath(os.path.normpath(os.path.join(STATIC_DIR, rel)))

    try:
        inside_static = os.path.commonpath([STATIC_DIR, candidate]) == STATIC_DIR
    except ValueError:
        inside_static = False

    if not inside_static or not os.path.isfile(candidate):
        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Not found."})

    ext = os.path.splitext(candidate)[1].lower()
    content_type = MIME_TYPES.get(ext) or mimetypes.guess_type(candidate)[0] or "application/octet-stream"
    with open(candidate, "rb") as fh:
        data = fh.read()
    return _bytes_response(HTTPStatus.OK, data, content_type)


def dispatch_request(
    store: StateStore,
    method: str,
    raw_path: str,
    query_string: str,
    body_bytes: bytes,
) -> tuple[int, list[tuple[str, str]], bytes]:
    """Pure-Python HTTP request dispatcher shared by ThreadingHTTPServer and WSGI app."""
    verb = (method or "GET").upper()
    decoded_path = unquote(raw_path or "/")

    if not decoded_path.startswith("/api/"):
        if verb in ("GET", "HEAD"):
            return _serve_static(raw_path)
        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Not found."})

    path = decoded_path.rstrip("/") or "/"
    qs = parse_qs(query_string or "")
    week_start = qs.get("weekStart", [None])[0]

    try:
        # Health
        if verb == "GET" and path == "/api/health":
            return _json_response(HTTPStatus.OK, {"status": "ok", "storage": "in-memory"})

        # State
        if verb == "GET" and path == "/api/state":
            return _json_response(HTTPStatus.OK, store.get_state(week_start))

        # Employees
        if path == "/api/employees":
            if verb == "GET":
                return _json_response(HTTPStatus.OK, store.list_employees())
            if verb == "POST":
                emp = store.create_employee(_parse_json_body(body_bytes))
                return _json_response(HTTPStatus.CREATED, emp)

        if path.startswith("/api/employees/"):
            emp_id = path[len("/api/employees/") :]
            if "/" not in emp_id and emp_id:
                if verb == "PUT":
                    emp = store.update_employee(emp_id, _parse_json_body(body_bytes))
                    if emp is None:
                        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Employee not found."})
                    return _json_response(HTTPStatus.OK, emp)
                if verb == "DELETE":
                    ok = store.delete_employee(emp_id)
                    if not ok:
                        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Employee not found."})
                    return _json_response(HTTPStatus.OK, {"deleted": True, "id": emp_id})

        # Templates
        if path == "/api/templates":
            if verb == "GET":
                return _json_response(HTTPStatus.OK, store.list_templates())
            if verb == "POST":
                tpl = store.create_template(_parse_json_body(body_bytes))
                return _json_response(HTTPStatus.CREATED, tpl)

        if path.startswith("/api/templates/"):
            tpl_id = path[len("/api/templates/") :]
            if "/" not in tpl_id and tpl_id:
                if verb == "PUT":
                    tpl = store.update_template(tpl_id, _parse_json_body(body_bytes))
                    if tpl is None:
                        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Template not found."})
                    return _json_response(HTTPStatus.OK, tpl)
                if verb == "DELETE":
                    ok = store.delete_template(tpl_id)
                    if not ok:
                        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Template not found."})
                    return _json_response(HTTPStatus.OK, {"deleted": True, "id": tpl_id})

        # Shift candidates (must be checked before /api/shifts/<id>)
        if verb == "POST" and path == "/api/shifts/candidates":
            cands = store.evaluate_candidates(_parse_json_body(body_bytes))
            return _json_response(HTTPStatus.OK, {"candidates": cands})

        # Shifts
        if verb == "POST" and path == "/api/shifts":
            shift = store.create_shift(_parse_json_body(body_bytes))
            return _json_response(HTTPStatus.CREATED, shift)

        if path.startswith("/api/shifts/"):
            shift_id = path[len("/api/shifts/") :]
            if "/" not in shift_id and shift_id:
                if verb == "PUT":
                    shift = store.update_shift(shift_id, _parse_json_body(body_bytes))
                    if shift is None:
                        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Shift not found."})
                    return _json_response(HTTPStatus.OK, shift)
                if verb == "DELETE":
                    ok = store.delete_shift(shift_id)
                    if not ok:
                        return _json_response(HTTPStatus.NOT_FOUND, {"error": "Shift not found."})
                    return _json_response(HTTPStatus.OK, {"deleted": True, "id": shift_id})

        # Rotation endpoints
        if verb == "GET" and path == "/api/rotation/matrix":
            sw = int(qs.get("startWeek", ["1"])[0])
            nw = int(qs.get("weeks", ["6"])[0])
            return _json_response(HTTPStatus.OK, store.get_rotation_matrix(sw, nw))

        if verb == "POST" and path == "/api/rotation/apply":
            body = _parse_json_body(body_bytes)
            res = store.apply_rotation(
                start_week=body.get("startWeek"),
                num_weeks=int(body.get("numWeeks", 1)),
                overwrite=bool(body.get("overwrite", True)),
                week_start_str=body.get("weekStart") or week_start,
            )
            return _json_response(HTTPStatus.OK, res)

        if verb == "POST" and path == "/api/rotation/preset":
            body = _parse_json_body(body_bytes)
            res = store.apply_rotation_preset(
                preset_id=str(body.get("presetId", "")),
                apply_weeks=int(body.get("applyWeeks", 6)),
                week_start_str=body.get("weekStart") or week_start,
            )
            return _json_response(HTTPStatus.OK, res)

        if verb == "POST" and path == "/api/schedule/assign-week-shift":
            body = _parse_json_body(body_bytes)
            res = store.assign_week_shift(
                week_start_str=str(body.get("weekStart") or week_start or ""),
                employee_id=str(body.get("employeeId", "")),
                shift_code=body.get("shiftCode"),
                auto_swap=bool(body.get("autoSwap", True)),
                cascade_future=bool(body.get("cascadeFuture", True)),
            )
            return _json_response(HTTPStatus.OK, res)

        # Schedule operations
        if verb == "POST" and path == "/api/schedule/auto-allocate":
            body = _parse_json_body(body_bytes)
            res = store.auto_allocate(
                week_start_str=body.get("weekStart") or week_start,
                scope=str(body.get("scope", "open")),
                allow_overtime_fallback=body.get("allowOvertimeFallback"),
            )
            return _json_response(HTTPStatus.OK, res)

        if verb == "POST" and path == "/api/schedule/generate-week":
            body = _parse_json_body(body_bytes)
            res = store.generate_week_from_templates(body.get("weekStart") or week_start)
            return _json_response(HTTPStatus.OK, res)

        if verb == "POST" and path == "/api/schedule/clear-assignments":
            body = _parse_json_body(body_bytes)
            res = store.clear_week_assignments(body.get("weekStart") or week_start)
            return _json_response(HTTPStatus.OK, res)

        # Settings & Reset
        if verb == "PUT" and path == "/api/settings":
            settings = store.update_settings(_parse_json_body(body_bytes))
            return _json_response(HTTPStatus.OK, settings)

        if verb == "POST" and path == "/api/reset":
            state = store.reset_demo_data()
            return _json_response(HTTPStatus.OK, state)

        # Week 1 Import & Sample Template
        if verb == "GET" and path == "/api/import/template-csv":
            csv_text = store.get_week1_template_csv()
            return _bytes_response(
                HTTPStatus.OK,
                csv_text.encode("utf-8-sig"),
                "text/csv; charset=utf-8",
                filename="shiftflow-week1-template.csv",
            )

        if verb == "POST" and path == "/api/import/week1":
            body = _parse_json_body(body_bytes)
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
            return _json_response(HTTPStatus.OK, res)

        # Exports
        if verb == "GET" and path == "/api/export/rotation-csv":
            sw = int(qs.get("startWeek", ["1"])[0])
            nw = int(qs.get("weeks", ["6"])[0])
            w_from, w_to, csv_text = store.export_rotation_csv(sw, nw)
            return _bytes_response(
                HTTPStatus.OK,
                csv_text.encode("utf-8-sig"),
                "text/csv; charset=utf-8",
                filename=f"shiftflow-rotation-W{w_from}-W{w_to}.csv",
            )

        if verb == "GET" and path == "/api/export/csv":
            ws, csv_text = store.export_csv(week_start)
            return _bytes_response(
                HTTPStatus.OK,
                csv_text.encode("utf-8-sig"),
                "text/csv; charset=utf-8",
                filename=f"shiftflow-roster-{ws}.csv",
            )

        if verb == "GET" and path == "/api/export/json":
            ws, data = store.export_json(week_start)
            body = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
            return _bytes_response(
                HTTPStatus.OK,
                body,
                "application/json; charset=utf-8",
                filename=f"shiftflow-roster-{ws}.json",
            )

        return _json_response(HTTPStatus.NOT_FOUND, {"error": f"Unknown API endpoint: {verb} {path}"})
    except ValueError as exc:
        return _json_response(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
    except Exception as exc:  # pragma: no cover
        return _json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Server error: {exc}"})


def make_wsgi_app(store: StateStore):
    """Build a PEP 3333 WSGI callable for serverless platforms such as Vercel."""

    def wsgi_app(environ, start_response):
        method = str(environ.get("REQUEST_METHOD", "GET")).upper()
        path_info = str(environ.get("PATH_INFO", "/"))
        query_string = str(environ.get("QUERY_STRING", ""))

        raw_len = environ.get("CONTENT_LENGTH") or "0"
        try:
            length = int(raw_len)
        except ValueError:
            status, headers, body = _json_response(
                HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header."}
            )
            start_response(f"{status} {HTTPStatus(status).phrase}", headers)
            return [b"" if method == "HEAD" else body]

        if length < 0:
            length = 0
        if length > MAX_BODY_BYTES:
            status, headers, body = _json_response(
                HTTPStatus.BAD_REQUEST, {"error": "Request body exceeds 10 MB limit."}
            )
            start_response(f"{status} {HTTPStatus(status).phrase}", headers)
            return [b"" if method == "HEAD" else body]

        body_bytes = b""
        if length > 0 and environ.get("wsgi.input") is not None:
            body_bytes = environ["wsgi.input"].read(length)

        status, headers, body = dispatch_request(store, method, path_info, query_string, body_bytes)
        try:
            phrase = HTTPStatus(status).phrase
        except ValueError:
            phrase = "OK"
        start_response(f"{status} {phrase}", headers)
        return [b"" if method == "HEAD" else body]

    return wsgi_app


def make_handler(store: StateStore):
    """Build a BaseHTTPRequestHandler class bound to a specific StateStore instance."""

    class ShiftFlowHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            if os.environ.get("SHIFTFLOW_QUIET") == "1":
                return
            super().log_message(format, *args)

        def _dispatch(self, method: str) -> None:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError:
                status, headers, body = _json_response(
                    HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header."}
                )
                self._write_response(method, status, headers, body)
                return

            if length > MAX_BODY_BYTES:
                status, headers, body = _json_response(
                    HTTPStatus.BAD_REQUEST, {"error": "Request body exceeds 10 MB limit."}
                )
                self._write_response(method, status, headers, body)
                return

            body_bytes = self.rfile.read(length) if length > 0 else b""
            if "?" in self.path:
                raw_path, query_string = self.path.split("?", 1)
            else:
                raw_path, query_string = self.path, ""

            status, headers, body = dispatch_request(store, method, raw_path, query_string, body_bytes)
            self._write_response(method, status, headers, body)

        def _write_response(
            self,
            method: str,
            status: int,
            headers: list[tuple[str, str]],
            body: bytes,
        ) -> None:
            self.send_response(status)
            for key, value in headers:
                self.send_header(key, value)
            self.end_headers()
            if method != "HEAD" and body:
                self.wfile.write(body)

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_HEAD(self) -> None:
            self._dispatch("HEAD")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PUT(self) -> None:
            self._dispatch("PUT")

        def do_DELETE(self) -> None:
            self._dispatch("DELETE")

    return ShiftFlowHandler


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


# Top-level PEP 3333 WSGI entrypoints for Vercel Python runtime
default_store = StateStore()
app = make_wsgi_app(default_store)
application = app


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    store: StateStore | None = None,
) -> ReusableThreadingHTTPServer:
    """Create a configured ShiftFlow HTTP server instance."""
    app_store = store if store is not None else default_store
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
