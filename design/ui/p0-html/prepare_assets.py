import csv
import json
import shutil
from pathlib import Path

from PIL import Image


root = Path(__file__).resolve().parent
project = root.parents[2]
brand_source = root.parent / "assets/brand/senly/senly-pixel-wordmark.png"
shutil.copy2(brand_source, root / "assets/master/brand-logo.png")
shutil.copy2(root.parent / "assets/reference/overview-reference.png", root / "assets/reference.png")
library = project / ".ui-work/browser/node_modules/lucide-static"
icons = "panel-left search bell circle-help house panels-top-left messages-square monitor layout-grid list-todo chart-no-axes-combined package code-xml box book-open coins users zap layers database workflow inbox file-text plus arrow-up paperclip bookmark bookmark-check scan shield-check settings-2 sliders-horizontal shopping-bag clock upload lock-keyhole x mic volume-2".split()
for name in icons:
    shutil.copy2(library / "icons" / f"{name}.svg", root / "assets/icons" / f"{name}.svg")
shutil.copy2(library / "LICENSE", root / "assets/icons/LICENSE")
assets = []
for name, target in [("ip-welcome", (216, 216)), ("brand-logo", (368, 124))]:
    master = root / "assets/master" / f"{name}.png"
    with Image.open(master) as picture:
        assert picture.mode == "RGBA" and picture.getextrema()[3][0] == 0
        width, height = picture.size
        assets.append({"asset_id": name + "-master", "file_path": f"assets/master/{name}.png", "usage": "Senly 品牌标识" if name == "brand-logo" else "角色源图", "width": width, "height": height, "format": "PNG", "transparency": "true", "source": "用户提供：design/ui/assets/brand/senly/senly-pixel-wordmark.png" if name == "brand-logo" else "image_gen", "license_or_restriction": "用户授权本项目使用"})
        for scale in (1, 2):
            image = picture.copy()
            image.thumbnail((target[0] * scale / 2, target[1] * scale / 2), Image.Resampling.LANCZOS)
            destination = root / "assets" / f"{scale}x"
            destination.mkdir(exist_ok=True)
            image.save(destination / f"{name}.png")
            assets.append({"asset_id": f"{name}-{scale}x", "file_path": f"assets/{scale}x/{name}.png", "usage": "网页图像导出", "width": image.width, "height": image.height, "format": "PNG", "transparency": "true", "source": name + "-master", "license_or_restriction": "同一源图按比例导出"})
    shutil.copy2(root / "assets/2x" / f"{name}.png", root / "assets" / f"{name}.png")
    assets.append({**assets[-1], "asset_id": name, "file_path": f"assets/{name}.png", "usage": "HTML实际引用"})
for name in icons:
    assets.append({"asset_id": f"icon-{name}", "file_path": f"assets/icons/{name}.svg", "usage": "功能图标", "width": 24, "height": 24, "format": "SVG", "transparency": "true", "source": "lucide-static 1.69.0", "license_or_restriction": "ISC；LICENSE随附"})
def write_csv(name, rows):
    with (root / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
write_csv("asset-manifest.csv", assets)
with (root.parent / "page-specs.csv").open(encoding="utf-8", newline="") as stream:
    screens = list(csv.DictReader(stream))
write_csv("image-generation-manifest.csv", [{"asset_id": "ip-welcome-master", "generation_tool": "image_gen", "prompt_summary": "依据用户参考图提取同一精灵角色半身欢迎姿态，透明背景", "source_image_path": "assets/reference.png", "output_file_path": "assets/master/ip-welcome.png"}])
print(json.dumps({"pages": len(screens), "assets": len(assets), "icons": len(icons), "generated_masters": 1, "provided_brand_masters": 1}))
