from fastapi import APIRouter, Depends, Security

from src.dependencies.auth import get_guild_client
from src.dependencies.services import get_image_service
from src.models.auth import Scope, TokenPayload
from src.models.image import PresignIn, PresignOut
from src.services.image import ImageService

image_router = APIRouter(prefix="/images", tags=["Images"])

@image_router.post("/presign")
async def get_presigned_upload_url(
        body: PresignIn,
        _: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_WIKI_WRITE]),
        service: ImageService = Depends(get_image_service),
) -> PresignOut:
    return service.create_presigned_upload(body.filename, body.content_type)