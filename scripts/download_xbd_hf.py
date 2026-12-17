"""
Download xBD Train Split from Hugging Face
------------------------------------------
Streams `kshitijrajsharma/xview2-xbd` (split="train", 2,799 pairs) and writes:
  - data/raw/train/images/{scene_id}_pre_disaster.png
  - data/raw/train/images/{scene_id}_post_disaster.png
  - data/raw/train/masks/{scene_id}_pre_mask.png
  - data/raw/train/masks/{scene_id}_post_mask.png

Using streaming=True avoids duplicating the 8.5 GB HuggingFace Arrow cache on disk.
"""

import os
from pathlib import Path
from datasets import load_dataset

IMAGES_DIR = Path("data/raw/train/images")
MASKS_DIR = Path("data/raw/train/masks")


def main() -> None:
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    MASKS_DIR.mkdir(parents=True, exist_ok=True)

    print("Streaming kshitijrajsharma/xview2-xbd (split='train', 2,799 pairs)...")
    ds = load_dataset("kshitijrajsharma/xview2-xbd", split="train", streaming=True)

    saved = 0
    skipped = 0
    for idx, row in enumerate(ds, start=1):
        raw_name = row["image_name"]
        scene_id = os.path.basename(raw_name)

        pre_path = IMAGES_DIR / f"{scene_id}_pre_disaster.png"
        post_path = IMAGES_DIR / f"{scene_id}_post_disaster.png"
        pre_mask_path = MASKS_DIR / f"{scene_id}_pre_mask.png"
        post_mask_path = MASKS_DIR / f"{scene_id}_post_mask.png"

        if pre_path.exists() and post_path.exists() and post_mask_path.exists():
            skipped += 1
        else:
            row["t1_image"].save(pre_path, format="PNG")
            row["t2_image"].save(post_path, format="PNG")
            row["t1_mask"].save(pre_mask_path, format="PNG")
            row["t2_mask"].save(post_mask_path, format="PNG")
            saved += 1

        if idx % 100 == 0:
            print(f"[{idx}/2799] saved={saved}, skipped={skipped} (latest: {scene_id})", flush=True)

    print(f"Done! Total processed={saved + skipped}, newly saved={saved}, skipped={skipped}")


if __name__ == "__main__":
    main()
