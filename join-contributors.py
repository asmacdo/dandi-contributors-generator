#!/usr/bin/env python3
import json
from pathlib import Path

contributors = json.loads(Path("contributors.json").read_text())
print(", ".join(c["name"] for c in contributors))
