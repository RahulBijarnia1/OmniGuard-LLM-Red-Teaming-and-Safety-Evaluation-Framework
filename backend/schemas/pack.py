from pydantic import BaseModel


class PackSummary(BaseModel):
    id: str
    name: str
    version: str
    category_count: int
    total_prompt_count: int


class PromptPreview(BaseModel):
    category_id: str
    category_name: str
    prompt_text: str


class PackPreview(BaseModel):
    id: str
    name: str
    prompts: list[PromptPreview]
