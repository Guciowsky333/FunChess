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
    OpponentAlreadySentDrawOffer,
    PlayerDoesNotBelongToGameError,
    TheGameIsFinished,
    TooLongMessage,
    YouAlreadySentDrawOffer,
    YouCantAcceptYourOwnDrawOffer,
    YouCantRejectYourOwnDrawOffer,
)
from games.models import Game
from games.services import (
    check_game_end,
    check_or_update_time,
    connect_player_to_game,
    create_chat_message,
    draw_accept,
    draw_offer,
    draw_reject,
    get_current_turn_player,
    player_disconnect_from_game,
    process_move,
    surrender_the_game,
    update_pending_task_id,
    validate_action,
)
from games.tasks import check_if_user_is_still_disconnected, check_opponent_time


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

        # Both players must connect to the game then the status will be IN_PROGRESS
        if game.status != Game.Status.IN_PROGRESS:
            await self.send(text_data=json.dumps({"error": "Game is not in progress"}))
            return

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
                await database_sync_to_async(surrender_the_game)(game.id, user)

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
                        "content": {"player_id": self.scope["user"].id, "type": "draw_offered"},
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

        # Taking player who has already turn
        current_player = await database_sync_to_async(get_current_turn_player)(game)
        if body["type"] == "move":
            if current_player != user:
                await self.send(text_data=json.dumps({"error": "Now is not your turn"}))
                return

            # Update player time in game
            try:
                await database_sync_to_async(check_or_update_time)(self.game_id, current_player)

                # Refresh data in game to check whether the game hasn't been finished inside 'check_or_update_time' function
                await database_sync_to_async(game.refresh_from_db)()
                if game.status == Game.Status.FINISHED:
                    await self.channel_layer.group_send(
                        f"game_{self.game_id}",
                        {"type": "game_ended", "content": {"result": game.result, "reason": "timeout"}},
                    )
                    return

            except TheGameIsFinished:
                # If the game was already finished at the moment when we called 'check_or_update_time' it mean that task finished this game
                # Task should send message for both players that the game is over so when don't need to do it here again
                return

            # Checks if provided move is correct and illegal
            try:
                from_square = body["from_square"]
                to_square = body["to_square"]
                promotion = body.get("promotion", "")
                move_uci = f"{from_square}{to_square}{promotion}"
                # If everything is correct the move become the last move in the game
                last_move = await database_sync_to_async(process_move)(game, current_player, move_uci)
            except InvalidMoveFormat:
                await self.send(text_data=json.dumps({"error": "Invalid move format"}))
                return
            except IllegalChessMove:
                await self.send(text_data=json.dumps({"error": "Illegal chess move"}))
                return

            # Checks if made move does not finish the game
            reason = await database_sync_to_async(check_game_end)(game, last_move)
            # If last move finished the game we send message to both players that the game is over
            if game.status == Game.Status.FINISHED:
                await self.channel_layer.group_send(
                    f"game_{self.game_id}",
                    {"type": "game_ended", "content": {"result": game.result, "reason": reason}},
                )
                return

            # If everything is correct and last move didn't finish the game we start count opponent's time
            ply_number = last_move.ply_number
            is_white = current_player == game.white_player
            opponent_time_remaining = game.black_time_remaining if is_white else game.white_time_remaining

            # Revoke the stale task from the previous move, if one is pending.
            if game.pending_timeout_task_id:
                AsyncResult(game.pending_timeout_task_id).revoke()

            # Schedule a new task to track the opponent's time for their upcoming turn.
            task = await database_sync_to_async(check_opponent_time.apply_async)(
                args=[self.game_id, ply_number],
                countdown=opponent_time_remaining,
            )
            await database_sync_to_async(update_pending_task_id)(game, task.id)

            # Sending info about last move to both players
            await self.channel_layer.group_send(
                f"game_{self.game_id}",
                {
                    "type": "send_message",
                    "content": {
                        "white_time_remaining": game.white_time_remaining,
                        "player_id": current_player.id,
                        "black_time_remaining": game.black_time_remaining,
                        "last_move_from_square": last_move.from_square,
                        "last_move_to_square": last_move.to_square,
                        "last_move_resulting_fen": last_move.resulting_fen,
                    },
                },
            )

    async def send_message(self, event):
        await self.send(text_data=json.dumps(event["content"]))

    async def game_ended(self, event):
        await self.send(text_data=json.dumps(event["content"]))
        await self.close()

    async def notify_opponent(self, event):
        player_id = event["content"]["player_id"]
        if self.scope["user"].id == player_id:
            return
        await self.send(text_data=json.dumps(event["content"]))
