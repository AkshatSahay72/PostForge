from pydantic import BaseModel, ConfigDict, Field

from app.renderer.schemas import RenderConfig


class GenerateLLMOutput(BaseModel):
    """Expected JSON output from the LLM for post generation."""

    model_config = ConfigDict(extra="ignore")

    config: RenderConfig
    captions: list[str] = Field(default_factory=list, max_length=2)
