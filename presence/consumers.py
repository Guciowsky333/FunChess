import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from presence.exceptions import InvalidBody
from presence.services import add_channel_name_to_cache, update_last_seen
from presence.validations import validate_presence_request


class PresenceConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.accept()
            await self.send(text_data=json.dumps({"error": "Authentication required"}))
            await self.close()
            return

        # Add user's channel_name into cache
        add_channel_name_to_cache(self.channel_name, user)
        # Update field last_seen
        await database_sync_to_async(update_last_seen)(user)
        await self.accept()

    async def disconnect(self, close_code):
        pass

    async def receive(self, text_data):
        try:
            body = json.loads(text_data)
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({"error": "Invalid body type"}))
            return

        try:
            validate_presence_request(body)
        except InvalidBody:
            await self.send(text_data=json.dumps({"error": "Invalid body"}))
            return

        # Refresh user's presence in cache by adding his channel_name again into cache
        add_channel_name_to_cache(self.channel_name, self.scope["user"])
        # Update field last_seen
        await database_sync_to_async(update_last_seen)(self.scope["user"])
        return
