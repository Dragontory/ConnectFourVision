"""Built-in demo positions, as move lists of 0-based columns."""

# Shown to people as columns 4, 4, 4, 4, 3, 2, 5, 6.
# Red ends up with three in a row along the bottom (columns 3-5), boxed in by
# Yellow on columns 2 and 6. Eight moves are played, so Red is to move.
EXAMPLE_MOVES: tuple[int, ...] = (3, 3, 3, 3, 2, 1, 4, 5)

# Shown to people as columns 3, 4, 4, 5, 5, 6.
# Yellow has three in a row along the bottom (columns 4-6) and Red already
# covers column 3, so Yellow threatens to win in column 7 next move. Red is to
# move and must block there; every other column loses at once.
COACH_EXAMPLE_MOVES: tuple[int, ...] = (2, 3, 3, 4, 4, 5)
