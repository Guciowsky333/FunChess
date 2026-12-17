from datetime import timedelta

import chess
from channels.db import database_sync_to_async
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import CustomUser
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
    TheGameIsNotOver,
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
from games.models import ChatMessage, Game, Move, UserRating


# Functions use in consumers.py connect
@database_sync_to_async
def connect_player_to_game(game_id: int, user: CustomUser) -> None:
    """
    Checks if provided game exist and whether user belongs to this game.

    If user belongs to this game sets up fields "white_connected" or "black_connected"
    to "true" depending on what kind of player provided user is in this game.

    If both players are connected and the game is in WAITING status,
    changes the game status to IN_PROGRESS and sets
    "current_turn_started_at" to the current time.
    """
    from games.tasks import check_opponent_time

    with transaction.atomic():
        try:
            game = (
                Game.objects.select_for_update(of=("self",))
                .select_related("white_player", "black_player")
                .get(id=game_id)
            )
        except Game.DoesNotExist:
            raise GameDoesNotExist

        if game.status == Game.Status.FINISHED:
            raise TheGameIsFinished
        if game.white_player == user:
            game.white_joined = True
            game.white_connected = True
            game.white_disconnected_deadline = None

        elif game.black_player == user:
            game.black_joined = True
            game.black_connected = True
            game.black_disconnected_deadline = None

        else:
            raise PlayerDoesNotBelongToGameError

        # Changes game status to IN_PROGRESS only if current game status is WAITING
        if game.white_joined and game.black_joined and game.status == Game.Status.WAITING:
            game.status = Game.Status.IN_PROGRESS
            game.current_turn_started_at = timezone.now()
            # call task than start count white time
            task = check_opponent_time.apply_async(
                args=[game_id, 0],
                countdown=game.white_time_remaining,
            )
            game.pending_timeout_task_id = task.id

        game.save()


# Functions use in consumers.py receive
def validate_action(body: dict) -> dict:
    """
    Players can send nine types of requests to the server during a game:

    - move: The player wants to make a move. Requires "from_square" and
      "to_square" fields.
    - resign: The player wants to resign the game. No additional fields
      are required.
    - chat: The player wants to send a chat message to the opponent.
      The "text" field is required.
    - draw_offer: The player wants to offer a draw to the opponent.
      No additional fields are required.
    - draw_accept: The player who received a draw offer accepts it.
      No additional fields are required.
    - draw_reject: The player who received a draw offer rejects it.
      No additional fields are required.
    - remach_offer: The player wants to send a remach offer to his opponent.
      No additional fields are required.
    - remach_accept: The player who received a remach offer accepts it.
      No additional fields are required.
    - remach_reject: The player who received a remach offer rejects it.
      No additional fields are required.

    Important: This function does not create or changes anything it only valid types and then others
    functions will manage this types and do rest.
    """

    # Checks body format
    if not isinstance(body, dict):
        raise InvalidAction

    if not isinstance(body.get("type"), str):
        raise InvalidAction

    action_type = body["type"].lower()

    allowed_type = (
        "move",
        "resign",
        "draw_offer",
        "draw_accept",
        "draw_reject",
        "chat",
        "rematch_offer",
        "rematch_accept",
        "rematch_reject",
    )

    if action_type not in allowed_type:
        raise InvalidAction

    # If type is move fields "from_square" and "to_square" are required
    if action_type == "move":
        if "from_square" not in body or "to_square" not in body:
            raise InvalidAction
        if not body["from_square"] or not body["to_square"]:
            raise InvalidAction

        # Type move also enable plyer to make promotion allowed (N-Knight, B-Bishop, R-Rook, Q-Queen)
        # Field promotion is not required
        if "promotion" in body:
            if body["promotion"].upper() not in ("N", "B", "R", "Q"):
                raise InvalidAction

    if action_type == "chat":
        # budy must contain type amd text
        if len(body) != 2:
            raise InvalidAction
        if "text" not in body:
            raise InvalidAction
        if not body["text"]:
            raise InvalidAction
        if len(body["text"]) > 500:
            raise TooLongMessage

    # In this types body must contain only type filed
    if action_type in (
        "resign",
        "draw_offer",
        "draw_accept",
        "draw_reject",
        "rematch_offer",
        "rematch_accept",
        "rematch_reject",
    ):
        if len(body) != 1:
            raise InvalidAction

    return body


