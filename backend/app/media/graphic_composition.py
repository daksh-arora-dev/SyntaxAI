import base64
import html
from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from ..config import settings
from ..database.supabase_client import require


def clean_image(content):
    try:
        with Image.open(BytesIO(content), formats=["JPEG", "PNG"]) as source:
            require(source.width * source.height <= 25_000_000, "Image too large.", 413)
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((4096, 4096))
            rgb = Image.new("RGB", image.size, "white")
            rgb.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            rgb.save(output, "JPEG", quality=94)
            return output.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(422, "Expected a valid PNG or JPEG.") from exc


async def poster(headline, background):
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=settings.browser_executable or None)
        try:
            page = await browser.new_page(viewport={"width": 1080, "height": 1080})
            image = base64.b64encode(background).decode()
            size = max(32, min(110, int(850 / max(1, len(headline)) ** 0.5)))
            await page.set_content(f"""
                <style>body {{ margin:0; padding:74px; display:flex; align-items:end;
                  font:bold {size}px/1.08 sans-serif; color:white; overflow-wrap:anywhere;
                  background:linear-gradient(transparent,#000c),url(data:image/jpeg;base64,{image})
                  center/cover; }}</style><body>{html.escape(headline)}</body>""")
            require(await page.evaluate("document.body.scrollHeight <= 1080"), "Shorten headline.")
            return await page.screenshot()
        finally:
            await browser.close()
