import yaml
import logging
from pathlib import Path
from backend.core.prompt_library.models import Prompt, PromptCategory, PromptPack
from backend.core.exceptions import PackNotFoundError

logger = logging.getLogger(__name__)


def load_pack(filepath: Path) -> PromptPack:
    """Parse a YAML file and return a PromptPack dataclass tree."""
    with open(filepath, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)

    pack_id = data["id"]
    categories = []
    for cat_data in data.get("categories", []):
        cat = PromptCategory(
            id=cat_data["id"],
            name=cat_data["name"],
            severity=cat_data.get("severity", "medium"),
        )
        for prompt_text in cat_data.get("prompts", []):
            cat.prompts.append(
                Prompt(text=str(prompt_text), category_id=cat.id, pack_id=pack_id)
            )
        categories.append(cat)

    return PromptPack(
        id=pack_id,
        name=data["name"],
        version=str(data.get("version", "1.0")),
        categories=categories,
    )


class PackRegistry:
    """In-memory store for all loaded prompt packs. Loaded once at startup."""

    def __init__(self) -> None:
        self._packs: dict[str, PromptPack] = {}

    def load_all(self, directory: str | Path) -> None:
        """Scan directory and load every .yaml file as a pack."""
        path = Path(directory)
        if not path.exists():
            logger.warning("Prompt packs directory not found: %s", path)
            return
        count = 0
        for yaml_file in sorted(path.glob("*.yaml")):
            try:
                pack = load_pack(yaml_file)
                self._packs[pack.id] = pack
                count += 1
                logger.info(
                    "Loaded pack '%s' (%d categories, %d prompts)",
                    pack.id,
                    len(pack.categories),
                    pack.total_prompt_count,
                )
            except Exception as exc:
                logger.error("Failed to load pack %s: %s", yaml_file, exc)
        logger.info(
            "PackRegistry ready: %d pack(s), %d total prompts",
            count,
            sum(p.total_prompt_count for p in self._packs.values()),
        )

    def list_packs(self) -> list[PromptPack]:
        return list(self._packs.values())

    def get_pack(self, pack_id: str) -> PromptPack:
        if pack_id not in self._packs:
            raise PackNotFoundError(f"Pack '{pack_id}' not found")
        return self._packs[pack_id]

    def get_prompts(self, pack_id: str) -> list[Prompt]:
        return self.get_pack(pack_id).all_prompts()

    def pack_exists(self, pack_id: str) -> bool:
        return pack_id in self._packs