def _check_game_status(action: str, game: Game) -> None:
    """
    Check that 'action' is allowed for the current status of provided game.

    Must be called inside transaction.atomic(), right after the game row has
    been fetched with select_for_update(). Only then is game.status fresh
    and guaranteed not to change.

    action is assumed to be already validated by validate_action
    (known type, required fields), so it is not checked again here.

    Raises:
    InvalidGameStatus: if the action is not allowed in the current status.
    """
    allowed_status = {
        "move": Game.Status.IN_PROGRESS,
        "resign": Game.Status.IN_PROGRESS,
        "draw_offer": Game.Status.IN_PROGRESS,
        "draw_accept": Game.Status.IN_PROGRESS,
        "draw_reject": Game.Status.IN_PROGRESS,
        "chat": [Game.Status.IN_PROGRESS, Game.Status.FINISHED],
        "rematch_offer": Game.Status.FINISHED,
        "rematch_accept": Game.Status.FINISHED,
        "rematch_reject": Game.Status.FINISHED,
    }

    if game.status not in allowed_status[action]:
        raise InvalidGameStatus


def create_chat_message(message: str, game: Game, user: CustomUser) -> None:
    """
    Creates ChatMessage modle inside the game.
    """
    _check_game_status("chat", game)
    ChatMessage.objects.create(
        message=message,
        game=game,
        user=user,
    )


def surrender_the_game(game_id: int, user: CustomUser) -> Game:
    """
    Finish the game, player who sent body with "resign" type lost it.
    """
    with transaction.atomic():
        # Locks game to prevent case when both players will want to resign the same game at the same time
        game = Game.objects.select_for_update().get(pk=game_id)
        _check_game_status("resign", game)

        # checks player's color
        is_white = user == game.white_player
        # Player's opponent win the game
        game.result = Game.Result.BLACK_WON if is_white else Game.Result.WHITE_WON
        game.reason = Game.Reason.SURRENDER
        game.status = Game.Status.FINISHED
        game.finished_at = timezone.now()
        game.save()

        # Updates players ratings
        change_players_ratings_after_game(game)
        return game


def draw_offer(game_id: int, user: CustomUser) -> None:
    """
    Sets up filed "draw_offered_by" in the game as player's color who sent body with "draw_offer" type.
    To send draw_offer the game must be IN_PROGRESS and filed "draw_offered_by" must be empty otherwise it
    means that player's opponent already sent draw_offer or our player already sent draw_offer.
    """
    with transaction.atomic():
        # Locks the game to prevent case when both players will send draw_offer at the same time
        game = Game.objects.select_for_update().get(pk=game_id)
        _check_game_status("draw_offer", game)

        is_white = user == game.white_player
        # field "draw_offered_by" must be empty to send draw offer
        if game.draw_offered_by:
            player_color = Game.DrawOfferedBy.WHITE if is_white else Game.DrawOfferedBy.BLACK
            if game.draw_offered_by == player_color:
                raise YouAlreadySentDrawOffer
            raise OpponentAlreadySentDrawOffer

        game.draw_offered_by = Game.DrawOfferedBy.WHITE if is_white else Game.DrawOfferedBy.BLACK
        game.save()


def draw_accept(game_int: int, user: CustomUser) -> None:
    """
    User can accept draw offer only if the game have status "IN_PROGRESS" and field "draw_offered_by" is set up as opposite color
    for the user who tires to accept it. If "draw_offered_by" is WHITE only black player can accept it and vice versa.
    """
    with transaction.atomic():
        # Locks game to prevent case when the user will try to accept and reject draw offer at the same time
        game = Game.objects.select_for_update().get(pk=game_int)
        _check_game_status("draw_accept", game)

        if not game.draw_offered_by:
            raise NotOpponentDrawOffer

        is_white = user == game.white_player

        # User can't accept his own draw offer
        player_color = Game.DrawOfferedBy.WHITE if is_white else Game.DrawOfferedBy.BLACK
        if game.draw_offered_by == player_color:
            raise YouCantAcceptYourOwnDrawOffer

        game.status = Game.Status.FINISHED
        game.result = Game.Result.DRAW
        game.reason = Game.Reason.DRAW_ACCEPTED
        game.finished_at = timezone.now()
        game.save()

        # Updates players ratings
        change_players_ratings_after_game(game)


