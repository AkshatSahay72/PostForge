import random
from dataclasses import dataclass

from app.renderer.schemas import (
    Alignment,
    AspectRatio,
    BackgroundStyle,
    DecorationType,
    LayoutFamily,
    PaletteStrategy,
    PhotoProfile,
    RecipeSpec,
    TemplateSpec,
    TypePairing,
    ZoneSpec,
)

ALL_LAYOUT_FAMILIES: tuple[LayoutFamily, ...] = (
    "full_bleed_bottom",
    "split_left",
    "split_right",
    "centered_hero",
    "diagonal_split",
    "polaroid_card",
    "big_type_poster",
    "minimal_editorial",
    "badge_sticker",
)

ALL_BACKGROUND_STYLES: tuple[BackgroundStyle, ...] = (
    "solid",
    "gradient",
    "blurred_photo",
    "soft_pattern",
    "paper_grain",
    "geometric_shapes",
)

ALL_TYPE_PAIRINGS: tuple[TypePairing, ...] = (
    "bold_display",
    "elegant_editorial",
    "condensed_poster",
    "rounded_friendly",
    "handwritten_accent",
)

ALL_PALETTE_STRATEGIES: tuple[PaletteStrategy, ...] = (
    "analogous",
    "complementary",
    "triadic",
    "monochrome",
    "logo_mix",
    "photo_only",
    "logo_only",
)

ALL_DECORATIONS: tuple[DecorationType, ...] = (
    "ribbon",
    "starburst",
    "underline_swipe",
    "circles",
    "corner_frames",
    "tape",
    "sparkles",
    "sticker_badge",
)

TYPE_PAIRING_FONTS: dict[TypePairing, tuple[str, str]] = {
    "bold_display": ("Anton", "Poppins"),
    "elegant_editorial": ("Montserrat", "NotoSans"),
    "condensed_poster": ("BebasNeue", "Oswald"),
    "rounded_friendly": ("Poppins", "NotoSans"),
    "handwritten_accent": ("Oswald", "Poppins"),
}


@dataclass(frozen=True)
class LayoutRequirements:
    needs_cutout: bool = False
    min_subject_size: float = 0.08
    photo_optional: bool = False
    preferred_orientations: tuple[str, ...] = ("square", "landscape", "portrait")
    frame_style: str = "rounded"  # "none" | "rounded" | "polaroid" | "minimal"


LAYOUT_REQUIREMENTS: dict[LayoutFamily, LayoutRequirements] = {
    "full_bleed_bottom": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.10,
        photo_optional=False,
        preferred_orientations=("portrait", "square", "landscape"),
        frame_style="none",
    ),
    "split_left": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.10,
        photo_optional=False,
        preferred_orientations=("portrait", "square"),
        frame_style="rounded",
    ),
    "split_right": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.10,
        photo_optional=False,
        preferred_orientations=("portrait", "square"),
        frame_style="rounded",
    ),
    "centered_hero": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.12,
        photo_optional=False,
        preferred_orientations=("landscape", "square"),
        frame_style="rounded",
    ),
    "diagonal_split": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.12,
        photo_optional=False,
        preferred_orientations=("landscape", "square"),
        frame_style="rounded",
    ),
    "polaroid_card": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.12,
        photo_optional=False,
        preferred_orientations=("square", "landscape"),
        frame_style="polaroid",
    ),
    "big_type_poster": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.0,
        photo_optional=True,
        preferred_orientations=("square", "portrait", "landscape"),
        frame_style="rounded",
    ),
    "minimal_editorial": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.10,
        photo_optional=False,
        preferred_orientations=("landscape", "square"),
        frame_style="minimal",
    ),
    "badge_sticker": LayoutRequirements(
        needs_cutout=False,
        min_subject_size=0.10,
        photo_optional=False,
        preferred_orientations=("portrait", "square"),
        frame_style="rounded",
    ),
}


def is_layout_compatible_with_profile(
    layout_family: LayoutFamily,
    profile: PhotoProfile | None,
) -> tuple[bool, str | None]:
    """Validate layout_family against PhotoProfile constraints."""
    if profile is None:
        return True, None
    req = LAYOUT_REQUIREMENTS[layout_family]
    if req.needs_cutout and not profile.cutout_available:
        return False, f"Layout '{layout_family}' requires a cutout, which is unavailable."
    if not req.photo_optional and profile.subject_size_pct < req.min_subject_size:
        return False, f"Subject size ({profile.subject_size_pct:.2f}) is too small for '{layout_family}'."
    # Tall portrait subjects shouldn't be forced into wide landscape-only hero strips if split works better
    if (
        profile.orientation == "portrait"
        and layout_family == "diagonal_split"
        and profile.subject_bbox.h > 0.75
        and profile.subject_bbox.w < 0.45
    ):
        return False, "Very tall portrait subject would be cramped in diagonal_split."
    return True, None


