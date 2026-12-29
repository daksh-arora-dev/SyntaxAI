from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from ..integrations.instagram_webhooks import receive
from ..security.webhook_verification import verify

router = APIRouter(prefix="/webhooks/instagram", tags=["instagram"])
router.add_api_route("", verify, methods=["GET"], response_class=PlainTextResponse)
router.add_api_route("", receive, methods=["POST"])