def draw_reject(game_id: int, user: CustomUser) -> None:
    """
    User can reject draw offer only if the game status is "IN_PROGRESS" and field "draw_offered_by" is set up as opposite
    color for the user who tires to reject it. If "draw_offered_by" is WHITE only black player can reject it and vice versa.
    """
    with transaction.atomic():
        # Locks game to prevent case when the user will try to accept and reject draw offer at the same time
        game = Game.objects.select_for_update().get(pk=game_id)

        _check_game_status("draw_reject", game)

        if not game.draw_offered_by:
            raise NotOpponentDrawOffer

        is_white = user == game.white_player

        # User can't accept his own draw offer
        player_color = Game.DrawOfferedBy.WHITE if is_white else Game.DrawOfferedBy.BLACK
        if game.draw_offered_by == player_color:
            raise YouCantRejectYourOwnDrawOffer

        game.draw_offered_by = None
        game.save()


def rematch_offer(game_id: int, user: CustomUser) -> None:
    """
    Set up field "rematch_offered_by" in the game as player's color who sent body with "rematch_offer" type.
    User can send remach offer only if filed "rematch_offered_by" in the game is NONE and the game have status FINISHED.
    """
    with transaction.atomic():
        # Locks game to prevent case when both players will send remach offer at the same time
        game = Game.objects.select_for_update().get(pk=game_id)

        # The game must be FINISHED
        _check_game_status("rematch_offer", game)

        # Filed rematch_offered_by must be NONE
        if game.rematch_offered_by != Game.RematchState.NONE:
            raise TheRematchOfferAlreadySent

        is_white = user == game.white_player
        game.rematch_offered_by = Game.RematchState.OFFERED_BY_WHITE if is_white else Game.RematchState.OFFERED_BY_BLACK
        game.save()


def rematch_reject(game_id: int, user: CustomUser) -> None:
    """
    Set up field "rematch_offered_by" as REJECTED only if opponent's of provided user sent remach offer before
    and the game has status FINISHED.
    """
    with transaction.atomic():
        # Lock game to prevent case when a user will send reject and accept at the same time
        game = Game.objects.select_for_update().get(pk=game_id)

        _check_game_status("rematch_reject", game)

        # User can reject remach offer only when his opponent sends it
        if game.rematch_offered_by == Game.RematchState.ACCEPTED:
            raise TheRematchAlreadyAccepted
        if game.rematch_offered_by == Game.RematchState.NONE:
            raise TheRematchOfferNotSent
        if game.rematch_offered_by == Game.RematchState.REJECTED:
            raise TheRematchOfferAlreadyRejected

        is_white = user == game.white_player

        if is_white:
            # User can't reject his own remach offer
            if game.rematch_offered_by == Game.RematchState.OFFERED_BY_WHITE:
                raise YouCantRejectYourOwnRematchOffer
        else:
            if game.rematch_offered_by == Game.RematchState.OFFERED_BY_BLACK:
                raise YouCantRejectYourOwnRematchOffer
        game.rematch_offered_by = Game.RematchState.REJECTED
        game.save()


