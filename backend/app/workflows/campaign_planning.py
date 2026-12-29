from ..database.supabase_client import require
from ..intelligence.scheduling_optimizer import schedule
from ..schemas import Plan


async def plan_campaign(writer, data, ctx, result):
    count = data["count"]
    times = schedule(data["slots"], count) if data["slots"] else []
    plan = await writer.ask(
        f"Plan exactly {count} distinct posts with a strategy, caption and visual brief "
        "for each. These are proposals for later review.", ctx, Plan,
    )
    require(len(plan.posts) == count, "Generated wrong number of posts.")
    result.update(plan.model_dump(), suggested_times=times)
