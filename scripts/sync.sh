#!/bin/sh
# Hermes installs only its own folder, so it needs its own copy of the shared files.
cd "$(dirname "$0")/.." && cp shared/timp_bridge.py shared/policy.json hermes/route/ && cp skills/timp-private-inference/SKILL.md hermes/skills/timp-private-inference/
