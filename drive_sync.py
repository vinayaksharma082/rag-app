"""Read a Google Drive folder (read-only) and keep a Chroma collection in step with it."""
import re

from rag_core import add_document, read_text

SCOPE = "https://www.googleapis.com/auth/drive.readonly"
FOLDER = "application/vnd.google-apps.folder"

# Google-native files are exported as text; other files are downloaded as they are
EXPORTS = {
    "application/vnd.google-apps.document": ("text/plain", ".txt"),
    "application/vnd.google-apps.presentation": ("text/plain", ".txt"),
    "application/vnd.google-apps.spreadsheet": ("text/csv", ".csv"),  # first sheet only
}
DOWNLOADS = {
    "application/pdf": ".pdf",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
}
MAX_FILES = 300
MAX_BYTES = 20 * 1024 * 1024


def parse_folder_id(value):
    """Accept a bare folder ID or a Drive folder link."""
    value = str(value).strip()
    m = re.search(r"/folders/([A-Za-z0-9_-]+)", value) or re.search(r"[?&]id=([A-Za-z0-9_-]+)", value)
    return m.group(1) if m else value


def build_service(info):
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    creds = service_account.Credentials.from_service_account_info(dict(info), scopes=[SCOPE])
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def list_files(service, folder_id, limit=MAX_FILES):
    """All non-folder files under folder_id, including subfolders. Returns (files, truncated)."""
    files, queue, seen = [], [folder_id], {folder_id}
    while queue:
        parent = queue.pop(0)
        token = None
        while True:
            resp = service.files().list(
                q=f"'{parent}' in parents and trashed = false",
                fields="nextPageToken, files(id, name, mimeType, modifiedTime, size)",
                pageSize=200, pageToken=token,
                supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
            for f in resp.get("files", []):
                if f["mimeType"] == FOLDER:
                    if f["id"] not in seen:
                        seen.add(f["id"])
                        queue.append(f["id"])
                else:
                    files.append(f)
            token = resp.get("nextPageToken")
            if not token:
                break
    files.sort(key=lambda f: (f["name"], f["id"]))
    return files[:limit], len(files) > limit


def fetch_text(service, f):
    mime = f["mimeType"]
    if mime in EXPORTS:
        target, ext = EXPORTS[mime]
        data = service.files().export(fileId=f["id"], mimeType=target).execute()
    else:
        ext = DOWNLOADS[mime]
        data = service.files().get_media(fileId=f["id"], supportsAllDrives=True).execute()
    return read_text("file" + ext, data)


def sync_folder(col, service, folder_id, max_files=MAX_FILES, progress=None):
    """Add new files, re-read changed ones, drop deleted ones. Unchanged files are skipped,
    so running it again after a failure or timeout carries on where it stopped."""
    stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0,
             "skipped": 0, "too_large": 0, "errors": [], "truncated": False}
    files, stats["truncated"] = list_files(service, folder_id, max_files)

    got = col.get(where={"origin": "drive"}, include=["metadatas"])
    known = {m["doc_id"]: m.get("modified") for m in got["metadatas"]}

    for i, f in enumerate(files):
        if progress:
            progress(i, len(files), f["name"])
        if f["mimeType"] not in EXPORTS and f["mimeType"] not in DOWNLOADS:
            stats["skipped"] += 1
            continue
        if int(f.get("size") or 0) > MAX_BYTES:
            stats["too_large"] += 1
            continue
        if known.get(f["id"]) == f["modifiedTime"]:
            stats["unchanged"] += 1
            continue
        try:
            n = add_document(col, f["id"], f["name"], fetch_text(service, f),
                             {"origin": "drive", "modified": f["modifiedTime"]})
        except Exception as e:
            stats["errors"].append(f"{f['name']}: {type(e).__name__}: {str(e)[:120]}")
            continue
        if n == 0:
            stats["skipped"] += 1  # no readable text, for example a scanned PDF
        elif f["id"] in known:
            stats["updated"] += 1
        else:
            stats["added"] += 1

    if not stats["truncated"]:  # with a cut-off list we cannot tell what was deleted
        listed = {f["id"] for f in files}
        for doc_id in set(known) - listed:
            col.delete(where={"doc_id": doc_id})
            stats["removed"] += 1
    return stats
