"""GraphQL- und REST-Client fuer die ATAMYA Cloud (nur Standardbibliothek)."""
import json
import logging
import mimetypes
import os
import time
import urllib.error
import urllib.request
import uuid

log = logging.getLogger("installer")
RETRY_HTTP = (429, 502, 503, 504)


class ApiError(RuntimeError):
    def __init__(self, message, errors=None, data=None):
        super().__init__(message)
        self.errors = errors or []
        self.data = data


class AtamyaClient:
    """Verifizierte Konventionen (24.11.2026):
    - Endpoint  <url>/graphql, Header X-API-KEY, Accept-Language Pflicht
    - Import-Upload: POST /api/v1/imports/file-upload?type=domain|data|categoryTree (multipart, Teil 'file', nur .xlsx)
    - Asset-Upload:  POST /api/v1/assets/upload (multipart, Teil 'file')
    """

    def __init__(self, url, api_key, locale="de-DE", timeout=120, dry_run=False):
        self.base = url.rstrip("/")
        self.endpoint = self.base + "/graphql"
        self.api_key = api_key
        self.locale = locale
        self.timeout = timeout
        self.dry_run = dry_run

    # ------------------------------------------------------------------ GraphQL
    def gql(self, query, variables=None, ok_error_types=(), retries=2):
        """Fuehrt eine Query/Mutation aus. Fehler mit errorType in ok_error_types werden toleriert."""
        body = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
        req = urllib.request.Request(self.endpoint, data=body, method="POST", headers={
            "Content-Type": "application/json",
            "X-API-KEY": self.api_key,
            "Accept-Language": self.locale,
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                res = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in RETRY_HTTP and retries > 0:   # Ratenbegrenzung / Gateway (PIM-API.md)
                time.sleep(3)
                return self.gql(query, variables, ok_error_types, retries - 1)
            raise ApiError(f"HTTP {exc.code} von {self.endpoint}: {exc.read()[:300]!r}") from None
        except urllib.error.URLError as exc:
            if retries > 0:
                time.sleep(3)
                return self.gql(query, variables, ok_error_types, retries - 1)
            raise ApiError(f"Verbindung fehlgeschlagen: {exc.reason}") from None
        errors = [e for e in (res.get("errors") or [])
                  if (e.get("extensions") or {}).get("errorType") not in ok_error_types]
        if errors:
            internal = any((e.get("extensions") or {}).get("errorType") == "INTERNAL"
                           or "unexpected error" in (e.get("message") or "").lower() for e in errors)
            if internal and retries > 0:
                time.sleep(3)
                return self.gql(query, variables, ok_error_types, retries - 1)
            msg = "; ".join(e.get("message", "?") for e in errors)
            raise ApiError(f"GraphQL-Fehler: {msg}", errors, res.get("data"))
        return res.get("data") or {}

    # --------------------------------------------------------------------- REST
    def upload(self, path, file_path, params=None):
        """Multipart-Upload (Teil 'file'). Liefert die geparste Antwort (JSON oder Text)."""
        boundary = "----atamya" + uuid.uuid4().hex
        name = os.path.basename(file_path)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if name.lower().endswith(".xlsx"):
            ctype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        with open(file_path, "rb") as fh:
            content = fh.read()
        head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
                f"filename=\"{name}\"\r\nContent-Type: {ctype}\r\n\r\n").encode("utf-8")
        body = head + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
        url = self.base + path
        if params:
            url += "?" + "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items())
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-API-KEY": self.api_key,
            "Accept-Language": self.locale,
        })
        try:
            with urllib.request.urlopen(req, timeout=max(self.timeout, 300)) as resp:
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            raise ApiError(f"Upload {name} fehlgeschlagen (HTTP {exc.code}): "
                           f"{exc.read().decode('utf-8', 'replace')[:400]}") from None
        try:
            return json.loads(raw)
        except ValueError:
            return raw.strip().strip('"')

    def upload_import_file(self, file_path, import_type):
        """Laedt eine Import-Datei hoch und liefert die importId."""
        res = self.upload("/api/v1/imports/file-upload", file_path, {"type": import_type})
        if isinstance(res, dict):
            for key in ("importId", "id", "fileId", "uploadId"):
                if res.get(key):
                    return str(res[key])
            raise ApiError(f"Unerwartete Upload-Antwort: {json.dumps(res)[:300]}")
        if isinstance(res, str) and res:
            return res
        raise ApiError(f"Unerwartete Upload-Antwort: {res!r}")

    # ---------------------------------------------------------- Prozesse/Sagas
    def wait_saga(self, saga_id, label, timeout=600, interval=3, done_check=None):
        """Wartet auf einen asynchronen Vorgang.

        Reihenfolge: process(id) -> report(sagaId) -> done_check() (fachliche Pruefung).
        Liefert (state, details).
        """
        start = time.time()
        last = None
        while time.time() - start < timeout:
            state, details = self._process_state(saga_id)
            if state and state != last:
                log.info("      %s: Status %s", label, state)
                last = state
            if state in ("FINISHED", "FAILED", "CANCELLED"):
                return state, details
            if state is None and done_check is not None:
                try:
                    if done_check():
                        return "FINISHED(check)", details
                except ApiError:
                    pass
            time.sleep(interval)
        return "TIMEOUT", None

    def _process_state(self, saga_id):
        try:
            d = self.gql("query($id:ID!){ process(id:$id){ id state log progress{ progressInPercent } "
                         "report{ progress{ failedSteps skippedSteps successfulSteps } } } }",
                         {"id": saga_id}, ok_error_types=("NOT_FOUND",), retries=0)
            p = d.get("process")
            if p and p.get("state"):
                return p["state"], p
        except ApiError:
            pass
        try:
            d = self.gql("query($id:ID!){ report(sagaId:$id){ id progress{ failedSteps skippedSteps successfulSteps } } }",
                         {"id": saga_id}, ok_error_types=("NOT_FOUND",), retries=0)
            r = d.get("report")
            if r and r.get("progress"):
                return "REPORT", r
        except ApiError:
            pass
        return None, None

    def report_messages(self, saga_id, states=("FAILED",), limit=50):
        """Liest Fehlermeldungen aus dem Report eines Vorgangs (falls verfuegbar)."""
        try:
            d = self.gql("query($id:ID!){ report(sagaId:$id){ id chapters{ index title } } }",
                         {"id": saga_id}, ok_error_types=("NOT_FOUND",), retries=0)
        except ApiError:
            return []
        rep = d.get("report")
        if not rep:
            return []
        out = []
        for ch in rep.get("chapters") or []:
            try:
                e = self.gql("query($r:ID!,$c:Int!,$f:ReportEntryFilter,$l:Int){ entries(reportId:$r, chapterIndex:$c, "
                             "filter:$f, limit:$l){ totalCount entries{ index state messages } } }",
                             {"r": rep["id"], "c": ch["index"], "f": {"states": list(states)}, "l": limit},
                             retries=0)
                for ent in (e.get("entries") or {}).get("entries") or []:
                    out.append(f"[{ch['title']}] #{ent['index']} {ent['state']}: {'; '.join(ent.get('messages') or [])}")
            except ApiError:
                continue
        return out
