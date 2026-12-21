from __future__ import annotations

import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
REQUIRED_DEMO_KEYS = (
    "DEMO_MANAGER_118_TOKEN",
    "DEMO_MANAGER_119_TOKEN",
    "DEMO_ADMIN_TOKEN",
    "A2A_DEMO_BEARER",
)


def main() -> None:
    content = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else (ROOT / ".env.example").read_text(encoding="utf-8")
    lines = content.splitlines()
    values = {}
    for line in lines:
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    changed = False
    for key in REQUIRED_DEMO_KEYS:
        if not values.get(key):
            replacement = secrets.token_urlsafe(24)
            matched = False
            updated = []
            for line in lines:
                if line.startswith(key + "="):
                    updated.append(f"{key}={replacement}")
                    matched = True
                else:
                    updated.append(line)
            if not matched:
                updated.append(f"{key}={replacement}")
            lines = updated
            changed = True
    if changed or not ENV_FILE.exists():
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Local demo credentials are ready in the ignored .env file. No bearer values were printed.")


if __name__ == "__main__":
    main()
