from . import moderation, economy, rp_and_games

# order matters: the specific "кто ..." phrases in moderation/economy need to
# be checked before rp_and_games' generic "кто" catch-all
routers = [moderation.router, economy.router, rp_and_games.router]