def rematch_accept_and_create_new_game(previous_game_id: int, user: CustomUser) -> int:
    """
    Checking if players at that moment have any games with status WAITING or IN_PROGRESS if not
    creates a new game for the players with the same time_control and with changed colors.
    White player now plays as black and black player from the previous game now plays as white.
    Return id of the new game and run abandon_game_if_not_started task that will
    finish the game within 30s if both players don't connect to this game.
    """
    from matchmaking.tasks import abandon_game_if_not_started

    with transaction.atomic():
        # Lock the previous game so concurrent rematch actions (offer/accept/reject)
        # run one at a time instead of overlapping.
        previous_game = (
            Game.objects.select_for_update(of=("self",))
            .select_related("time_control", "white_player", "black_player")
            .get(pk=previous_game_id)
        )

        if previous_game.status != Game.Status.FINISHED:
            raise TheGameIsNotOver

        # Lock both players to prevent creating 2 games at once (rematch accept vs matchmaking).
        # Users are always locked in the same order (based on ids) here and in create_game in matchmaking.
        first_id, second_id = sorted([previous_game.white_player.id, previous_game.black_player.id])
        CustomUser.objects.select_for_update().get(pk=first_id)
        CustomUser.objects.select_for_update().get(pk=second_id)

        previous_white_player = previous_game.white_player
        previous_black_player = previous_game.black_player

        # Checks if players have already found other game in matchmaking and are now trying to accept remach and create another one
        players_ids = [previous_white_player.id, previous_black_player.id]
        busy = Game.objects.filter(
            Q(white_player__in=players_ids) | Q(black_player__in=players_ids),
            status__in=[Game.Status.WAITING, Game.Status.IN_PROGRESS],
        ).exists()
        if busy:
            raise PlayersAlreadyInGame

        # User can accept remach offer only when his opponent sent it
        if previous_game.rematch_offered_by == Game.RematchState.ACCEPTED:
            raise TheRematchAlreadyAccepted
        if previous_game.rematch_offered_by == Game.RematchState.NONE:
            raise TheRematchOfferNotSent
        if previous_game.rematch_offered_by == Game.RematchState.REJECTED:
            raise TheRematchOfferAlreadyRejected

        is_white = user == previous_white_player

        if is_white:
            # User can't accept his own remach offer
            if previous_game.rematch_offered_by == Game.RematchState.OFFERED_BY_WHITE:
                raise YouCantAcceptYourOwnRematchOffer
        else:
            if previous_game.rematch_offered_by == Game.RematchState.OFFERED_BY_BLACK:
                raise YouCantAcceptYourOwnRematchOffer

        # Takes player ratings with the same category as in previous game to create a new game but this time
        # previous_white_player plays as black and previous_black_player plays as white
        white_rating = UserRating.objects.get(
            user=previous_black_player, category=previous_game.time_control.category
        ).rating
        black_rating = UserRating.objects.get(
            user=previous_white_player, category=previous_game.time_control.category
        ).rating

        new_game = Game.objects.create(
            white_player=previous_black_player,
            black_player=previous_white_player,
            time_control=previous_game.time_control,
            white_time_remaining=previous_game.time_control.initial_time_seconds,
            black_time_remaining=previous_game.time_control.initial_time_seconds,
            white_rating=white_rating,
            black_rating=black_rating,
        )

        previous_game.rematch_offered_by = Game.RematchState.ACCEPTED
        previous_game.save()

        # Runs task abandon_game_if_not_started with countdown = 30s for new game
        transaction.on_commit(lambda: abandon_game_if_not_started.apply_async(args=[new_game.id], countdown=30))
        return new_game.id


def get_current_turn_player(game: Game) -> CustomUser:
    """
    Return user that currently has a turn.
    If the game has an even number of moves it meant that it is white's turn.
    If the game has an odds number of moves it meant that it is black's turn.
    """
    if game.moves.count() % 2 == 0:
        return game.white_player
    else:
        return game.black_player


def check_or_update_time(game: Game, user: CustomUser) -> None:
    """
    Checks if user does not exceed time limit at game.
    If yes game is over and user lose it if no subtracts time that user spend
    to make a move and add increment time if game has it.
    """

    time_spend = (timezone.now() - game.current_turn_started_at).total_seconds()

    is_white = user == game.white_player
    time_remaining = game.white_time_remaining if is_white else game.black_time_remaining

    # If user exceed time control the game is over
    if time_remaining - time_spend <= 0:
        game.status = Game.Status.FINISHED
        game.reason = Game.Reason.TIMEOUT

        last_move = game.moves.order_by("-ply_number").first()

        if not last_move:
            # If it is the first move we take initial chess position
            board = chess.Board()
        else:
            # If not we take position from last move at the game
            board = chess.Board(last_move.resulting_fen)

        # Checks if user's opponent has enough material to deliver checkmate.
        # If not game result is draw. "not is_white" because we check user's opponent
        if board.has_insufficient_material(not is_white):
            game.result = Game.Result.DRAW
        else:
            game.result = Game.Result.BLACK_WON if is_white else Game.Result.WHITE_WON

        game.finished_at = timezone.now()
        game.save()

        # Updates players ratings
        change_players_ratings_after_game(game)
        return

    # If user does not exceed time we set up new remaining time for user

    new_time_remaining = round((time_remaining - time_spend), 0)

    if is_white:
        game.white_time_remaining = new_time_remaining

    else:
        game.black_time_remaining = new_time_remaining
    game.save()


