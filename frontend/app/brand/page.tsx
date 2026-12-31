"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Section } from "@/components/section";
import { Generator } from "@/components/generator";
import { AssetPicker, AssetPreview, Feedback, uploadImage } from "@/components/tools";
import { useAction, useBusiness, useData, localTime, type Asset, type Profile } from "@/lib/marketing";

function lines(value: FormDataEntryValue | null) {
  return String(value ?? "").split("\n").map(line => line.trim()).filter(Boolean);
}

function BrandForm() {
  const { api, owner } = useBusiness();
  const profile = useData<Profile>("/brand");
  const assets = useData<Asset[]>("/assets");
  const save = useAction();
  const upload = useAction();
  const form = useRef<HTMLFormElement>(null);
  const [suggest, setSuggest] = useState(false);
  const brand = profile.data?.data;
  return <div className="tool-columns">
    <div className="stack">
      <Feedback {...profile}/>
      {profile.data !== undefined && <form ref={form} className="panel stack" onSubmit={event => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        void save.run(async () => {
          const latest = await api<Profile>("/brand");
          if (latest?.revision !== profile.data?.revision) {
            throw new Error("The brand changed elsewhere. Copy your edits and reload before saving.");
          }
          const facts = lines(data.get("facts")).map(line => {
            const i = line.indexOf("=");
            if (i < 1 || !line.slice(i+1).trim()) throw new Error("Enter each fact as name = value.");
            return [line.slice(0,i).trim(), line.slice(i+1).trim()];
          });
          if (new Set(facts.map(([key]) => key)).size !== facts.length) throw new Error("Give each fact a different name.");
          const until = String(data.get("valid_until"));
          await api("/brand", "PUT", {
            ...brand, description: data.get("description"), audience: data.get("audience"),
            voice: data.get("voice"), goals: data.get("goals"), facts: Object.fromEntries(facts),
            rules: lines(data.get("rules")), banned_phrases: lines(data.get("banned_phrases")),
            logo_id: data.get("logo_id") || null, valid_until: until ? new Date(until).toISOString() : null,
          });
          profile.reload();
        }, "Brand profile saved.");
      }}>
        <h2>Brand profile</h2>
        <fieldset disabled={!owner || save.pending} className="stack">
          <label>What do you sell?<textarea required maxLength={4000} name="description" defaultValue={brand?.description}/></label>
          <label>Audience<input required maxLength={4000} name="audience" defaultValue={brand?.audience}/></label>
          <label>Brand voice<input required maxLength={4000} name="voice" defaultValue={brand?.voice}/></label>
          <label>Goals<textarea name="goals" defaultValue={brand?.goals}/></label>
          <AssetPicker label="Logo" name="logo_id" imagesOnly assets={assets.data} initial={brand?.logo_id}/>
          <label>Product facts · one name = value per line<textarea name="facts" defaultValue={Object.entries(brand?.facts ?? {}).map(([k,v]) => k + " = " + v).join("\n")}/></label>
          <label>Facts valid until (optional)<input type="datetime-local" name="valid_until" defaultValue={localTime(brand?.valid_until)}/></label>
          <label>Rules · one per line<textarea name="rules" defaultValue={brand?.rules.join("\n")}/></label>
          <label>Prohibited phrases · one per line<textarea name="banned_phrases" defaultValue={brand?.banned_phrases.join("\n")}/></label>
          {owner && <>
            {brand && <small>Saving changes requires pending drafts to be revalidated.</small>}
            <div className="actions"><button className="primary">Save profile</button>
              {brand && <Link href="/campaigns">Plan a campaign →</Link>}
            </div>
          </>}
        </fieldset>
        <Feedback {...save}/>
      </form>}
    </div>
    <div className="stack">
      <div className="panel stack">
        <h2>Media library</h2>
        {owner && <form className="stack" onSubmit={event => {
          event.preventDefault();
          const target = event.currentTarget;
          const file = new FormData(target).get("file") as File;
          void upload.run(async () => {
            await uploadImage(api, file, file.name);
            assets.reload();
            target.reset();
          }, "Image uploaded.");
        }}>
          <label>PNG or JPEG · up to 10 MB<input required name="file" type="file" accept="image/jpeg,image/png"/></label>
          <button disabled={upload.pending} className="secondary">Upload image</button>
          <Feedback {...upload}/>
        </form>}
        <Feedback {...assets}/>
        {assets.data?.map(asset => <div key={asset.id} className="subpanel stack">
          <p>{asset.label}</p><AssetPreview id={asset.id} video={asset.mime === "video/mp4"}
            documentFile={!/^(image|video)\//.test(asset.mime)}/>
        </div>)}
      </div>
      {owner && <>
        <button className="secondary" onClick={() => setSuggest(!suggest)}>{suggest ? "Hide suggestions" : "Generate brand profile"}</button>
        {suggest && <Generator kind="brand" onSelect={job => {
          if (!form.current || !job.result?.suggestion) return;
          if (!window.confirm("Replace the description, audience, voice and rules in this form?")) return;
          for (const [key, value] of Object.entries(job.result.suggestion)) {
            const field = form.current.elements.namedItem(key);
            if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement)
              field.value = Array.isArray(value) ? value.join("\n") : value;
          }
          form.current.scrollIntoView();
        }}/>}
      </>}
    </div>
  </div>;
}

export default function BrandPage() {
  return <Section slug="brand"><BrandForm/></Section>;
}
