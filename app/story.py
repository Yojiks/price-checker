from __future__ import annotations

import math
from pathlib import Path

from app.config import StoryConfig


STORY_SIZE = (1080, 1920)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
EMOJI_CHARS = set("🔥📱💻🎧💪🎮⌚⚡🚚〽️")


def render_stories(price_text: str, backgrounds_dir: Path, output_dir: Path, config: StoryConfig) -> list[Path]:
    try:
        from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
    except ImportError as exc:  # pragma: no cover - depends on runtime environment
        raise RuntimeError("Pillow is required to render stories") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    backgrounds_dir.mkdir(parents=True, exist_ok=True)
    background_paths = _find_backgrounds(backgrounds_dir)

    story_paths: list[Path] = []
    for index in range(3):
        if index < len(background_paths):
            image = Image.open(background_paths[index]).convert("RGB")
        else:
            image = _generated_background(index, Image)

        image = _cover_resize(image, STORY_SIZE, Image)
        image = image.filter(ImageFilter.GaussianBlur(radius=config.blur))
        image = ImageEnhance.Brightness(image).enhance(max(0.05, 1.0 - config.dim))

        canvas = image.convert("RGBA")
        overlay = Image.new("RGBA", STORY_SIZE, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        padding = config.padding
        box = (padding, 126, STORY_SIZE[0] - padding, STORY_SIZE[1] - 126)
        draw.rounded_rectangle(box, radius=38, fill=(12, 14, 18, min(230, config.overlay_opacity + 18)))

        text_draw = ImageDraw.Draw(overlay)
        content_box = (box[0] + 56, box[1] + 62, box[2] - 56, box[3] - 62)
        _draw_full_price_template(overlay, text_draw, price_text, content_box, config, Image, ImageFont)

        canvas = Image.alpha_composite(canvas, overlay).convert("RGB")
        output_path = output_dir / f"story_{index + 1}.png"
        canvas.save(output_path, format="PNG", optimize=True)
        story_paths.append(output_path)
    return story_paths


def _find_backgrounds(backgrounds_dir: Path) -> list[Path]:
    if not backgrounds_dir.exists():
        return []
    return sorted(path for path in backgrounds_dir.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES)


def _cover_resize(image, size: tuple[int, int], Image):
    target_width, target_height = size
    source_width, source_height = image.size
    scale = max(target_width / source_width, target_height / source_height)
    resized_size = (math.ceil(source_width * scale), math.ceil(source_height * scale))
    resized = image.resize(resized_size, Image.Resampling.LANCZOS)
    left = (resized.width - target_width) // 2
    top = (resized.height - target_height) // 2
    return resized.crop((left, top, left + target_width, top + target_height))


def _generated_background(index: int, Image):
    palettes = [
        ((17, 20, 24), (62, 78, 89), (180, 155, 112)),
        ((16, 23, 28), (44, 83, 92), (201, 214, 202)),
        ((19, 18, 22), (82, 63, 78), (210, 190, 150)),
    ]
    top, bottom, accent = palettes[index % len(palettes)]
    image = Image.new("RGB", STORY_SIZE, top)
    pixels = image.load()
    for y in range(STORY_SIZE[1]):
        t = y / STORY_SIZE[1]
        row = tuple(int(top[channel] * (1 - t) + bottom[channel] * t) for channel in range(3))
        for x in range(STORY_SIZE[0]):
            pixels[x, y] = row

    from PIL import ImageDraw

    draw = ImageDraw.Draw(image, "RGBA")
    draw.ellipse((-220, 980, 520, 1720), fill=(*accent, 42))
    draw.ellipse((660, -160, 1280, 520), fill=(*accent, 34))
    draw.rectangle((0, 0, STORY_SIZE[0], STORY_SIZE[1]), outline=(255, 255, 255, 18), width=10)
    return image


def _load_font(font_path: Path | None, size: int, ImageFont, bold: bool = False):
    candidates: list[Path] = []
    if font_path:
        candidates.append(font_path)
    if bold:
        candidates.extend(
            [
                Path("C:/Windows/Fonts/arialbd.ttf"),
                Path("C:/Windows/Fonts/segoeuib.ttf"),
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
            ]
        )
    candidates.extend(
        [
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("C:/Windows/Fonts/segoeui.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        ]
    )
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default()


def _draw_centered(draw, text: str, font, fill: tuple[int, int, int, int], y: int, width: int) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    x = (width - (bbox[2] - bbox[0])) // 2
    draw.text((x, y), text, font=font, fill=fill)


def _draw_full_price_template(image, draw, text: str, box: tuple[int, int, int, int], config: StoryConfig, Image, ImageFont) -> None:
    lines = text.strip().splitlines()
    max_width = box[2] - box[0]
    max_height = box[3] - box[1]
    emoji_font = _load_emoji_font(ImageFont)
    base_size = _fit_block_font_size(
        draw,
        lines,
        config.font_path,
        ImageFont,
        emoji_font,
        max_width=max_width,
        max_height=max_height,
        start_size=max(46, config.font_size),
        min_size=34,
    )

    regular_font = _load_font(config.font_path, base_size, ImageFont)
    bold_font = _load_font(config.font_path, base_size, ImageFont, bold=True)
    line_height = int(base_size * 1.22)
    blank_height = int(base_size * 0.58)
    total_height = sum(blank_height if not line.strip() else line_height for line in lines)
    y = box[1] + max(0, (max_height - total_height) // 2)

    for line in lines:
        if not line.strip():
            y += blank_height
            continue

        is_price_line = "—" in line and "₽" in line
        is_section_line = line.strip().startswith(("📱", "💻", "🎧", "💪", "🎮", "⌚"))
        font = bold_font if is_section_line else regular_font
        fill = (255, 255, 255, 240)
        if line.strip().startswith(("⚡", "🚚", "Для заказа")):
            fill = (230, 236, 242, 225)

        line_font = _fit_line_font(draw, line, font, config.font_path, ImageFont, emoji_font, max_width, min_size=30)
        if is_price_line:
            _draw_price_line_with_accent(
                image,
                draw,
                (box[0], y),
                line,
                line_font,
                fill,
                config.price_color,
                emoji_font,
                Image,
            )
        else:
            _draw_text_with_emoji(image, draw, (box[0], y), line, line_font, fill, emoji_font, Image)
        y += line_height


def _fit_block_font_size(
    draw,
    lines: list[str],
    font_path: Path | None,
    ImageFont,
    emoji_font,
    max_width: int,
    max_height: int,
    start_size: int,
    min_size: int,
) -> int:
    for size in range(start_size, min_size - 1, -1):
        font = _load_font(font_path, size, ImageFont)
        line_height = int(size * 1.22)
        blank_height = int(size * 0.58)
        total_height = sum(blank_height if not line.strip() else line_height for line in lines)
        if total_height > max_height:
            continue
        long_lines_fit = all(
            _line_can_fit(draw, line, font_path, ImageFont, emoji_font, max_width, size, min_size=30)
            for line in lines
            if line.strip()
        )
        if long_lines_fit:
            return size
    return min_size


def _line_can_fit(draw, text: str, font_path: Path | None, ImageFont, emoji_font, max_width: int, size: int, min_size: int) -> bool:
    for candidate_size in range(size, min_size - 1, -2):
        font = _load_font(font_path, candidate_size, ImageFont)
        if _line_width(draw, text, font, emoji_font) <= max_width:
            return True
    return False


def _fit_line_font(draw, text: str, font, font_path: Path | None, ImageFont, emoji_font, max_width: int, min_size: int):
    current_size = font.size if hasattr(font, "size") else min_size
    bold = "—" not in text and text.strip().startswith(("📱", "💻", "🎧", "💪", "🎮", "⌚"))
    for candidate_size in range(current_size, min_size - 1, -2):
        candidate_font = _load_font(font_path, candidate_size, ImageFont, bold=bold)
        if _line_width(draw, text, candidate_font, emoji_font) <= max_width:
            return candidate_font
    return _load_font(font_path, min_size, ImageFont, bold=bold)


def _draw_price_line_with_accent(
    image,
    draw,
    position: tuple[int, int],
    text: str,
    font,
    label_fill,
    price_fill,
    emoji_font,
    Image,
) -> None:
    prefix, price = _split_price_line(text)
    x, y = position
    _draw_text_with_emoji(image, draw, (x, y), prefix, font, label_fill, emoji_font, Image)
    x += _line_width(draw, prefix, font, emoji_font)
    _draw_text_with_emoji(image, draw, (x, y), price, font, price_fill, emoji_font, Image)


def _split_price_line(text: str) -> tuple[str, str]:
    label, price = text.rsplit("—", 1)
    return f"{label}— ", price.strip()


def _line_width(draw, text: str, font, emoji_font) -> int:
    width = 0
    run = ""
    emoji_size = _emoji_size_for_font(font)
    for token in _iter_text_tokens(text):
        if _is_emoji_token(token):
            if run:
                bbox = draw.textbbox((0, 0), run, font=font)
                width += bbox[2] - bbox[0]
                run = ""
            width += emoji_size if emoji_font else draw.textbbox((0, 0), token, font=font)[2]
        else:
            run += token
    if run:
        bbox = draw.textbbox((0, 0), run, font=font)
        width += bbox[2] - bbox[0]
    return width


def _draw_text_with_emoji(image, draw, position: tuple[int, int], text: str, font, fill, emoji_font, Image) -> None:
    x, y = position
    run = ""
    emoji_size = _emoji_size_for_font(font)
    line_height = int((font.size if hasattr(font, "size") else emoji_size) * 1.22)
    for token in _iter_text_tokens(text):
        if _is_emoji_token(token):
            if run:
                draw.text((x, y), run, font=font, fill=fill)
                bbox = draw.textbbox((0, 0), run, font=font)
                x += bbox[2] - bbox[0]
                run = ""
            if emoji_font:
                emoji_image = _render_emoji(token, emoji_font, emoji_size, Image)
                if emoji_image:
                    image.alpha_composite(emoji_image, (int(x), int(y + (line_height - emoji_image.height) / 2)))
                    x += emoji_image.width
                    continue
            draw.text((x, y), token, font=font, fill=fill)
            bbox = draw.textbbox((0, 0), token, font=font)
            x += bbox[2] - bbox[0]
        else:
            run += token
    if run:
        draw.text((x, y), run, font=font, fill=fill)


def _render_emoji(token: str, emoji_font, target_size: int, Image):
    from PIL import ImageDraw

    temp = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    temp_draw = ImageDraw.Draw(temp)
    temp_draw.text((0, 0), token, font=emoji_font, embedded_color=True)
    bbox = temp.getbbox()
    if not bbox:
        return None
    cropped = temp.crop(bbox)
    scale = target_size / max(cropped.width, cropped.height)
    resized_size = (max(1, int(cropped.width * scale)), max(1, int(cropped.height * scale)))
    return cropped.resize(resized_size, Image.Resampling.LANCZOS)


def _iter_text_tokens(text: str):
    index = 0
    while index < len(text):
        token = text[index]
        index += 1
        if index < len(text) and text[index] == "\ufe0f":
            token += text[index]
            index += 1
        yield token


def _is_emoji_token(token: str) -> bool:
    return any(
        char in EMOJI_CHARS or 0x1F300 <= ord(char) <= 0x1FAFF
        for char in token
        if char != "\ufe0f"
    )


def _emoji_size_for_font(font) -> int:
    size = font.size if hasattr(font, "size") else 42
    return max(24, int(size * 1.02))


def _load_emoji_font(ImageFont):
    for candidate in [
        Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"),
        Path("C:/Windows/Fonts/seguiemj.ttf"),
    ]:
        if not candidate.exists():
            continue
        try:
            return ImageFont.truetype(str(candidate), size=109)
        except OSError:
            continue
    return None