def process_move(game: Game, user: CustomUser, move_uci: str) -> Move:
    """
    Checks if provided move is valid at current chess position
    (based on current fen) if yes creates it, updates the mover's
    remaining time with the increment, and resets the clock for
    the opponent's upcoming turn.
    """
    ply_number = game.moves.count() + 1

    # If it is the first move we take initial chess position
    if ply_number == 1:
        board = chess.Board()

    # If it is not the first move, we take position from the last move at provided game
    else:
        last_move = game.moves.order_by("-ply_number").first()
        fen = last_move.resulting_fen
        board = chess.Board(fen)

    try:
        move = chess.Move.from_uci(move_uci)
    except (ValueError, chess.InvalidMoveError):
        raise InvalidMoveFormat

    # Checks if the move is illegal
    if move not in board.legal_moves:
        raise IllegalChessMove

    from_square = chess.square_name(move.from_square)
    to_square = chess.square_name(move.to_square)
    piece = (board.piece_at(move.from_square)).symbol().upper()
    promotion = chess.piece_symbol(move.promotion).upper() if move.promotion else None
    board.push(move)
    resulting_fen = board.fen()

    new_move = Move.objects.create(
        game=game,
        player=user,
        ply_number=ply_number,
        from_square=from_square,
        to_square=to_square,
        piece=piece,
        promotion=promotion,
        resulting_fen=resulting_fen,
    )

    # Add increment and update field "current_turn_started_at" to start count opponent's time
    increment = game.time_control.increment_seconds
    is_white = user == game.white_player
    if is_white:
        game.white_time_remaining += increment
    else:
        game.black_time_remaining += increment
    game.current_turn_started_at = timezone.now()
    game.save()

    return new_move


def check_game_end(game: Game, last_move: Move) -> str | None:
    """
    Checks if last made move does not finish the game if yes
    marks the game status as finished and correct game result if not
    it does nothing.
    """

    board = chess.Board(last_move.resulting_fen)

    # If the last move results in checkmate, the game ends with a victory for the player who made that move.
    if board.is_checkmate():
        is_white = last_move.player == game.white_player
        game.result = Game.Result.WHITE_WON if is_white else Game.Result.BLACK_WON
        game.reason = Game.Reason.CHECKMATE
        reason = "checkmate"

    # It the last move results in stalemate the game finished as draw
    elif board.is_stalemate():
        game.result = Game.Result.DRAW
        game.reason = Game.Reason.STALEMATE
        reason = "stalemate"

    # If both players don't have enough materials to deliver checkmate the game is finished as draw
    elif board.is_insufficient_material():
        game.result = Game.Result.DRAW
        game.reason = Game.Reason.INSUFFICIENT_MATERIAL
        reason = "insufficient_material"

    # If neither player moves a pawn or makes a capture for 50 full moves, the game ends in a draw.
    elif board.halfmove_clock >= 100:  # <-- 50 full moves so 100 half moves
        game.result = Game.Result.DRAW
        game.reason = Game.Reason.FIFTY_MOVE_RULE
        reason = "fifty_move_rule"

    # If players made the same chess position 3 times the game is finished as draw
    elif _has_threefold_repetition(game):
        game.result = Game.Result.DRAW
        game.reason = Game.Reason.THREEFOLD_REPETITION
        reason = "threefold_repetition_position"

    else:
        return None

    game.status = Game.Status.FINISHED
    game.finished_at = timezone.now()
    game.save()

    # Updates players ratings
    change_players_ratings_after_game(game)
    return reason


