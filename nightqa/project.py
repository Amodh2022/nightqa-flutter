"""Where a Flutter project keeps the things NightQA reads and writes."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .domain import Plan


@dataclass
class Project:
    app: Path
    flows: Path

    @classmethod
    def at(cls, app: str | Path, flows: str | Path | None = None) -> "Project":
        app = Path(app).resolve()
        return cls(app, Path(flows).resolve() if flows else app / "flows")

    @property
    def state(self) -> Path:
        return self.app / ".nightqa"

    @property
    def catalog_path(self) -> Path:
        return self.state / "catalog.json"

    @property
    def plans_dir(self) -> Path:
        return self.state / "plans"

    def package_name(self) -> str:
        pubspec = self.app / "pubspec.yaml"
        if not pubspec.is_file():
            raise FileNotFoundError(f"no pubspec.yaml in {self.app}")
        for line in pubspec.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^name:\s*['\"]?([A-Za-z_][\w]*)", line)
            if m:
                return m.group(1)
        raise ValueError(f"{pubspec} has no name")

    def load_plans(self) -> list[Plan]:
        if not self.plans_dir.is_dir():
            return []
        return [Plan.from_dict(json.loads(p.read_text(encoding="utf-8")))
                for p in sorted(self.plans_dir.glob("*.json"))]

    def save_plan(self, plan: Plan) -> None:
        self.plans_dir.mkdir(parents=True, exist_ok=True)
        path = self.plans_dir / f"{plan.slug}.json"
        text = json.dumps(plan.to_dict(), indent=2, ensure_ascii=False) + "\n"
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")

    def prune_plans(self, keep: set[str]) -> None:
        if self.plans_dir.is_dir():
            for p in self.plans_dir.glob("*.json"):
                if p.stem not in keep:
                    p.unlink()
