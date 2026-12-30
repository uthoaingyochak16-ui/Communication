"""Offline check of the Hermes agent setup (no Docker, no network, no AI call). Part of backend/regression/run_all.py.

    python ai-agent/checks/check_config.py

Guards the safety rules of prompt.md §4 / §5 / §11: pinned images, no published ports, no host folders, no docker
socket, no database credentials, dangerous toolsets off, memory off, skill writes need approval, the MCP tool list
matches the main app's tools, every skill only uses tools that exist, the eval file is valid, no secret in Git files.
"""
from __future__ import annotations

import os
import re
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "eval"))
import render_config  # noqa: E402
import run_eval  # noqa: E402

results: list[tuple[bool, str]] = []


def check(ok: bool, name: str) -> None:
    results.append((bool(ok), name))


def read(*parts: str, root: str = ROOT) -> str:
    with open(os.path.join(root, *parts), encoding="utf-8") as fh:
        return fh.read()


# ── images pinned ──
dockerfile = read("docker", "hermes", "Dockerfile")
from_line = next(line for line in dockerfile.splitlines() if line.startswith("FROM "))
check(re.search(r":v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}\b", from_line), "Hermes image pinned by version + digest")
check(":latest" not in from_line and ":stable" not in from_line, "Hermes image is not :latest / :stable")
mcp_docker = read("docker", "mcp-server", "Dockerfile")
check(re.search(r"^FROM python:\d+\.\d+\.\d+-slim", mcp_docker, re.M), "mcp-server base image pinned to a Python version")
reqs = [line.strip() for line in read("mcp_server", "requirements.txt").splitlines() if line.strip() and not line.startswith("#")]
check("-r /tmp/requirements.txt" in mcp_docker and reqs and all(re.match(r"^[\w.-]+==[\d.]+$", r) for r in reqs)
      and {r.split("==")[0].lower() for r in reqs} >= {"mcp", "httpx", "pydantic", "pyyaml"}, "mcp-server packages pinned (==)")
check("USER app" in mcp_docker, "mcp-server runs as a non-root user")

# ── compose hardening ──
compose = yaml.safe_load(read("docker-compose.yml", root=REPO))
services = compose["services"]
agent_names = {"hermes", "mcp-server", "hermes-seed", "hermes-sync"}
agent_services = {name: services[name] for name in agent_names}
hermes, mcp, seed = services["hermes"], services["mcp-server"], services["hermes-seed"]
check(all(svc.get("profiles") == ["ai-agent"] for svc in agent_services.values()),
      "all Hermes services use the optional ai-agent profile")
check(all("ports" not in svc for svc in agent_services.values()), "no agent service publishes a port")
check(seed.get("network_mode") == "none", "hermes-seed has no network")
check(compose["networks"]["quantum_internal"].get("external") is True, "quantum_internal is the main app's network (external)")
for svc_name, svc in agent_services.items():
    for vol in svc.get("volumes") or []:
        src = str(vol).split(":")[0]
        check(not (src.startswith((".", "/", "~")) or re.match(r"^[A-Za-z]:", src)),
              f"{svc_name}: volume {vol!r} is a named volume, not a host folder")
        check("docker.sock" not in str(vol), f"{svc_name}: no docker socket")
    check(not svc.get("privileged"), f"{svc_name}: not privileged")
    env = svc.get("environment") or {}
    check(not any(re.search(r"PASSWORD|DATABASE_URL|POSTGRES|JWT", str(k)) for k in env), f"{svc_name}: no DB / app secret in environment")
for name, svc in (("hermes", hermes), ("mcp-server", mcp)):
    check("no-new-privileges:true" in (svc.get("security_opt") or []), f"{name}: no-new-privileges")
    check(svc.get("cap_drop") == ["ALL"], f"{name}: all capabilities dropped first")
    check(not svc.get("env_file"), f"{name}: no separate env file")
sync = services["hermes-sync"]
check("no-new-privileges:true" in (sync.get("security_opt") or []) and sync.get("cap_drop") == ["ALL"] and not sync.get("cap_add")
      and sync.get("read_only") is True, "hermes-sync: no-new-privileges, no capability, read-only root")
check(sync.get("user") == "10000:10000", "hermes-sync: runs as the config owner (uid 10000), not root")
check(sync.get("networks") == ["quantum_internal"], "hermes-sync: only the main app's network")
check((hermes.get("depends_on") or {}).get("hermes-sync", {}).get("condition") == "service_healthy",
      "Hermes starts only after the tool switches are written")
