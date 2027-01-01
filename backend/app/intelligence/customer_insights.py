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
    summary = await writer.ask(
        "Answer the owner question in the brief using only the supplied evidence, cite decision IDs "
        "and time windows where available. State what cannot be established. Recommend actions. "
        "Distinguish leads from sales "
        "and describe limitations of the sample.", ctx, Analysis,
    )
    result.update(summary.model_dump(), evidence=ctx["evidence"], topics=ctx["topics"])
