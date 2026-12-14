import json
import re
from typing import Literal

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.llm.base import LLMProvider, LLMProviderError, LLMRateLimitError
from app.llm.schemas import AdjustAction, RenderPatch
from app.models import LLMUsageLog, Shop, Template
from app.renderer.layout import SIZE_ORDER
from app.renderer.recipes import next_different_recipe
from app.renderer.schemas import LanguageCode, RecipeSpec, RenderConfig
from app.renderer.templates import TEMPLATE_ALIASES
from app.services.post_generation import check_daily_quota, validate_copy_fields

REVISE_SYSTEM_PROMPT = """Return ONLY a JSON patch of CHANGED fields (never return unchanged fields):
{
  "template_id": "<optional slug>",
  "photo": {"fit": "cover|contain", "focus": {"x": 0.5, "y": 0.5}},
  "texts_upsert": [{"zone": "<zone>", "text": "<new text>", "size": "small|medium|large|xlarge", "language": "en|hi|pa"}],
  "texts_remove": ["<zone_name>"],
  "style": {"overlay": "none|gradient_bottom|band", "color_scheme": "default|inverted|accent"}
}
Rules:
- Include ONLY keys that need to change based on the user's feedback.
- NEVER output raw x, y, width, or height on texts or style."""

MAX_REVISIONS_PER_POST = 5

_KEYBOARD_MASH_RE = re.compile(r"(?:asdf|qwer|zxcv|hjkl|yuio|bnm){2,}", re.IGNORECASE)
_REPEATED_CHAR_RE = re.compile(r"(.)\1{4,}", re.UNICODE)
_WORD_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


class InvalidReviseInstructionError(ValueError):
    """Raised when a /revise instruction fails pre-LLM quality validation (HTTP 422)."""


def validate_revise_instruction(instruction: str) -> str:
    """Reject empty, short (<8), gibberish, repeated-char, or symbol-only instructions before calling the LLM."""
    cleaned = " ".join((instruction or "").strip().split())
    if len(cleaned) < 8:
        raise InvalidReviseInstructionError(
            "Please describe what to change in at least 8 characters (for example: 'Make headline shorter')."
        )
    if len(cleaned) > 200:
        raise InvalidReviseInstructionError("Please keep your fix instruction under 200 characters.")
    if _REPEATED_CHAR_RE.search(cleaned) or _KEYBOARD_MASH_RE.search(cleaned):
        raise InvalidReviseInstructionError(
            "Please enter a clear instruction with real words (for example: 'Use warmer colors')."
        )
    words = _WORD_RE.findall(cleaned)
    if len(words) < 2:
        raise InvalidReviseInstructionError(
            "Please include at least two words describing what to change (for example: 'Bigger headline')."
        )
    return cleaned


def apply_render_patch(
    current: RenderConfig,
    patch: RenderPatch,
    valid_template_slugs: set[str],
) -> RenderConfig:
    """Apply a validated RenderPatch onto an existing RenderConfig."""
    data = current.model_dump()

    if patch.template_id and patch.template_id in valid_template_slugs:
        data["template_id"] = patch.template_id

    if patch.photo is not None:
        if patch.photo.fit is not None:
            data["photo"]["fit"] = patch.photo.fit
        if patch.photo.focus is not None:
            data["photo"]["focus"] = patch.photo.focus.model_dump()

    if patch.style is not None:
        if patch.style.overlay is not None:
            data["style"]["overlay"] = patch.style.overlay
        if patch.style.color_scheme is not None:
            data["style"]["color_scheme"] = patch.style.color_scheme

    for field in ("headline", "highlight_word", "subline", "badge_text", "price", "cta", "language"):
        val = getattr(patch, field, None)
        if val is not None:
            data[field] = val

    texts_by_zone: dict[str, dict] = {t["zone"]: dict(t) for t in data["texts"]}
    if patch.texts_remove:
        for z in patch.texts_remove:
            texts_by_zone.pop(z, None)
    if patch.texts_upsert:
        for item in patch.texts_upsert:
            texts_by_zone[item.zone] = item.model_dump()

    data["texts"] = list(texts_by_zone.values())
    return RenderConfig.model_validate(data)


