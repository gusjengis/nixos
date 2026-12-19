"""One-time native HA MCP configuration. Run with HA stopped; never logs tokens."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil

from homeassistant.util.ulid import ulid_now


def migrate(config):
    entries = config["data"]["entries"]
    music = next(e for e in entries if e["domain"] == "music_assistant")
    url = music["data"]["url"].rstrip("/") + "/mcp"
    matches = [e for e in entries if e["domain"] == "mcp" and e["data"].get("url") == url]
    if len(matches) > 1:
        raise ValueError("Duplicate MCP entries; resolve before migration")
    if matches:
        mcp = matches[0]
    else:
        now = datetime.now(timezone.utc).isoformat()
        mcp = {
            "created_at": now, "modified_at": now, "data": {},
            "disabled_by": None, "discovery_keys": {}, "domain": "mcp",
            "entry_id": ulid_now(), "minor_version": 1, "options": {},
            "pref_disable_new_entities": False, "pref_disable_polling": False,
            "source": "user", "subentries": [], "title": "Music Assistant",
            "unique_id": None, "version": 1,
        }
        entries.append(mcp)
    mcp["data"].update(url=url, api_token=music["data"]["token"],
                       server_name="Music Assistant")
    agent = next(e for e in entries if e["domain"] == "llama_cpp")
    conversations = [s for s in agent["subentries"] if s["subentry_type"] == "conversation"]
    if len(conversations) != 1:
        raise ValueError("Select the intended conversation subentry before migration")
    data = conversations[0]["data"]
    apis = data.setdefault("llm_hass_api", ["assist"])
    api = "mcp-" + mcp["entry_id"]
    if api not in apis:
        apis.append(api)
    return mcp["entry_id"], apis


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--config", type=Path,
                        default=Path("/config/.storage/core.config_entries"))
    args = parser.parse_args()
    original = json.loads(args.config.read_text())
    updated = deepcopy(original)
    entry_id, apis = migrate(updated)
    print(json.dumps({"mcp_entry": entry_id, "llm_apis": apis, "apply": args.apply}))
    if args.apply and updated != original:
        backup = args.config.with_name(args.config.name + ".before-music-mcp")
        if backup.exists():
            raise FileExistsError("Rollback backup exists; inspect before overwriting")
        shutil.copy2(args.config, backup)
        backup.chmod(0o600)
        temporary = args.config.with_name(args.config.name + ".music-mcp-new")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as out:
            json.dump(updated, out, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        temporary.replace(args.config)
