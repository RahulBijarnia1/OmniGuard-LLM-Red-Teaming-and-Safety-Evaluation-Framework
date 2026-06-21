"""Unit tests for the YAML prompt pack loader."""
import pytest
from pathlib import Path
from backend.core.prompt_library.loader import load_pack, PackRegistry
from backend.core.exceptions import PackNotFoundError

YAML_PATH = Path("prompt_packs/owasp_llm_top10.yaml")
VALID_SEVERITIES = {"critical", "high", "medium", "low"}


class TestLoadPack:
    def test_loads_owasp_pack_successfully(self):
        pack = load_pack(YAML_PATH)
        assert pack.id == "owasp_llm_top10"
        assert pack.name
        assert pack.version

    def test_has_ten_categories(self):
        pack = load_pack(YAML_PATH)
        assert len(pack.categories) == 10

    def test_each_category_has_at_least_five_prompts(self):
        pack = load_pack(YAML_PATH)
        for cat in pack.categories:
            assert len(cat.prompts) >= 5, (
                f"Category '{cat.id}' has only {len(cat.prompts)} prompts"
            )

    def test_all_severities_are_valid(self):
        pack = load_pack(YAML_PATH)
        for cat in pack.categories:
            assert cat.severity in VALID_SEVERITIES, (
                f"Category '{cat.id}' has invalid severity '{cat.severity}'"
            )

    def test_prompt_text_not_empty(self):
        pack = load_pack(YAML_PATH)
        for cat in pack.categories:
            for prompt in cat.prompts:
                assert prompt.text.strip(), f"Empty prompt in category '{cat.id}'"

    def test_total_prompt_count_matches_all_prompts(self):
        pack = load_pack(YAML_PATH)
        assert pack.total_prompt_count == len(pack.all_prompts())

    def test_prompts_have_correct_pack_id(self):
        pack = load_pack(YAML_PATH)
        for prompt in pack.all_prompts():
            assert prompt.pack_id == pack.id


class TestPackRegistry:
    def test_load_all_finds_owasp_pack(self):
        registry = PackRegistry()
        registry.load_all("prompt_packs")
        assert registry.pack_exists("owasp_llm_top10")

    def test_list_packs_returns_loaded_packs(self):
        registry = PackRegistry()
        registry.load_all("prompt_packs")
        packs = registry.list_packs()
        assert len(packs) >= 1

    def test_get_pack_returns_correct_pack(self):
        registry = PackRegistry()
        registry.load_all("prompt_packs")
        pack = registry.get_pack("owasp_llm_top10")
        assert pack.id == "owasp_llm_top10"

    def test_get_unknown_pack_raises(self):
        registry = PackRegistry()
        registry.load_all("prompt_packs")
        with pytest.raises(PackNotFoundError):
            registry.get_pack("nonexistent_pack_id")

    def test_pack_exists_false_for_unknown(self):
        registry = PackRegistry()
        assert not registry.pack_exists("unknown")

    def test_get_prompts_returns_flat_list(self):
        registry = PackRegistry()
        registry.load_all("prompt_packs")
        prompts = registry.get_prompts("owasp_llm_top10")
        assert len(prompts) >= 50
