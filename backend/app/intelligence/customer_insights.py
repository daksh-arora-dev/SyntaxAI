from ..schemas import Analysis
from .performance_analysis import report


def topics(texts):
    if len(texts) < 2:
        return []
    from sklearn.feature_extraction.text import TfidfVectorizer
    vectorizer = TfidfVectorizer(stop_words="english", min_df=2, ngram_range=(1, 2))
    try:
        scores = vectorizer.fit_transform(texts).sum(axis=0).A1
    except ValueError:
        return []
    names = vectorizer.get_feature_names_out()
    return [str(names[i]) for i in scores.argsort()[::-1][:10]]


async def generate_insights(db, writer, ctx, result):
    ctx["evidence"] = await report(db)
    from .knowledge_retrieval import verified
    signals = await verified(db, "insights")
    ctx["topics"] = [row["topic"] for row in signals if row["category"] == "audience"]
    citations = {key: value for key, value in ctx.items() if key in
                 ("evidence", "briefing", "measurement", "owner_decision", "topics")}
    citations.update({row["id"]: row for row in ctx.get("decisions", [])})
    ctx["source_keys"] = list(citations)
    summary = await writer.ask(
        "Answer the owner question in the brief using only the supplied evidence, cite decision IDs "
        "and time windows where available. State what cannot be established. Recommend actions. "
        "Distinguish leads from sales "
        "and describe limitations of the sample. Each finding needs one or more exact source_keys. "
        "Keep recommendations in actions and use only supplied keys.", ctx, Analysis,
    )
    from ..database.supabase_client import require
    require(all(key in citations for f in summary.findings for key in f.sources),
            "Unknown evidence reference. Regenerate the analysis.")
    result.update(summary.model_dump(), summary="\n".join(f.text for f in summary.findings),
                  evidence=ctx["evidence"], topics=ctx["topics"], citations=citations)
