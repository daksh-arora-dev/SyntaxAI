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


async def studio_image(db, saved, background, orientation):
    """Compose a saved design with private images in a network-disabled browser."""
    from playwright.async_api import async_playwright
    from ..database.file_storage import checked_path
    from ..database.supabase_client import service_request
    from ..workflows.design_generation import Design

    design = Design.model_validate(saved)
    width, height = (1080, 1920) if orientation == "portrait" else (1920, 1080)
    async def uri(key):
        row = await db.one("marketing_assets", key, select="mime,path")
        require(row["mime"] in ("image/png", "image/jpeg"), "Choose a PNG or JPEG.")
        path = checked_path(db, key, row["path"])
        body = await service_request("GET", "/storage/v1/object/authenticated/marketing-assets/" + path)
        return "data:" + row["mime"] + ";base64," + base64.b64encode(body.content).decode()

    def position(key, default_y):
        p = design.positions.get(key)
        x, y = (p.x, p.y) if p else (.5, default_y)
        return f"left:{100*x}%;top:{100*y}%;transform:translate(-50%,-50%);"

    photo = f"url({await uri(background)}) center/cover" if background else ""
    parts = [f"""<!doctype html><style>
        body {{margin:0;background:{design.background} {photo};color:{design.ink};font-family:sans-serif}}
        body:before {{content:'';position:absolute;inset:0;background:rgba(0,0,0,{design.shade/100})}}
        .element {{position:absolute;max-width:84%;overflow-wrap:anywhere;white-space:pre-wrap}}
        .copy {{width:84%;text-align:{design.align}}}
        </style>"""]
    if design.logo:
        parts.append(f'<img class="element" style="{position("logo", .14)}max-height:14%;max-width:24%" '
                     f'src="{await uri(design.logo)}">')
    for key, top, size in (("headline", .37, 88), ("detail", .61, 42), ("cta", .84, 38)):
        text = getattr(design, key)
        if not text:
            continue
        style = position(key, top) + f"font-size:{size*design.size/100}px;"
        if key == "cta":
            style += f"background:{design.accent};padding:20px 38px;color:#111;font-weight:bold;"
        elif key == "headline":
            style += "font-weight:bold;"
        parts.append(f'<div class="element {"copy" if key != "cta" else ""}" style="{style}">{html.escape(text)}</div>')
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=settings.browser_executable or None)
        try:
            page = await browser.new_page(viewport={"width": width, "height": height}, offline=True)
            await page.set_content("".join(parts))
            fits = await page.evaluate("""Array.from(document.querySelectorAll('.element')).every(e => {
              const r = e.getBoundingClientRect();
              return r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;
            })""")
            require(fits, "Text or logo falls outside the frame. Move or resize the selection.")
            return await page.screenshot(type="jpeg", quality=95)
        finally:
            await browser.close()


async def poster(headline, background, orientation=None):
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=settings.browser_executable or None)
        try:
            width, height = {"portrait": (1080, 1920), "landscape": (1920, 1080)}.get(orientation, (1080, 1080))
            page = await browser.new_page(viewport={"width": width, "height": height})
            image = base64.b64encode(background).decode()
            size = max(32, min(110, int(850 / max(1, len(headline)) ** 0.5)))
            await page.set_content(f"""
                <style>body {{ margin:0; padding:74px; display:flex; align-items:end;
                  font:bold {size}px/1.08 sans-serif; color:white; overflow-wrap:anywhere;
                  background:linear-gradient(transparent,#000c),url(data:image/jpeg;base64,{image})
                  center/cover; }}</style><body>{html.escape(headline)}</body>""")
            require(await page.evaluate("document.body.scrollHeight <= window.innerHeight"), "Shorten headline.")
            return await page.screenshot()
        finally:
            await browser.close()
