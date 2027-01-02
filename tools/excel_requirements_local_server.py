"""Serve ScenarioIndex locally with a loopback-only Excel import preview endpoint."""
from __future__ import annotations

import argparse
import json
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from excel_requirements_to_json import ALIASES, convert_workbook

MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class Handler(SimpleHTTPRequestHandler):
    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler interface
        if self.path != "/api/excel-requirements/preview":
            self._json(404, {"error": "Unknown local import endpoint."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_UPLOAD_BYTES:
                raise ValueError("Choose a non-empty Excel file under 50 MB.")
            filename = unquote(self.headers.get("X-Workbook-Name", "requirements.xlsx"))
            if Path(filename).suffix.lower() not in {".xlsx", ".xlsm"}:
                raise ValueError("Choose an .xlsx or .xlsm workbook.")
            try:
                header_row = int(self.headers.get("X-Header-Row", "1"))
            except ValueError as exc:
                raise ValueError("Header row must be a positive whole number.") from exc
            if header_row < 1:
                raise ValueError("Header row must be a positive whole number.")
            system = self.headers.get("X-System", "LSP1").strip() or "LSP1"
            raw = self.rfile.read(length)
            with tempfile.TemporaryDirectory(prefix="eclipse-excel-import-") as temp:
                workbook = Path(temp) / Path(filename).name
                workbook.write_bytes(raw)
                result = convert_workbook(workbook, header_row, ALIASES, None, False, system)
            self._json(200, result)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})
        except Exception as exc:  # malformed workbook errors vary by openpyxl version
            self._json(400, {"error": f"Could not read this workbook: {exc}"})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]),
                        help="Repository root to serve (default: this tool's repository)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; defaults to this computer only")
    parser.add_argument("--port", type=int, default=8000, help="Local web port")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    if not root.is_dir():
        parser.error(f"Repository root does not exist: {root}")
    handler = partial(Handler, directory=str(root))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Serving local ECLIPSE at http://{args.host}:{args.port}/ScenarioIndex.html")
    print("Excel preview uploads are processed on this computer and kept only in temporary storage.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local ECLIPSE server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
