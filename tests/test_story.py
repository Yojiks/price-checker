import pytest

from app.config import StoryConfig
from app.story import render_stories


def test_render_stories_outputs_three_1080x1920_pngs(tmp_path):
    pil = pytest.importorskip("PIL")
    from PIL import Image

    backgrounds = tmp_path / "backgrounds"
    output = tmp_path / "stories"
    backgrounds.mkdir()
    for index, color in enumerate([(30, 40, 50), (45, 50, 42), (46, 38, 50)], start=1):
        Image.new("RGB", (1200, 2000), color).save(backgrounds / f"bg_{index}.png")

    config = StoryConfig(
        blur=1,
        dim=0.25,
        overlay_opacity=180,
        font_size=38,
        title_font_size=52,
        padding=80,
        font_path=None,
        price_color=(244, 210, 138, 255),
        auto_post_enabled=False,
        auto_post_period_hours=24,
        auto_post_privacy="contacts",
        auto_post_caption="",
        auto_post_noforwards=True,
        auto_post_count=1,
        auto_post_order="random",
        auto_post_delay_seconds=20,
    )
    text = "Любая техника в наличии\n* Pro 256 ГБ — 115 500 ₽\n🎮 PS5 — 51 500 ₽\nДля заказа в ЛС: @svyat_001"

    paths = render_stories(text, backgrounds, output, config)

    assert len(paths) == 3
    for path in paths:
        assert path.exists()
        with Image.open(path) as image:
            assert image.size == (1080, 1920)
