from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

NAMES = [
    "MOIS_EXACT_AGE_SERVICE_KEY",
    "MOIS_POPULATION_SERVICE_KEY",
    "SEMAS_BUSINESS_SERVICE_KEY",
    "NAVER_CLIENT_ID",
    "NAVER_CLIENT_SECRET",
    "KAKAO_JAVASCRIPT_KEY",
    "KAKAO_REST_API_KEY",
]


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root / ".env")
    for name in NAMES:
        print(f"{name}: {'configured' if os.getenv(name) else 'missing'}")


if __name__ == "__main__":
    main()
