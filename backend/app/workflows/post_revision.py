"""Revise the original editable object. A previous render is never a new approval."""
from copy import deepcopy

from ..database.supabase_client import now
from ..schemas import Concept, Copy
from .content_generation import process_media
from .design_generation import Design, generate, load_assets
from .policy import design_failure


class InvalidRevision(ValueError):
    """The generated output violated an editing constraint."""


def prior_project(prior):
    previous = prior.get("result") or {}
    concept = previous.get("concept") or prior["input"].get("planned_post")
    return deepcopy(previous.get("studio")), deepcopy(concept)


async def revise_project(db, writer, profile, data, prior, result, ctx, visual):
    studio, concept = prior_project(prior)
    previous = prior["result"]
    manual = data.get("manual_text")
    scene, slide = data.get("scene_index"), data.get("slide_index")
    if concept:
        concept["text"] = previous.get("text", concept["text"])
    if not studio and visual and (not concept or concept["format"] in ("image", "video", "reel")):
        source = concept or {}
        design = Design(kind=source.get("format", "image"), caption=previous["text"],
                        headline=source.get("headline", ""), cta=source.get("cta", ""),
                        scenes=source.get("scenes", []), photo=prior["input"].get("asset_id"),
                        logo=profile["data"].get("logo_id"))
        studio = {"current": 0, "versions": [dict(design=design.model_dump(mode="json"),
                  refs=[], parent=-1, label="Original", records=[])]}

    if studio:
        old = studio["versions"][studio["current"]]
        design = deepcopy(old["design"])
        refs = list(dict.fromkeys([*([data["revision_asset"]] if data.get("revision_asset") else []),
                                   *old.get("refs", []), *profile["data"]["creative_direction"]["references"]]))[:8]
        if manual:
            if scene is None:
                design["caption"] = manual
            else:
                design["scenes"][scene]["title"] = manual
            if data.get("revision_asset"):
                design["photo"] = data["revision_asset"]
            version = dict(design=design, refs=refs, records=[], label="Owner edit")
        else:
            assets = await load_assets(db, [design.get("photo"), design.get("logo"), *refs])
            request = dict(input=data, correction=result["correction"], scene_index=scene,
                           verified_correction=ctx.get("verified_correction"))
            instruction = data["feedback"] + "\nPreserve: " + data.get("preserve", "")
            if scene is not None:
                instruction += f"\nEdit only scene {scene + 1}. Return the full list in order."
            async for event in generate(db, profile, design, assets, refs, instruction, [], request,
                                        regenerate=visual and scene is None):
                if "version" in event:
                    version = event["version"]
            revised = version["design"]
            if scene is not None:
                if len(revised["scenes"]) != len(design["scenes"]):
                    raise InvalidRevision("Keep the original scene count.")
                design["scenes"][scene]["title"] = revised["scenes"][scene]["title"]
                version["design"] = design
            elif visual:
                # A visual rejection cannot silently rewrite copy, move objects or replace the shot list.
                for field in ("caption", "headline", "detail", "cta", "scenes", "positions", "logo"):
                    revised[field] = design[field]
                if revised == design:
                    raise InvalidRevision("Artwork was unchanged. Supply a new reference or manual edit.")
            version["label"] = data["feedback"][:72]
        version.update(parent=studio["current"], created_at=now().isoformat())
        studio["current"] = len(studio["versions"])
        studio["versions"].append(version)
        updated = version["design"]
        result.update(studio=studio, text=updated["caption"])
        if concept:
            concept.update(text=updated["caption"], scenes=updated["scenes"],
                           headline=updated["headline"], cta=updated["cta"])
            result["concept"] = concept
        return design_failure(profile["data"], updated)

    # Planned copy retains its format, timing, CTA, narration and all untargeted slides.
    if slide is not None or scene is not None:
        index = slide if slide is not None else scene
        field = "slides" if slide is not None else "scenes"
        if not manual:
            answer = await writer.ask("Rewrite only the selected slide text or scene title. "
                                      "Use the zero-based index and retain the meaning of other components.",
                                      {**ctx, "concept": concept, "field": field, "index": index}, Copy)
            manual = answer.text
        if slide is not None:
            concept["slides"][index] = manual
        else:
            concept["scenes"][index]["title"] = manual
    elif manual:
        concept["text"] = manual
    else:
        revised = await writer.ask("Apply the correction to this concept. Preserve unrelated elements, "
                                   "format, order and timing.", {**ctx, "concept": concept}, Concept)
        updated = revised.model_dump(exclude_unset=True)
        for field in ("slides", "scenes"):
            if len(updated.get(field, concept.get(field, []))) != len(concept.get(field, [])):
                raise InvalidRevision("Keep the original slide and scene counts.")
        concept.update(updated, format=concept["format"])
    result["concept"] = Concept.model_validate(concept).model_dump()
    result.update(text=concept["text"], visual_brief=concept.get("visual_brief", ""))


async def render_slides(db, data, prior, result):
    """Reuse unchanged slide images when the parent has a known ordered render."""
    slides = result["concept"]["slides"]
    previous = prior.get("result") or {}
    old_slides = (previous.get("concept") or {}).get("slides", [])
    existing = previous.get("slide_assets") or []
    background = previous.get("slide_background") or data.get("asset_id")
    if not existing and prior.get("id"):
        renders = await db.rows("marketing_jobs", kind="eq.image", status="eq.ready",
                                **{"input->>source_id": "eq." + prior["id"]},
                                select="input,result", order="created_at.desc", limit=1)
        if renders and renders[0]["input"].get("slides") == old_slides:
            existing = renders[0]["result"].get("asset_ids", [])
            background = renders[0]["input"].get("asset_id") or background
    background = data.get("revision_asset") or background
    if not background:
        return  # A copy-only concept can be rendered later once the owner selects a JPEG.
    changed = [i for i, text in enumerate(slides) if len(existing) != len(slides)
               or i >= len(old_slides) or old_slides[i] != text or i == data.get("slide_index")
               or (data.get("revision_asset") and data.get("slide_index") is None)]
    assets = list(existing) if len(existing) == len(slides) else [None] * len(slides)
    if changed:
        output = await process_media(db, "image", {"slides": [slides[i] for i in changed],
                                     "asset_id": background, "image_mode": "poster"})
        for i, asset in zip(changed, output["asset_ids"], strict=True):
            assets[i] = asset
    result.update(slide_assets=assets, slide_background=background)
