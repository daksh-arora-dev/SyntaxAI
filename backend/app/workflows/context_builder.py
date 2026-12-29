from ..database.supabase_client import now
from ..intelligence.knowledge_retrieval import retrieve_memory, visual_references


async def context(db, brand, prompt, reference):
    memory = await retrieve_memory(db, prompt)
    examples = await visual_references(db, reference)
    return {"current_facts_and_rules": brand, "memory": memory, "visual_references": examples,
            "today": now().date().isoformat()}
