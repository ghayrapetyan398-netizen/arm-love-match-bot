"""Docker HEALTHCHECK: healthy if the heartbeat file was updated recently."""
import os
import sys
import time
from pathlib import Path

MAX_AGE = int(os.getenv("HEALTH_MAX_AGE", "120"))
f = Path(os.getenv("HEARTBEAT_FILE", "/tmp/bot_heartbeat"))
try:
    age = time.time() - float(f.read_text().strip())
except (OSError, ValueError):
    print("no heartbeat")
    sys.exit(1)
print(f"heartbeat age {age:.0f}s")
sys.exit(0 if age < MAX_AGE else 1)
