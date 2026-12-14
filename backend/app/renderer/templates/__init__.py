from app.renderer.schemas import PhotoProfile, TemplateSpec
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


def score_template_for_profile(slug: str, profile: PhotoProfile | None) -> float:
    """Deterministically score a template for a given PhotoProfile."""
    canonical = TEMPLATE_ALIASES.get(slug, slug)
    if profile is None:
        defaults = {"new_stock": 3.0, "offer": 2.0, "announcement": 1.0}
        return defaults.get(canonical, 0.5)

    is_weak_photo = profile.blur_score >= 0.75 or profile.subject_size_pct < 0.08
    if canonical == "announcement":
        return 4.5 if is_weak_photo else 0.5

    if canonical == "offer":
        score = 1.5
        if profile.cutout_available:
            score += 2.5
        if profile.orientation == "portrait":
            score += 2.0
        if profile.empty_regions.left >= 0.40:
            score += 1.5
        if 0.15 <= profile.subject_size_pct <= 0.55:
            score += 1.0
        return score

    if canonical == "new_stock":
        score = 2.0
        if profile.orientation in ("landscape", "square"):
            score += 2.0
        if profile.empty_regions.bottom >= 0.30 or profile.empty_regions.top >= 0.30:
            score += 1.2
        if profile.subject_size_pct >= 0.20:
            score += 1.0
        return score

    return 0.5


def rank_template_slugs(profile: PhotoProfile | None, available_slugs: list[str]) -> list[str]:
    """Return available template slugs ordered best-fit first for the PhotoProfile."""
    indexed = list(enumerate(available_slugs))
    indexed.sort(key=lambda pair: (-score_template_for_profile(pair[1], profile), pair[0]))
    return [slug for _, slug in indexed]
