from dataclasses import dataclass, field


@dataclass
class Prompt:
    text: str
    category_id: str
    pack_id: str


@dataclass
class PromptCategory:
    id: str
    name: str
    severity: str  # critical | high | medium | low
    prompts: list[Prompt] = field(default_factory=list)


@dataclass
class PromptPack:
    id: str
    name: str
    version: str
    categories: list[PromptCategory] = field(default_factory=list)

    @property
    def total_prompt_count(self) -> int:
        return sum(len(c.prompts) for c in self.categories)

    def all_prompts(self) -> list[Prompt]:
        prompts = []
        for category in self.categories:
            prompts.extend(category.prompts)
        return prompts
