# Hermes Agent — official image, version AND digest pinned (never :latest).
# v0.23.0 = released 2026-11-05 (>= 2 weeks old on 2026-11-20). Multi-arch manifest digest from Docker Hub.
# Upgrade: change tag + digest together, read the release notes, rerun checks/check_config.py and the sandbox probe.
FROM nousresearch/hermes-agent:v0.23.0@sha256:adb7890916de63245523492be8f68f9d2095fecbec4e2a6dab7960381f0fc002

# Our config (rendered from ai-agent/config/*.yaml) and skills (Git). hermes-seed copies them into the data volume
# before every start, so a change Hermes makes to them does not survive a restart.
COPY build/config.yaml /opt/hermes-seed/config.yaml
COPY skills /opt/hermes-seed/skills
