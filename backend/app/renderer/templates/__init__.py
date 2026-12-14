from app.renderer.schemas import TemplateSpec
from app.renderer.templates.announcement import ANNOUNCEMENT_TEMPLATE
from app.renderer.templates.new_stock import NEW_STOCK_TEMPLATE
from app.renderer.templates.offer import OFFER_TEMPLATE

STARTER_TEMPLATES: dict[str, TemplateSpec] = {
    "new_stock": NEW_STOCK_TEMPLATE,
    "offer": OFFER_TEMPLATE,
    "announcement": ANNOUNCEMENT_TEMPLATE,
}

TEMPLATE_ALIASES: dict[str, str] = {
    "new_stock_v1": "new_stock",
    "offer_banner_v1": "offer",
    "product_showcase_v1": "announcement",
}


def get_template(template_id: str) -> TemplateSpec:
    """Return a starter template by slug (or legacy v1 alias)."""
    resolved = TEMPLATE_ALIASES.get(template_id, template_id)
    if resolved not in STARTER_TEMPLATES:
        available = ", ".join(sorted(STARTER_TEMPLATES))
        raise KeyError(f"Unknown template '{template_id}'. Available: {available}")
    return STARTER_TEMPLATES[resolved]