def handle_move(game_id: int, user: CustomUser, move_uci: str) -> tuple[Move | None, str | None, Game]:
    """
    This function combines "check_or_update_time", "process_move", "check_game_end" and "get_current_turn_player" functions
    and uses transaction and lock the game to prevent race conditions.

    Important: Function always return tuple that has length 3 [move, reason, game].Move is returned only if provided user made a correct move, and he
    didn't exceed hit time otherwise "move" is filled as None, reason is returned only if "check_or_update_time" or "check_game_end" functions finished
    the game to send both players message about why the game has been finished. And Game is returned always to have fresh data about the game in consumer
    """
    with transaction.atomic():
        game = Game.objects.select_for_update().get(pk=game_id)
        # To make a move game must have "IN_PROGRESS" status
        _check_game_status("move", game)

        # Checks if provided user has a turn
        current_player = get_current_turn_player(game)
        if current_player != user:
            raise NotYourTurn

        # Update time
        check_or_update_time(game, current_player)
        # If function check_or_update_time finished the game we return reason "timeout"
        if game.status == Game.Status.FINISHED:
            return None, "timeout", game

        # Process move
        last_move = process_move(game, current_player, move_uci)
        reason = check_game_end(game, last_move)
        if reason is not None:
            return last_move, reason, game
        return last_move, None, game


def _has_threefold_repetition(game: Game) -> bool:
    """
    Replays all moves from the game to new board and checks if players
    don't repeat the same chess position 3 times.
    """
    board = chess.Board()
    all_moves = game.moves.order_by("ply_number")
    for move in all_moves:
        move_uci = f"{move.from_square}{move.to_square}"
        if move.promotion:
            move_uci += move.promotion.lower()
        board.push(chess.Move.from_uci(move_uci))

    return board.can_claim_threefold_repetition()


def update_pending_task_id(game: Game, task_id: str) -> None:
    game.pending_timeout_task_id = task_id
    game.save()


def calculate_elo_change(rating_a: int, rating_b: int, score_a: float, k: int = 32) -> int:
    """
    rating_a/rating_b: current Elo of both players
    score_a: 1.0 win, 0.5 draw, 0.0 loss — from player A's perspective
    Returns the rating change (+/-) to apply to player A
    """
    expected_a = 1 / (1 + 10 ** ((rating_b - rating_a) / 400))
    return round(k * (score_a - expected_a))


def change_players_ratings_after_game(game: Game) -> None:
    """
    Uses 'calculate_elo_change' function to calculate rating that players should get after game is finished based on
    game result and players ratings, and updates rating of both players by that numbers.
    """

    if game.status != Game.Status.FINISHED:
        raise TheGameIsNotOver("The game is not over yet")
    if game.result == Game.Result.WHITE_WON:
        score_a = 1.0

    elif game.result == Game.Result.DRAW:
        score_a = 0.5

    elif game.result == Game.Result.BLACK_WON:
        score_a = 0.0

    else:
        raise ValueError("The game does not have result yet")

    game_type = game.time_control.category
    white_rating = UserRating.objects.get(user=game.white_player, category=game_type)
    black_rating = UserRating.objects.get(user=game.black_player, category=game_type)

    white_change = calculate_elo_change(white_rating.rating, black_rating.rating, score_a)
    black_change = calculate_elo_change(black_rating.rating, white_rating.rating, (1.0 - score_a))

    game.white_rating_change = white_change
    game.black_rating_change = black_change
    game.save()

    white_rating.rating += white_change
    black_rating.rating += black_change

    white_rating.save()
    black_rating.save()


def player_disconnect_from_game(user: CustomUser, game: Game) -> None:
    """
    Changes fields white/black_connected as False and establishes white/black_disconnected_deadline.
    This function is used in GamesConsumer in disconnect method.

    Important: Each player has exactly 30s to connect back to the game after disconnected.
    """
    now = timezone.now()

    # Checks which color provided user is
    is_white = game.white_player == user
    if is_white:
        game.white_connected = False
        game.white_disconnected_deadline = now + timedelta(seconds=30)
    else:
        game.black_connected = False
        game.black_disconnected_deadline = now + timedelta(seconds=30)
    game.save()
