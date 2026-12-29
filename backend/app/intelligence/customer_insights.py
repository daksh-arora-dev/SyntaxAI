from ..schemas import Analysis
from .performance_analysis import report


def topics(texts):
    from sklearn.feature_extraction.text import TfidfVectorizer

    if len(texts) < 2:
        return []
    vectorizer = TfidfVectorizer(stop_words="english", min_df=2, ngram_range=(1, 2))
    try:
        scores = vectorizer.fit_transform(texts).sum(axis=0).A1
    except ValueError:
        return []
    names = vectorizer.get_feature_names_out()
    return [str(names[i]) for i in scores.argsort()[::-1][:10]]


async def generate_insights(db, writer, ctx, result):
    ctx["evidence"] = await report(db)
    replies = await db.rows("marketing_jobs", kind="eq.reply", version="eq.1",
                            status="neq.quarantined", select="input", limit=200,
                            order="created_at.desc")
    texts = list(dict.fromkeys(row["input"]["brief"] for row in replies if "brief" in row["input"]))
    ctx["topics"] = topics(texts)
    summary = await writer.ask(
        "Explain the evidence and recommend actions. Distinguish leads from sales "
        "and describe limitations of the sample.", ctx, Analysis,
    )
    result.update(summary.model_dump(), evidence=ctx["evidence"], topics=ctx["topics"])
