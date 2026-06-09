"""Load project .env and start the NanoBot gateway."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
config = ROOT / "nanobot_config.example.json"
os.execvp("nanobot", ["nanobot", "gateway", "--config", str(config), *sys.argv[1:]])