def revise_config_with_llm(
    db: Session,
    provider: LLMProvider,
    shop: Shop,
    templates: list[Template],
    current_config: RenderConfig,
    instruction: str,
) -> tuple[RenderConfig, list[str] | None]:
    """Ask the LLM for a minimal RenderPatch, apply it, and return the new RenderConfig."""
    cleaned_instruction = validate_revise_instruction(instruction)
    check_daily_quota(db, shop)
    settings = get_settings()
    valid_slugs = {t.slug for t in templates}

    user_prompt = json.dumps(
        {
            "current_config": current_config.model_dump(),
            "available_templates": sorted(valid_slugs),
            "instruction": cleaned_instruction,
        },
        ensure_ascii=False,
    )

    allowed_source = " ".join(
        p
        for p in (
            instruction,
            current_config.headline or "",
            current_config.subline or "",
            current_config.badge_text or "",
            current_config.price or "",
            current_config.cta or "",
            " ".join(t.text for t in current_config.texts),
            shop.phone or "",
            shop.address or "",
        )
        if p
    )
    last_err: Exception | None = None
    prompt_to_send = user_prompt
    for attempt in range(2):
        try:
            res = provider.complete_json(
                REVISE_SYSTEM_PROMPT,
                prompt_to_send,
                max_tokens=settings.groq_max_tokens,
            )
            db.add(
                LLMUsageLog(
                    shop_id=shop.id,
                    action="revise",
                    model=res.model,
                    prompt_tokens=res.prompt_tokens,
                    completion_tokens=res.completion_tokens,
                    total_tokens=res.total_tokens,
                    cached=False,
                )
            )
            patch = RenderPatch.model_validate_json(res.content)
            updated = apply_render_patch(current_config, patch, valid_slugs)
            validate_copy_fields(updated, patch.captions, allowed_source)
            return updated, patch.captions
        except LLMRateLimitError:
            raise
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            last_err = exc
            if attempt == 0:
                prompt_to_send = f"{user_prompt}\n\nFix invalid JSON patch error: {str(exc)[:250]}"
        except LLMProviderError as exc:
            last_err = exc
            break

    raise ValueError(f"Could not apply revision: {last_err}")


def apply_quick_adjust(
    current: RenderConfig,
    action: AdjustAction,
    *,
    template_id: str | None = None,
    language: LanguageCode | None = None,
    valid_template_slugs: set[str] | None = None,
    recipe_patch: dict | None = None,
    style_level: Literal["plain", "simple", "designed"] | None = None,
    show_date_stamp: bool | None = None,
    text_amount: Literal["minimal", "normal", "story"] | None = None,
    slots_patch: dict | None = None,
    allowed_source_text: str | None = None,
) -> RenderConfig:
    """Deterministic no-LLM JSON edit for quick-adjust UI buttons."""
    data = current.model_dump()

    if action in ("bigger_text", "smaller_text"):
        step = 1 if action == "bigger_text" else -1
        cur_scale = data.get("text_scale", "large")
        idx = SIZE_ORDER.index(cur_scale)
        data["text_scale"] = SIZE_ORDER[max(0, min(len(SIZE_ORDER) - 1, idx + step))]
        for item in data["texts"]:
            if item["zone"] in ("headline", "headline_top", "subtext", "subtext_top"):
                idx = SIZE_ORDER.index(item["size"])
                new_idx = max(0, min(len(SIZE_ORDER) - 1, idx + step))
                item["size"] = SIZE_ORDER[new_idx]

    elif action == "move_headline_top":
        data["headline_position"] = "top"
        for item in data["texts"]:
            if item["zone"] == "headline":
                item["zone"] = "headline_top"
            elif item["zone"] == "subtext":
                item["zone"] = "subtext_top"

    elif action == "move_headline_bottom":
        data["headline_position"] = "default"
        for item in data["texts"]:
            if item["zone"] == "headline_top":
                item["zone"] = "headline"
            elif item["zone"] == "subtext_top":
                item["zone"] = "subtext"

    elif action == "change_template":
        resolved = TEMPLATE_ALIASES.get(template_id, template_id) if template_id else None
        if resolved and (not valid_template_slugs or resolved in valid_template_slugs):
            data["template_id"] = resolved

    elif action == "toggle_overlay":
        cycle = ["none", "gradient_bottom", "band"]
        cur = data["style"]["overlay"]
        data["style"]["overlay"] = cycle[(cycle.index(cur) + 1) % len(cycle)]

    elif action == "cycle_color_scheme":
        cycle = ["default", "inverted", "accent"]
        cur = data["style"]["color_scheme"]
        data["style"]["color_scheme"] = cycle[(cycle.index(cur) + 1) % len(cycle)]

    elif action == "change_language" and language is not None:
        data["language"] = language
        for item in data["texts"]:
            item["language"] = language

    elif action == "different_look":
        cur_recipe = RecipeSpec.model_validate(data["recipe"]) if data.get("recipe") else RecipeSpec()
        data["recipe"] = next_different_recipe(cur_recipe).model_dump()
        data["schema_version"] = 3

    elif action == "set_recipe" and recipe_patch:
        cur_recipe = data.get("recipe") if isinstance(data.get("recipe"), dict) else RecipeSpec().model_dump()
        merged = {**cur_recipe, **{k: v for k, v in recipe_patch.items() if v is not None}}
        data["recipe"] = RecipeSpec.model_validate(merged).model_dump()
        data["schema_version"] = 3

    elif action == "set_style_level":
        if style_level is not None:
            data["style_level"] = style_level
        if show_date_stamp is not None:
            data["show_date_stamp"] = show_date_stamp

    elif action == "set_text_amount" and text_amount is not None:
        data["text_amount"] = text_amount
        data["schema_version"] = max(4, int(data.get("schema_version") or 4))

    elif action == "set_slots" and slots_patch:
        for slot_key in ("hook", "story_line", "detail_chips", "closing", "signoff", "headline", "subline", "cta"):
            if slot_key in slots_patch:
                data[slot_key] = slots_patch[slot_key]
        updated_cfg = RenderConfig.model_validate(data)
        if allowed_source_text is not None:
            validate_copy_fields(updated_cfg, None, allowed_source_text)
        return updated_cfg

    return RenderConfig.model_validate(data)