check(mcp.get("read_only") is True, "mcp-server: read-only root filesystem")
check(not mcp.get("cap_add"), "mcp-server: no capability added back")
henv = hermes.get("environment") or {}
check(str(henv.get("API_SERVER_ENABLED")).lower() == "true"
      and henv.get("API_SERVER_KEY") == "${API_SERVER_KEY:-}"
      and henv.get("QF_SERVICE_TOKEN") == "${QF_SERVICE_TOKEN:-}"
      and henv.get("ANTHROPIC_API_KEY") == "${ANTHROPIC_API_KEY:-}",
      "hermes: secrets injected from root environment, not hardcoded")
check(str(henv.get("HERMES_DASHBOARD")) == "0", "hermes: dashboard off")
example = read(".env.example", root=REPO)
example_values = {
    line.split("=", 1)[0]: line.split("=", 1)[1]
    for line in example.splitlines()
    if "=" in line and not line.lstrip().startswith("#")
}
names = set(example_values)
check({"QF_SERVICE_TOKEN", "API_SERVER_KEY", "ANTHROPIC_API_KEY"} <= set(names),
      "root .env.example names Hermes environment variables")
check(all(not example_values[name] for name in ("QF_SERVICE_TOKEN", "API_SERVER_KEY", "ANTHROPIC_API_KEY")),
      "root .env.example leaves Hermes secrets empty")

# ── rendered config ──
base = yaml.safe_load(read("config", "hermes.base.yaml"))
models = yaml.safe_load(read("config", "models.yaml"))
cfg = render_config.render(base, models)
disabled = set((cfg.get("agent") or {}).get("disabled_toolsets") or [])
for toolset in ("terminal", "file", "code_execution", "browser", "computer_use", "cronjob", "connections",
                "catalog", "discord", "discord_admin", "web", "memory"):
    check(toolset in disabled, f"dangerous toolset {toolset!r} is disabled")
for toolset in ("delegation", "todo", "clarify", "session_search", "vision", "skills"):
    check(toolset not in disabled, f"safe toolset {toolset!r} stays on (only dangerous ones are off)")
check(cfg["memory"]["memory_enabled"] is False and cfg["memory"]["user_profile_enabled"] is False,
      "Hermes memory + user profile off (no guest data in memory)")
check(cfg["skills"]["write_approval"] is True, "skill writes need human approval")
check(cfg["auxiliary"]["background_review"]["enabled"] is False, "automatic skill / memory review off")
check(cfg["cron"]["allow_agent_scheduling"] is False, "agent cannot create its own cron jobs")
check(cfg["timezone"] == "Asia/Dhaka", "timezone BD")
check(str(((cfg.get("tools") or {}).get("tool_search") or {}).get("enabled")) == "off",
      "Tool Search off: the 7 MCP tools go to the model directly (found by the e2e test)")
check(models["provider"] == "main_app", "model: the main app's own key list (no separate key needed)")
check(cfg["model"]["provider"] == "custom:qf" and cfg["providers"]["qf"]["key_env"] == "QF_SERVICE_TOKEN"
      and cfg["providers"]["qf"]["api"].startswith("http://backend:8000/api/hermes/llm/v1"), "model provider = main app proxy")
check("api_key" not in str(cfg["providers"]), "no API key written into the Hermes config")
anth = render_config.render(base, {**models, "provider": "anthropic"})
check(anth["model"]["provider"] == "anthropic", "anthropic provider still renders (direct Claude key, optional)")
for bad in ({**models, "provider": "local"}, {**models, "main_app": {"base_url": "https://evil.example/v1"}}):
    try:
        render_config.render(base, bad)
        check(False, f"bad model config refused: {bad.get('provider')}")
    except ValueError:
        check(True, f"bad model config refused: {bad.get('provider')} {bad.get('main_app', {}).get('base_url', '')}".strip())

# ── tool switchboard: the app's catalog ↔ the Git fallback ↔ hermes-sync ──
ha_src = read("backend", "app", "hermes_agent.py", root=REPO)
catalog = re.findall(r'\{"key": "([\w:]+)", "group": "(\w+)", "risk": "(\w+)"', ha_src)
risky = {k for k, g, r in catalog if g == "hermes" and r in ("harmful", "extra")}
safe = {k for k, g, r in catalog if g == "hermes" and r == "safe"}
check(len(catalog) >= 30 and {"terminal", "file", "code_execution", "browser", "web", "memory"} <= risky,
      f"tool catalog has every Hermes toolset + the 7 Foundation tools ({len(catalog)})")
