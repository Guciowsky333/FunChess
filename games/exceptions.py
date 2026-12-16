class InvalidAction(Exception):
    pass


class YouAlreadySentDrawOffer(Exception):
    pass


class OpponentAlreadySentDrawOffer(Exception):
    pass


class DrawOfferNotFound(Exception):
    pass


class NotYourTurn(Exception):
    pass


class NotOpponentDrawOffer(Exception):
    pass


class YouCantAcceptYourOwnDrawOffer(Exception):
    pass


class YouCantRejectYourOwnDrawOffer(Exception):
    pass


class ExceededTimeError(Exception):
    pass


class PlayerDoesNotBelongToGameError(Exception):
    pass


class InvalidGameStatus(Exception):
    pass


class GameDoesNotExist(Exception):
    pass


class InvalidMoveFormat(Exception):
    pass


class IllegalChessMove(Exception):
    pass


class TheGameIsFinished(Exception):
    pass


class TooLongMessage(Exception):
    pass


class TheGameIsNotOver(Exception):
    pass


class PlayersAlreadyInGame(Exception):
    pass


class TheRematchAlreadyAccepted(Exception):
    pass


class TheRematchOfferNotSent(Exception):
    pass


class TheRematchOfferAlreadySent(Exception):
    pass


class YouCantRejectYourOwnRematchOffer(Exception):
    pass


class YouCantAcceptYourOwnRematchOffer(Exception):
    pass


class TheRematchOfferAlreadyRejected(Exception):
    pass