def build_template_from_recipe(
    recipe: RecipeSpec,
    aspect: AspectRatio = "1:1",
) -> TemplateSpec:
    """Build a deterministic non-overlapping TemplateSpec for any of the 9 layout families."""
    rng = random.Random(recipe.seed)
    align: Alignment = recipe.alignment
    family: LayoutFamily = recipe.layout_family

    # Subtle deterministic jitter (<= 0.008) so consecutive renders feel organic without causing collisions
    jy = rng.uniform(-0.004, 0.004)
    jx = rng.uniform(-0.004, 0.004)

    logo_zone = ZoneSpec(
        name="logo",
        kind="logo",
        x=0.055,
        y=0.035,
        width=0.36,
        height=0.070,
        align="left",
        valign="center",
        overlaps_photo=False,
    )
    badge_zone = ZoneSpec(
        name="badge",
        kind="badge",
        x=0.60,
        y=0.035,
        width=0.345,
        height=0.065,
        max_chars=24,
        allowed_sizes=["small", "medium"],
        align=align,
        valign="center",
        color_role="on_secondary",
        background_role="secondary",
        overlaps_photo=False,
    )
    footer_zone = ZoneSpec(
        name="footer",
        kind="text",
        x=0.0,
        y=0.885,
        width=1.0,
        height=0.115,
        max_chars=80,
        allowed_sizes=["small", "medium"],
        align=align,
        valign="center",
        color_role="on_primary",
        overlaps_photo=False,
    )

    zones: dict[str, ZoneSpec] = {
        "logo": logo_zone,
        "badge": badge_zone,
        "footer": footer_zone,
    }

    if family == "full_bleed_bottom":
        zones["logo"] = logo_zone.model_copy(update={"overlaps_photo": True})
        zones["badge"] = badge_zone.model_copy(update={"overlaps_photo": True})
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.0,
            y=0.0,
            width=1.0,
            height=0.885,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.055,
            y=0.610 + jy,
            width=0.89,
            height=0.135,
            max_chars=52,
            allowed_sizes=["medium", "large", "xlarge"],
            align=align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=True,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.055,
            y=0.765 + jy,
            width=0.89,
            height=0.085,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align=align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=True,
        )
    elif family == "split_left":
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.055,
            y=0.145,
            width=0.435,
            height=0.690,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.525,
            y=0.180 + jy,
            width=0.420,
            height=0.300,
            max_chars=48,
            allowed_sizes=["medium", "large", "xlarge"],
            align="left" if align == "right" else align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.525,
            y=0.520 + jy,
            width=0.420,
            height=0.220,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align="left" if align == "right" else align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )
    elif family == "split_right":
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.510,
            y=0.145,
            width=0.435,
            height=0.690,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.055,
            y=0.180 + jy,
            width=0.420,
            height=0.300,
            max_chars=48,
            allowed_sizes=["medium", "large", "xlarge"],
            align="left" if align == "center" else align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.055,
            y=0.520 + jy,
            width=0.420,
            height=0.220,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align="left" if align == "center" else align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )
    elif family == "diagonal_split":
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.08 + jx,
            y=0.145,
            width=0.84,
            height=0.375,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.055,
            y=0.620,
            width=0.89,
            height=0.130,
            max_chars=52,
            allowed_sizes=["medium", "large", "xlarge"],
            align=align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.055,
            y=0.785,
            width=0.89,
            height=0.068,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align=align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )
    elif family == "polaroid_card":
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.14 + jx,
            y=0.145,
            width=0.72,
            height=0.405,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.055,
            y=0.610,
            width=0.89,
            height=0.140,
            max_chars=52,
            allowed_sizes=["medium", "large", "xlarge"],
            align=align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.055,
            y=0.785,
            width=0.89,
            height=0.068,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align=align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )
    elif family == "big_type_poster":
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.62,
            y=0.145,
            width=0.325,
            height=0.325 if aspect == "1:1" else 0.285,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.055,
            y=0.160,
            width=0.530,
            height=0.410,
            max_chars=54,
            allowed_sizes=["large", "xlarge"],
            align="left",
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.055,
            y=0.615,
            width=0.89,
            height=0.200,
            max_chars=96,
            allowed_sizes=["small", "medium"],
            align="left",
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )
    elif family == "minimal_editorial":
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.10,
            y=0.145,
            width=0.80,
            height=0.395,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.08,
            y=0.595,
            width=0.84,
            height=0.145,
            max_chars=52,
            allowed_sizes=["medium", "large", "xlarge"],
            align=align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.08,
            y=0.775,
            width=0.84,
            height=0.075,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align=align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )
    elif family == "badge_sticker":
        zones["price"] = ZoneSpec(
            name="price",
            kind="badge",
            x=0.055,
            y=0.150,
            width=0.350,
            height=0.350,
            max_chars=18,
            allowed_sizes=["medium", "large", "xlarge"],
            align="center",
            valign="center",
            color_role="on_secondary",
            background_role="secondary",
            overlaps_photo=False,
        )
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.440,
            y=0.145,
            width=0.505,
            height=0.420,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.055,
            y=0.610,
            width=0.89,
            height=0.140,
            max_chars=48,
            allowed_sizes=["medium", "large", "xlarge"],
            align=align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.055,
            y=0.785,
            width=0.89,
            height=0.068,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align=align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )
    else:  # centered_hero
        zones["photo_main"] = ZoneSpec(
            name="photo_main",
            kind="photo",
            x=0.10 + jx,
            y=0.145,
            width=0.80,
            height=0.390,
        )
        zones["headline"] = ZoneSpec(
            name="headline",
            kind="text",
            x=0.055,
            y=0.595,
            width=0.89,
            height=0.145,
            max_chars=52,
            allowed_sizes=["medium", "large", "xlarge"],
            align=align,
            valign="center",
            color_role="on_primary",
            overlaps_photo=False,
        )
        zones["subtext"] = ZoneSpec(
            name="subtext",
            kind="text",
            x=0.055,
            y=0.775,
            width=0.89,
            height=0.075,
            max_chars=80,
            allowed_sizes=["small", "medium"],
            align=align,
            valign="top",
            color_role="on_primary",
            overlaps_photo=False,
        )

    return TemplateSpec(
        slug=family,
        name=family.replace("_", " ").title(),
        description=f"Recipe layout: {family}",
        background_role="primary",
        zones=zones,
    )
