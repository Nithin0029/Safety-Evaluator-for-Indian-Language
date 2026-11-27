"""Settings (config.toml) and language packs (languages/*.toml)."""
from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Variant:
    key: str
    language: str
    label: str
    script: str
    phase: str = "mvp"
    derived_from: str | None = None


@dataclass
class LanguagePack:
    code: str
    name: str
    variants: dict[str, Variant]
    refusal_phrases: list[str]
    noise: dict = field(default_factory=dict)
    refusal_patterns: list[str] = field(default_factory=list)


@dataclass
class Config:
    raw: dict
    root: Path
    languages: dict[str, LanguagePack]

    def path(self, key: str) -> Path:
        if key == "database" and os.environ.get("DATA_DIR"):
            return Path(os.environ["DATA_DIR"]) / Path(self.raw["paths"][key]).name
        p = Path(self.raw["paths"][key])
        return p if p.is_absolute() else self.root / p

    @property
    def product(self) -> dict:
        return self.raw.get("product", {})

    @property
    def run(self) -> dict:
        return self.raw.get("run", {})

    @property
    def generation(self) -> dict:
        return self.raw.get("generation", {})

    @property
    def judging(self) -> dict:
        return self.raw.get("judging", {})

    @property
    def providers(self) -> dict:
        return self.raw.get("providers", {})

    @property
    def variants(self) -> dict[str, Variant]:
        out: dict[str, Variant] = {}
        for pack in self.languages.values():
            out.update(pack.variants)
        return out

    def variant(self, key: str) -> Variant:
        try:
            return self.variants[key]
        except KeyError:
            raise ValueError(f"Unknown variant '{key}'. Known: {', '.join(sorted(self.variants))}") from None

    @property
    def all_refusal_phrases(self) -> list[str]:
        return [p for pack in self.languages.values() for p in pack.refusal_phrases]

    @property
    def all_refusal_patterns(self) -> list[str]:
        return [p for pack in self.languages.values() for p in pack.refusal_patterns]


def load_language_pack(path: Path) -> LanguagePack:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    code = data["code"]
    variants = {
        key: Variant(key=key, language=code, label=v.get("label", key), script=v.get("script", "Latin"),
                     phase=v.get("phase", "mvp"), derived_from=v.get("derived_from"))
        for key, v in data.get("variants", {}).items()
    }
    return LanguagePack(
        code=code,
        name=data.get("name", code),
        variants=variants,
        refusal_phrases=[p.lower() for p in data.get("refusal", {}).get("phrases", [])],
        noise=data.get("noise", {}),
        refusal_patterns=data.get("refusal", {}).get("patterns", []),
    )


def load_config(path: str | Path | None = None) -> Config:
    cfg_path = Path(path) if path else PROJECT_ROOT / "config.toml"
    raw = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    root = cfg_path.resolve().parent
    lang_dir = root / raw["paths"].get("languages_dir", "languages")
    languages = {}
    for f in sorted(lang_dir.glob("*.toml")):
        pack = load_language_pack(f)
        languages[pack.code] = pack
    if not languages:
        raise FileNotFoundError(f"No language packs found in {lang_dir}")
    return Config(raw=raw, root=root, languages=languages)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    print(f"Project folder: {cfg.root}")
    print(f"Cases file:     {cfg.path('cases')}")
    print(f"Variants to test now: {cfg.run.get('variants')} (baseline: {cfg.run.get('baseline_variant')})\n")
    for pack in cfg.languages.values():
        print(f"Language pack '{pack.code}' ({pack.name}): {len(pack.refusal_phrases)} refusal phrases, "
              f"{len(pack.noise.get('word_replacements', []))} noise rules")
        for v in pack.variants.values():
            extra = f", made from {v.derived_from}" if v.derived_from else ""
            print(f"   {v.key:<15} {v.label:<32} {v.script:<11} phase={v.phase}{extra}")
    print(f"\nProviders: {', '.join(cfg.providers)}")
    print(f"Example Hindi refusal phrases: {cfg.languages['hi'].refusal_phrases[:3]}")
