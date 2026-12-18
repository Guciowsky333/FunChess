import asyncio
import json

from celery.result import AsyncResult
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from games.exceptions import (
    GameDoesNotExist,
    IllegalChessMove,
    InvalidAction,
    InvalidGameStatus,
    InvalidMoveFormat,
    NotOpponentDrawOffer,
    NotYourTurn,
    OpponentAlreadySentDrawOffer,
    PlayerDoesNotBelongToGameError,
    PlayersAlreadyInGame,
    TheGameIsFinished,
    TheRematchAlreadyAccepted,
    TheRematchOfferAlreadyRejected,
    TheRematchOfferAlreadySent,
    TheRematchOfferNotSent,
    TooLongMessage,
    YouAlreadySentDrawOffer,
    YouCantAcceptYourOwnDrawOffer,
    YouCantAcceptYourOwnRematchOffer,
    YouCantRejectYourOwnDrawOffer,
    YouCantRejectYourOwnRematchOffer,
)
from games.models import Game
from games.services import (
    connect_player_to_game,
    create_chat_message,
    draw_accept,
    draw_offer,
    draw_reject,
    handle_move,
    player_disconnect_from_game,
    rematch_accept_and_create_new_game,
    rematch_offer,
    rematch_reject,
    surrender_the_game,
    update_pending_task_id,
    validate_action,
)
from games.tasks import check_if_user_is_still_disconnected, check_opponent_time
from matchmaking.services import show_ratings_changes


@database_sync_to_async
def get_game(game_id: int):
    return Game.objects.select_related("white_player", "black_player", "time_control").get(pk=game_id)


@database_sync_to_async
def get_game_or_none(game_id: int):
    return Game.objects.select_related("white_player", "black_player").filter(pk=game_id).first()


@database_sync_to_async
def save_game(game: Game):
    game.save()


