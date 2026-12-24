#!/usr/bin/env python3
"""Index only the completed local test film and share its private album."""
import datetime
import json
import time
from pathlib import Path
import configure as helper

IMPORT = "/external/generated-films"
SELECTION = json.loads((helper.PRIVATE / "companions-selection.json").read_text())
FILM_NAME = SELECTION["film_name"]
if Path(FILM_NAME).name != FILM_NAME or Path(FILM_NAME).suffix.lower() != ".mp4":
    raise ValueError("Selected film must be a plain MP4 filename")
FILM = IMPORT + "/" + FILM_NAME
NAME = "Семейные ролики"

def main():
    accounts = json.loads(helper.ACCOUNTS.read_text())
    token = json.loads((helper.PRIVATE / "admin-session.json").read_text())["accessToken"]
    def api(method, path, body=None):
        return helper.api(method, path, body, token)
    libraries = [x for x in api("GET", "/libraries") if x["name"] == NAME and x["ownerId"] == accounts["ultra"]["id"]]
    if len(libraries) > 1:
        raise RuntimeError("Ambiguous generated-film library")
    library = libraries[0] if libraries else api("POST", "/libraries", {"name": NAME, "ownerId": accounts["ultra"]["id"]})
    if library.get("importPaths") and library["importPaths"] != [IMPORT]:
        raise RuntimeError("Existing generated-film library has different sources")
    api("PUT", "/libraries/" + library["id"], {"importPaths": [IMPORT]})
    validation = api("POST", "/libraries/" + library["id"] + "/validate", {"importPaths": [IMPORT]})
    queue = api("GET", "/queues/library")
    if queue["statistics"]["active"] or queue["statistics"]["waiting"]:
        raise RuntimeError("Unrelated library work is pending; defer the bounded scan")
    asset = None
    try:
        if queue["isPaused"]:
            api("PUT", "/queues/library", {"isPaused": False})
        api("POST", "/libraries/" + library["id"] + "/scan")
        for _ in range(45):
            result = api("POST", "/search/metadata", {"originalPath": FILM, "size": 10})
            found = [x for x in result["assets"]["items"] if x.get("originalPath") == FILM and x.get("type") == "VIDEO"]
            if len(found) == 1:
                asset = found[0]
                break
            time.sleep(1)
        if asset is None:
            raise RuntimeError("Film was not indexed in time")
    finally:
        if queue["isPaused"]:
            api("PUT", "/queues/library", {"isPaused": True})
    albums = [x for x in api("GET", "/albums") if x["albumName"] == NAME and x["ownerId"] == accounts["ultra"]["id"]]
    if len(albums) > 1:
        raise RuntimeError("Ambiguous generated-film album")
    if albums:
        album = albums[0]
        api("PUT", "/albums/" + album["id"] + "/assets", {"ids": [asset["id"]]})
    else:
        album = api("POST", "/albums", {
            "albumName": NAME,
            "description": "Короткие семейные фильмы; первый пробный ролик из Анталии.",
            "assetIds": [asset["id"]],
            "albumUsers": [
                {"userId": accounts["lena"]["id"], "role": "editor"},
                {"userId": accounts["display"]["id"], "role": "viewer"},
            ],
        })
    result = {"published_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "library_id": library["id"], "album_id": album["id"], "asset_id": asset["id"],
              "import_path": IMPORT, "type": asset["type"], "original_mime_type": asset.get("originalMimeType"),
              "validation": validation, "phone_quotas_changed": False}
    helper.save_private(helper.PRIVATE / "published-film.json", result)
    print(json.dumps(result, ensure_ascii=False))

if __name__ == "__main__":
    main()
