#!/usr/bin/env python3
"""Checks .env.config before a production deploy and says, in plain words, what is
still unsafe or missing. Exit code 1 when something must be fixed.

    python3 scripts/preflight.py            # reads ./.env.config
    python3 scripts/preflight.py other.env
"""
import re
import sys
from pathlib import Path

# the messages are Bengali: a Windows console (cp1252) would crash printing them
sys.stdout.reconfigure(encoding="utf-8")

path = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / ".env.config")
if not path.exists():
    print(f"✗ {path} নেই — repo-root .env.config তৈরি করে মানগুলো দিন")
    sys.exit(1)

env: dict[str, str] = {}
for line in path.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    value = value.strip().strip('"').strip("'")
    env[key.strip()] = re.sub(r"\$\{(\w+)\}", lambda m: env.get(m.group(1), ""), value)

errors: list[str] = []
warnings: list[str] = []


def need(key: str, why: str, check=lambda v: bool(v)) -> None:
    value = env.get(key, "")
    if not value or "CHANGE_ME" in value or not check(value):
        errors.append(f"{key}: {why}")


need("DOMAIN", "আপনার domain দিন (যেমন crm.example.com)", lambda v: "." in v and "://" not in v and v != "crm.example.com")
need("POSTGRES_PASSWORD", "কমপক্ষে 16 অক্ষরের random password (শুধু letter/number)",
     lambda v: len(v) >= 16 and v.isalnum())
need("JWT_SECRET", "কমপক্ষে 48 অক্ষরের random মান: openssl rand -hex 48", lambda v: len(v) >= 48)
need("INITIAL_ADMIN_EMAIL", "আসল admin email দিন", lambda v: "@" in v and not v.endswith("@example.com"))
need("INITIAL_ADMIN_PASSWORD", "কমপক্ষে 10 অক্ষর, letter ও number সহ",
     lambda v: len(v) >= 10 and any(c.isalpha() for c in v) and any(c.isdigit() for c in v))
need("PUBLIC_BASE_URL", "https:// দিয়ে শুরু হতে হবে", lambda v: v.startswith("https://"))
need("CORS_ORIGINS", "https://<domain> দিন, localhost নয়", lambda v: v.startswith("https://") and "localhost" not in v)
need("VAULT_MASTER_KEY", "দিন (openssl rand -base64 32) — না দিলে SMTP/SSLCommerz/AI key database-এ খোলা থাকে",
     lambda v: len(v) >= 32)

if env.get("PUBLIC_BASE_URL") and env.get("DOMAIN") and env["DOMAIN"] not in env["PUBLIC_BASE_URL"]:
    errors.append("PUBLIC_BASE_URL-এ DOMAIN নেই — payment redirect ও email link ভুল জায়গায় যাবে")
if env.get("JWT_SECRET") and "CHANGE_ME" not in env["JWT_SECRET"] and env["JWT_SECRET"] == env.get("VAULT_MASTER_KEY"):
    errors.append("JWT_SECRET আর VAULT_MASTER_KEY আলাদা হতে হবে")
if env.get("TRUST_PROXY_HEADERS", "true").lower() != "true":
    warnings.append("TRUST_PROXY_HEADERS=false: trusted proxy-এর পেছনে সব visitor একই IP দেখাতে পারে (login limit সবার জন্য একসাথে)")
if env.get("RESET_ADMIN_PASSWORD_ON_START", "").lower() == "true":
    errors.append("RESET_ADMIN_PASSWORD_ON_START=true — প্রতিবার চালু হলে admin password .env.config-এর মানে ফিরে যাবে; শুধু জরুরি অবস্থায় একবারের জন্য দিন")
if not env.get("AI_API_KEY"):
    warnings.append("AI_API_KEY খালি — AI chat চালু করতে Settings → AI-তে key দিন (বা এখানে)")
if int(env.get("JWT_EXPIRE_MINUTES", "480") or 480) > 1440:
    warnings.append("JWT_EXPIRE_MINUTES এক দিনের বেশি — চুরি হওয়া login বেশি সময় কাজ করবে")
warnings.append("INITIAL_ADMIN_PASSWORD শুধু প্রথম চালুর জন্য — login করে password বদলানোর পর .env.config-এ এটাকে অন্য একটা random মান করে দিন (খালি রাখবেন না)")

for e in errors:
    print("✗", e)
for w in warnings:
    print("!", w)
if not errors:
    print("✓ .env.config production-এর জন্য ঠিক আছে" + (" (উপরের সতর্কতাগুলো দেখে নিন)" if warnings else ""))
sys.exit(1 if errors else 0)