class GamesConsumer(AsyncWebsocketConsumer):
    def __init__(self, *args, **kwargs):
        super().__init__(args, kwargs)
        self.game_id = None
        self.joined_game = None
        self.close_timer_task = None

    async def connect(self):
        self.joined_game = False
        self.game_id = self.scope["url_route"]["kwargs"]["game_id"]
        self.game_group_name = f"game_{self.game_id}"
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.accept()
            await self.send(text_data=json.dumps({"error": "Authentication required"}))
            await self.close()
            return

        try:
            await connect_player_to_game(self.game_id, user)

            await self.channel_layer.group_add(
                self.game_group_name,
                self.channel_name,
            )

            await self.accept()
            self.joined_game = True

        except TheGameIsFinished:
            await self.accept()
            await self.send(text_data=json.dumps({"error": "The game is already finished"}))
            await self.close()
            return

        except GameDoesNotExist:
            await self.accept()
            await self.send(text_data=json.dumps({"error": "Game not found"}))
            await self.close()
            return

        except PlayerDoesNotBelongToGameError:
            await self.accept()
            await self.send(text_data=json.dumps({"error": "You do not belong to this game"}))
            await self.close()
            return

    async def disconnect(self, close_code):
        game = await get_game_or_none(self.game_id)

        # If user joined to the game set white/black_connected as False and run task if the game has status IN_PROGRESS
        if self.joined_game:
            if game is not None and game.status != Game.Status.FINISHED:
                await database_sync_to_async(player_disconnect_from_game)(self.scope["user"], game)

                if game.status == Game.Status.IN_PROGRESS:
                    # Each user has exactly 30s to returned to the game after this time the game is over
                    await database_sync_to_async(check_if_user_is_still_disconnected.apply_async)(
                        args=[self.scope["user"].id, game.id], countdown=30
                    )

        await self.channel_layer.group_discard(self.game_group_name, self.channel_name)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({"error": "Invalid body type"}))
            return
        game = await get_game(self.game_id)
        user = self.scope["user"]

        # Checks if player provided correct action
        try:
            body = validate_action(data)
        except InvalidAction:
            await self.send(text_data=json.dumps({"error": "Invalid action"}))
            return
        except TooLongMessage:
            await self.send(text_data=json.dumps({"error": "Your message is too long max is 500 characters"}))
            return

        # Taking player who has already turn
        if body["type"] == "resign":
            try:
                game = await database_sync_to_async(surrender_the_game)(game.id, user)

                # Revoke the stale task from the previous move, if one is pending.
                if game.pending_timeout_task_id:
                    AsyncResult(game.pending_timeout_task_id).revoke()

                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {"type": "game_ended", "content": {"result": game.result, "reason": "surrender"}},
                )
            except InvalidGameStatus:
                await self.send(text_data=json.dumps({"error": "Invalid game status"}))
            return

        # Sending draw offer to the opponent
        if body["type"] == "draw_offer":
            try:
                await database_sync_to_async(draw_offer)(game.id, user)
                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {
                        "type": "notify_opponent",
                        "content": {"player_id": user.id, "type": "draw_offered"},
                    },
                )
            except OpponentAlreadySentDrawOffer:
                await self.send(text_data=json.dumps({"error": "Your opponent has already sent you a draw offer."}))
            except YouAlreadySentDrawOffer:
                await self.send(text_data=json.dumps({"error": "You already sent draw offer."}))
            except InvalidGameStatus:
                await self.send(text_data=json.dumps({"error": "Invalid game status"}))
            return

        # Rejecting draw offer
        if body["type"] == "draw_reject":
            try:
                await database_sync_to_async(draw_reject)(game.id, user)
                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {
                        "type": "notify_opponent",
                        "content": {"player_id": self.scope["user"].id, "type": "draw_offer_rejected"},
                    },
                )
            except NotOpponentDrawOffer:
                await self.send(text_data=json.dumps({"error": "Your opponent didn't send a draw offer."}))
            except YouCantRejectYourOwnDrawOffer:
                await self.send(text_data=json.dumps({"error": "You can't reject your own draw offer."}))
            except InvalidGameStatus:
                await self.send(text_data=json.dumps({"error": "Invalid game status"}))

            return

        # Accepting draw offer the game is finished as draw
        if body["type"] == "draw_accept":
            try:
                await database_sync_to_async(draw_accept)(game.id, user)

                # Revoke the stale task from the previous move, if one is pending.
                if game.pending_timeout_task_id:
                    AsyncResult(game.pending_timeout_task_id).revoke()

                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {"type": "game_ended", "content": {"result": game.result, "reason": "draw_accepted"}},
                )
            except NotOpponentDrawOffer:
                await self.send(text_data=json.dumps({"error": "Your opponent didn't send a draw offer."}))
            except YouCantAcceptYourOwnDrawOffer:
                await self.send(text_data=json.dumps({"error": "You can't accept your own draw offer."}))

            except InvalidGameStatus:
                await self.send(text_data=json.dumps({"error": "Invalid game status"}))

            return

        # Sends message to all players
        if body["type"] == "chat":
            message = body["text"]
            await database_sync_to_async(create_chat_message)(message, game, user)
            await self.channel_layer.group_send(
                f"game_{self.game_id}",
                {"type": "send_message", "content": {"player_id": user.id, "message": message}},
            )
            return

        if body["type"] == "move":
            try:
                from_square = body["from_square"]
                to_square = body["to_square"]
                promotion = body.get("promotion", "")
                move_uci = f"{from_square}{to_square}{promotion}"

                last_move, reason, game = await database_sync_to_async(handle_move)(game.id, user, move_uci)

                # If reason is not None, the game has finished
                if reason is not None:
                    await self.channel_layer.group_send(
                        f"game_{self.game_id}",
                        {
                            "type": "game_ended",
                            "content": {
                                "result": game.result,
                                "reason": reason,
                            },
                        },
                    )
                    return

                # If everything is correct, start counting opponent's time
                ply_number = last_move.ply_number
                is_white = user == game.white_player
                opponent_time_remaining = game.black_time_remaining if is_white else game.white_time_remaining

                # Revoke the stale task from the previous move, if one is pending
                if game.pending_timeout_task_id:
                    AsyncResult(game.pending_timeout_task_id).revoke()

                # Schedule a new task to track the opponent's time
                task = await database_sync_to_async(check_opponent_time.apply_async)(
                    args=[self.game_id, ply_number],
                    countdown=opponent_time_remaining,
                )

                await database_sync_to_async(update_pending_task_id)(game, task.id)

                # Send information about the last move to both players
                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {
                        "type": "send_message",
                        "content": {
                            "white_time_remaining": game.white_time_remaining,
                            "player_id": user.id,
                            "black_time_remaining": game.black_time_remaining,
                            "last_move_from_square": last_move.from_square,
                            "last_move_to_square": last_move.to_square,
                            "last_move_resulting_fen": last_move.resulting_fen,
                        },
                    },
                )

            except NotYourTurn:
                await self.send(text_data=json.dumps({"error": "Now is not your turn to make a move"}))
                return

            except InvalidMoveFormat:
                await self.send(text_data=json.dumps({"error": "Invalid move format"}))
                return

            except IllegalChessMove:
                await self.send(text_data=json.dumps({"error": "Illegal chess move"}))
                return

        if body["type"] == "rematch_offer":
            try:
                await database_sync_to_async(rematch_offer)(game.id, user)

                # Sends message to user's opponent about remach offer, user's opponent has another 30s to accept it.
                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {"type": "rematch_offered", "content": {"player_id": user.id, "type": "rematch_offer"}},
                )
            except InvalidGameStatus:
                await self.send(text_data=json.dumps({"error": "The game hasn't beem finished yet"}))
            except TheRematchOfferAlreadySent:
                await self.send(text_data=json.dumps({"error": "The rematch offer already sent"}))

        if body["type"] == "rematch_reject":
            try:
                await database_sync_to_async(rematch_reject)(game.id, user)

                # Disconnected both players immediately and sends message to user's opponents that user rejected his rematch offer
                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {"type": "rematch_rejected", "content": {"player_id": user.id, "type": "rematch_reject"}},
                )
            except InvalidGameStatus:
                await self.send(text_data=json.dumps({"error": "The game hasn't beem finished yet"}))
            except TheRematchOfferAlreadyRejected:
                await self.send(text_data=json.dumps({"error": "The rematch offer has been already rejected"}))
            except TheRematchAlreadyAccepted:
                await self.send(text_data=json.dumps({"error": "The rematch offer has been already accepted"}))
            except TheRematchOfferNotSent:
                await self.send(text_data=json.dumps({"error": "Your opponent didn't send a rematch offer"}))
            except YouCantRejectYourOwnRematchOffer:
                await self.send(text_data=json.dumps({"error": "You can't reject your own rematch offer"}))

        if body["type"] == "rematch_accept":
            try:
                new_game_id = await database_sync_to_async(rematch_accept_and_create_new_game)(game.id, user)

                # Calculating players rating changes after the game to sends them to both players
                user_rating_changes, opponent_rating_changes = await database_sync_to_async(show_ratings_changes)(
                    new_game_id, user
                )

                # Sends message to user
                await self.send(
                    text_data=json.dumps(
                        {"type": "rematch_accepted", "new_game_id": new_game_id, "rating_changes": user_rating_changes}
                    )
                )

                # Sends message to user's opponent
                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {
                        "type": "notify_opponent",
                        "content": {
                            "player_id": user.id,
                            "type": "rematch_accepted",
                            "new_game_id": new_game_id,
                            "rating_changes": opponent_rating_changes,
                        },
                    },
                )

                # Disconnected both players
                await self.channel_layer.group_send(f"game_{self.game_id}", {"type": "rematch_accepted"})

            except InvalidGameStatus:
                await self.send(text_data=json.dumps({"error": "The game hasn't beem finished yet"}))
            except PlayersAlreadyInGame:
                await self.send(
                    text_data=json.dumps(
                        {
                            "error": "You can't accept rematch offer because you or your opponent have already started another game"
                        }
                    )
                )
            except TheRematchOfferAlreadyRejected:
                await self.send(text_data=json.dumps({"error": "The rematch offer has been already rejected"}))
            except TheRematchAlreadyAccepted:
                await self.send(text_data=json.dumps({"error": "The rematch offer has been already accepted"}))
            except TheRematchOfferNotSent:
                await self.send(text_data=json.dumps({"error": "Your opponent didn't send a rematch offer"}))
            except YouCantAcceptYourOwnRematchOffer:
                await self.send(text_data=json.dumps({"error": "You can't accept your own rematch offer"}))

    async def send_message(self, event):
        await self.send(text_data=json.dumps(event["content"]))

    async def game_ended(self, event):
        """
        When the game has been finished consumer doesn't disconnect both players for 30s.
        During this time players can send to each other rematch offer.
        """

        if not self.close_timer_task:
            self.close_timer_task = asyncio.create_task(self.close_after_delay(30))

        await self.send(text_data=json.dumps(event["content"]))

    async def notify_opponent(self, event):
        """
        Sends message to provided user's opponent
        """
        player_id = event["content"]["player_id"]
        if self.scope["user"].id == player_id:
            return
        await self.send(text_data=json.dumps(event["content"]))

    async def rematch_offered(self, event):
        """
        If any player sends rematch offer
        the last asyncio task is cancelled, and we set new one
        that will be closed connection for both players after another 30s
        """

        if self.close_timer_task is not None:
            self.close_timer_task.cancel()
        self.close_timer_task = asyncio.create_task(self.close_after_delay(30))

        # Sends message to opponent about remach_offer
        await self.notify_opponent(event)

    async def rematch_rejected(self, event):
        """
        When any player rejected rematch offer consumer will disconnect both players immediately.
        """
        # Sends message to the player that his opponent rejected his rematch offer
        await self.notify_opponent(event)

        await self.close()

    async def rematch_accepted(self, event):
        """
        When any player accepted rematch offer consumer will disconnect both players immediately.
        """
        await self.close()

    async def close_after_delay(self, seconds):
        """
        Disconnected both players from consumer after provided seconds.
        This function is used as asyncio task inside consumer def __int__ .
        """
        try:
            await asyncio.sleep(seconds)
            await self.close()
        except asyncio.CancelledError:
            pass
