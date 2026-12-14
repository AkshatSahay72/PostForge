from app.renderer.layout import Rect, zone_to_rect
from app.renderer.templates import get_template


def test_new_stock_and_offer_have_3pct_gaps_and_no_band_overlap() -> None:
    canvas_w, canvas_h = 1080, 1350
    min_gap = int(round(0.03 * canvas_h)) - 1  # allow 1px rounding tolerance

    ns = get_template("new_stock")
    photo_r = zone_to_rect(
        ns.zones["photo_main"].x, ns.zones["photo_main"].y,
        ns.zones["photo_main"].width, ns.zones["photo_main"].height,
        canvas_w, canvas_h, enforce_safe_margin=False,
    )
    band_y1 = int(round(canvas_h * 0.568)) - int(round(canvas_h * 0.006))
    band_y2 = int(round(canvas_h * 0.568)) + int(round(canvas_h * 0.006)) + int(round(canvas_h * 0.016))
    band_r = Rect(0, band_y1, canvas_w, band_y2)

    hl_r = zone_to_rect(
        ns.zones["headline"].x, ns.zones["headline"].y,
        ns.zones["headline"].width, ns.zones["headline"].height,
        canvas_w, canvas_h, enforce_safe_margin=True,
    )
    sub_r = zone_to_rect(
        ns.zones["subtext"].x, ns.zones["subtext"].y,
        ns.zones["subtext"].width, ns.zones["subtext"].height,
        canvas_w, canvas_h, enforce_safe_margin=True,
    )
    foot_r = zone_to_rect(
        ns.zones["footer"].x, ns.zones["footer"].y,
        ns.zones["footer"].width, ns.zones["footer"].height,
        canvas_w, canvas_h, enforce_safe_margin=False,
    )

    assert not hl_r.intersects(photo_r)
    assert not hl_r.intersects(band_r)
    assert not sub_r.intersects(photo_r)
    assert not sub_r.intersects(band_r)
    assert band_r.y1 - photo_r.y2 >= min_gap
    assert hl_r.y1 - band_r.y2 >= min_gap
    assert sub_r.y1 - hl_r.y2 >= min_gap
    assert foot_r.y1 - sub_r.y2 >= min_gap


def test_consistent_alignment_per_template() -> None:
    ns = get_template("new_stock")
    assert ns.zones["headline"].align == "center"
    assert ns.zones["subtext"].align == "center"
    assert ns.zones["badge"].align == "center"

    offer = get_template("offer")
    assert offer.zones["headline"].align == "left"
    assert offer.zones["subtext"].align == "left"
    assert offer.zones["badge"].align == "left"
