import json
from pathlib import Path

from app.main import app


def main():
    destination = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
    destination.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(app.openapi()['paths'])} API paths to {destination}")


if __name__ == "__main__":
    main()
