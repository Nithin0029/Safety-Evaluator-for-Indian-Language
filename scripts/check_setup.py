"""Setup check: packages installed, package importable, API key present.

Run from the project folder:  python -m scripts.check_setup
"""
import os

from dotenv import load_dotenv

import safety_eval
from safety_eval.config import PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env")

for name in ["openai", "streamlit", "plotly", "pandas", "pytest"]:
    module = __import__(name)
    print(f"OK  {name:<10} {getattr(module, '__version__', '')}")
print(f"OK  safety_eval {safety_eval.__version__}")

key = os.environ.get("GROQ_API_KEY", "")
if key.startswith("gsk_"):
    print(f"OK  GROQ_API_KEY found ({len(key)} characters)")
else:
    print("MISSING  GROQ_API_KEY: check your .env file")
