#!/usr/bin/env python3
"""Initialize the household catalogue through the supported Immich API."""
import json
import os
from pathlib import Path
import secrets
import string
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:2283/api"
PRIVATE = Path("/home/ultra/.config/family-photos")
ACCOUNTS = PRIVATE / "accounts.json"

def save_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
    path.chmod(0o600)

def api(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            data = response.read()
            return json.loads(data) if data else None
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"{method} {path}: HTTP {error.code}: {error.read().decode()[:500]}") from None

def main():
    if ACCOUNTS.exists():
        accounts = json.loads(ACCOUNTS.read_text())
    else:
        accounts = {}
        for label, name in [("ultra", "Ultra"), ("lena", "Лена"), ("display", "Для дома")]:
            accounts[label] = {"email": label + "@home.arpa", "name": name, "password": "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))}
        save_private(ACCOUNTS, accounts)
    admin = accounts["ultra"]
    if "id" not in admin:
        created = api("POST", "/auth/admin-sign-up", {key: admin[key] for key in ("email", "name", "password")})
        admin["id"] = created["id"]
        save_private(ACCOUNTS, accounts)
    session = api("POST", "/auth/login", {key: admin[key] for key in ("email", "password")})
    token = session["accessToken"]
    users = api("GET", "/admin/users", token=token)
    for label, account in accounts.items():
        existing = next((user for user in users if user["email"] == account["email"]), None)
        if existing:
            account["id"] = existing["id"]
            api("PUT", "/admin/users/" + account["id"], {"quotaSizeInBytes": 0}, token)
        else:
            created = api("POST", "/admin/users", {**{key: account[key] for key in ("email", "name", "password")}, "isAdmin": False, "notify": False, "shouldChangePassword": False, "quotaSizeInBytes": 0, "storageLabel": label}, token)
            account["id"] = created["id"]
        save_private(ACCOUNTS, accounts)
    config = api("GET", "/admin/config", token=token)
    # Owned backup timer retains every verified copy; no automatic retention deletion.
    config["backup"]["database"]["enabled"] = False
    config["library"]["scan"]["enabled"] = False
    config["library"]["watch"]["enabled"] = False
    config["machineLearning"]["enabled"] = False
    config["ffmpeg"]["transcode"] = "disabled"
    for settings in config["job"].values():
        settings["concurrency"] = 1
    for name in ("checksumFiles", "missingFiles", "untrackedFiles"):
        config["integrityChecks"][name]["enabled"] = False
    config["nightlyTasks"]["missingThumbnails"] = False
    api("PUT", "/admin/config", config, token)
    save_private(PRIVATE / "admin-session.json", {"accessToken": token})
    print(json.dumps({"configured": True, "uploads": "blocked by zero quotas", "users": [{"name": value["name"], "email": value["email"], "id": value["id"]} for value in accounts.values()]}, ensure_ascii=False))

if __name__ == "__main__":
    main()
