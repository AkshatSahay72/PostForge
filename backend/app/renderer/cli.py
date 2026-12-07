import argparse
import json
from pathlib import Path

from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, RenderConfig
from app.renderer.templates import get_template


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a PostForge post from a JSON config file.")
    parser.add_argument("--config", required=True, help="Path to RenderConfig JSON file")
    parser.add_argument("--photo", required=True, help="Path to product photo (JPEG/PNG)")
    parser.add_argument("--out", required=True, help="Output image path (.png or .jpg)")
    parser.add_argument("--brand", help="Optional path to BrandSpec JSON file")
    parser.add_argument("--logo", help="Optional path to shop logo image (PNG)")
    parser.add_argument("--quality", choices=["preview", "final"], default="final")
    parser.add_argument("--aspect", choices=["1:1", "4:5"], default="1:1")
    args = parser.parse_args()

    config_data = json.loads(Path(args.config).read_text(encoding="utf-8"))
    config = RenderConfig.model_validate(config_data)
    template = get_template(config.template_id)

    if args.brand:
        brand_data = json.loads(Path(args.brand).read_text(encoding="utf-8"))
        brand = BrandSpec.model_validate(brand_data)
    else:
        brand = BrandSpec(
            shop_name="Gill Cement & Steel Store",
            primary_color="#1E3A8A",
            secondary_color="#F59E0B",
            accent_color="#10B981",
            phone="98765-43210",
            address="GT Road, Khanna, Punjab",
        )

    photo_bytes = Path(args.photo).read_bytes()
    logo_bytes = Path(args.logo).read_bytes() if args.logo else None

    result = render(
        config=config,
        template=template,
        brand=brand,
        photo_bytes=photo_bytes,
        quality=args.quality,
        logo_bytes=logo_bytes,
        aspect=args.aspect,
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(result.image_bytes)

    print(f"Rendered {result.width}x{result.height} ({result.mime_type}) -> {out_path}")
    if result.warnings:
        print("Warnings:")
        for w in result.warnings:
            print(f"  - [{w.code}] ({w.zone}): {w.message}")


if __name__ == "__main__":
    main()