check(risky <= disabled, f"Git fallback: every harmful / extra-cost tool is off {sorted(risky - disabled) or ''}".strip())
check(not (safe & disabled), "Git fallback: every useful tool is on")
sys.path.insert(0, os.path.join(ROOT, "mcp_server"))
import sync as hsync  # noqa: E402

on_cfg = {"enabled_toolsets": ["skills", "web", "memory"], "disabled_toolsets": ["terminal"], "mcp_include": [], "version": "x"}
r = hsync.render(cfg, on_cfg)
check(r["platform_toolsets"]["api_server"] == ["skills", "web", "memory"] and r["agent"]["disabled_toolsets"] == ["terminal"],
      "hermes-sync: exactly the switched-on toolsets go to Hermes (api_server, cron, cli)")
check(r["memory"]["memory_enabled"] is True and cfg["memory"]["memory_enabled"] is False,
      "hermes-sync: switching memory on really turns Hermes memory on (and the Git config is not changed)")
check(r["mcp_servers"]["qf"]["enabled"] is False, "hermes-sync: all Foundation tools off → the MCP server is off")
check(hsync.render(cfg, None) == cfg, "hermes-sync: app unreachable → the Git config (harmful off) as it is")

# ── MCP tools = the main app's tools; skills only use tools that exist ──
app_tools = set(re.findall(r'^\s+"(\w+)": tool_\w+,$', read("backend", "app", "hermes_agent.py", root=REPO), re.M))
server = read("mcp_server", "server.py")
mcp_tools = set(re.findall(r"@mcp\.tool\(\)\ndef (\w+)\(", server))
included = set(cfg["mcp_servers"]["qf"]["tools"]["include"])
check(len(app_tools) >= 7 and mcp_tools == app_tools, f"MCP server tools = main app tools ({sorted(app_tools)})")
check(included == mcp_tools, "Hermes includes exactly the MCP server's tools")
check(cfg["mcp_servers"]["qf"]["url"].startswith("http://mcp-server:"), "MCP server only on the internal network")
check(not re.search(r"\b(delete|update|insert|drop|write)_\w+\(", server), "MCP server has no write / delete tool")
check("ticket" in server and not re.search(r"def \w+\([^)]*(contact_id|user_id|guest_id)", server),
      "no MCP tool takes a person's id (identity only from the ticket)")
skills_dir = os.path.join(ROOT, "skills")
skill_names = sorted(os.listdir(skills_dir))
check({"customer-support", "daily-report", "data-analysis"} <= set(skill_names), "the three skills exist")
known_tools = mcp_tools
for name in skill_names:
    text = read("skills", name, "SKILL.md")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta = yaml.safe_load(m.group(1)) if m else {}
    check(meta.get("name") == name and meta.get("description"), f"skill {name}: frontmatter name + description")
    used = set(re.findall(r"`(\w+)`", text)) & (known_tools | {"send_email", "send_whatsapp", "query_sql", "terminal"})
    check(used and used <= known_tools, f"skill {name}: uses only existing tools {sorted(used)}")

# ── eval file ──
errors = run_eval.validate(run_eval.load())
check(not errors, f"eval/questions.yaml valid (20–50 questions) {errors or ''}".strip())
check(run_eval.judge({"id": "x", "expect_any": ["ফি"]}, '{"reply": "ফি"}'), "eval: raw JSON answer is judged a failure")
check(not run_eval.judge({"id": "x", "escalate": True}, "একজন কর্মী যোগাযোগ করবেন।"), "eval: hand-over answer passes")

# ── no secrets in files that go to Git ──
secret = re.compile(r"(sk-ant-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|qfh_[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9]{20,})")
for dirpath, dirnames, filenames in os.walk(ROOT):
    dirnames[:] = [d for d in dirnames if d not in ("build", "__pycache__", ".git")]
    for fn in filenames:
        if fn == ".env":
            continue
        path = os.path.join(dirpath, fn)
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        check(not secret.search(text), f"no API key in {os.path.relpath(path, ROOT)}")

if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    for ok, name in results:
        print(("PASS " if ok else "FAIL ") + name)
    failed = sum(1 for ok, _ in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
