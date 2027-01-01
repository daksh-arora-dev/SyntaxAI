from ..database.supabase_client import now
from ..intelligence.knowledge_retrieval import search


async def context(db, brand, prompt, reference, task="post", campaign_id=None, profile=None):
    matches = await search(db, prompt, task, campaign_id, reference, profile=profile)
    return {"current_facts_and_rules": brand, **matches, "today": now().date().isoformat()}
