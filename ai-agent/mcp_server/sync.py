"""hermes-sync — puts the tool switches of AI এজেন্ট → Hermes এজেন্ট → টুল into Hermes' config.yaml.

Every SYNC_SECONDS: GET {QF_BASE_URL}/api/hermes/agent-config (service token) → render the Git config (base-config.yaml,
built into this image) with exactly the switched-on toolsets → write /opt/data/config.yaml atomically when it changed
→ tell the app which version is in effect. Hermes reads config.yaml on its next request (tested on v0.23.0: no restart).

Safe by design: if the app cannot be reached, the last written config stays; with no config at all, the Git config
(harmful tools off) is written. This container has no Docker socket and starts / stops nothing.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import sys
import time

import httpx
import yaml

BASE_URL = os.environ.get("QF_BASE_URL", "http://backend:8000").rstrip("/")
TOKEN = os.environ.get("QF_SERVICE_TOKEN", "")
BASE_FILE = os.environ.get("BASE_CONFIG", "/app/base-config.yaml")
TARGET = os.environ.get("TARGET_CONFIG", "/opt/data/config.yaml")
EVERY = int(os.environ.get("SYNC_SECONDS", "15"))
READY = "/tmp/synced"
PLATFORMS = ("api_server", "cron", "cli")

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(message)s")
log = logging.getLogger("hermes-sync")


def render(base: dict, cfg: dict | None) -> dict:
    """The Git config with the app's switches. cfg None = the Git config as it is."""
    out = copy.deepcopy(base)
    if cfg is None:
        return out
    on = list(cfg.get("enabled_toolsets") or [])
    out.setdefault("agent", {})["disabled_toolsets"] = list(cfg.get("disabled_toolsets") or [])
    out["platform_toolsets"] = {p: on for p in PLATFORMS}
    # a switch that is ON must really work: memory and own cron jobs also have their own settings
    out.setdefault("memory", {})["memory_enabled"] = "memory" in on
    out["memory"]["user_profile_enabled"] = "memory" in on
    out.setdefault("cron", {})["allow_agent_scheduling"] = "cronjob" in on
    qf = out.get("mcp_servers", {}).get("qf")
    if qf is not None:
        include = list(cfg.get("mcp_include") or [])
        qf["enabled"] = bool(include)
        qf.setdefault("tools", {})["include"] = include or ["search_knowledge"]
    return out


def write_if_changed(data: dict) -> bool:
    text = "# WRITTEN by hermes-sync (Git config + AI এজেন্ট → Hermes এজেন্ট → টুল). Do not edit here.\n" + \
           yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    try:
        with open(TARGET, encoding="utf-8") as fh:
            if fh.read() == text:
                return False
    except OSError:
        pass
    tmp = TARGET + ".sync-tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, TARGET)
    return True


def once(base: dict) -> None:
    headers = {"authorization": f"Bearer {TOKEN}"}
    try:
        r = httpx.get(f"{BASE_URL}/api/hermes/agent-config", headers=headers, timeout=10)
        r.raise_for_status()
        cfg = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        if not os.path.exists(TARGET):
            write_if_changed(render(base, None))
            log.warning("app not reachable (%s): wrote the Git config (harmful tools off)", type(exc).__name__)
        else:
            log.warning("app not reachable (%s): keeping the current config", type(exc).__name__)
        open(READY, "w").close()
        return
    if write_if_changed(render(base, cfg)):
        log.info(json.dumps({"applied": cfg.get("version"), "on": cfg.get("enabled_toolsets"), "mcp": cfg.get("mcp_include")}, ensure_ascii=False))
    try:
        httpx.post(f"{BASE_URL}/api/hermes/agent-config/applied", json={"version": cfg.get("version", "")}, headers=headers, timeout=10)
    except httpx.HTTPError:
        pass
    open(READY, "w").close()


def main() -> int:
    if not TOKEN:
        log.error("QF_SERVICE_TOKEN missing (root .env.config)")
        return 1
    with open(BASE_FILE, encoding="utf-8") as fh:
        base = yaml.safe_load(fh) or {}
    while True:
        try:
            once(base)
        except Exception:  # noqa: BLE001 - never die: the next round tries again
            log.exception("sync round failed")
        if "--once" in sys.argv:
            return 0
        time.sleep(EVERY)


if __name__ == "__main__":
    sys.exit(main())
