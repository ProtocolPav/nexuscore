from fastapi import APIRouter, Security

from src.dependencies.auth import get_guild_client
from src.models import relay
from src.models.auth import Scope, TokenPayload

relay_router = APIRouter(prefix='/relay', tags=['Webhook Relay'])


@relay_router.post('', name="Server Relay", status_code=201)
async def server_relay_event(
        body: relay.RelayModel,
        _: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_MEMBERS_WRITE]),
) -> relay.RelayModel:
    """
    Relays a message to the discord server via a webhook.
    Essentially acts as a wrapper, instead of calling a HTTP to the
    webhook, just send a POST to here.
    """
    await body.relay()

    return body