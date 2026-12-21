"""Business logic of the home sites."""

from datetime import datetime, timedelta
from itertools import groupby
from time import monotonic

from sqlalchemy import select, func, desc, case, literal_column, union_all
from sqlalchemy.orm import load_only
from flask_login import current_user

from moviedb.extensions import db
from moviedb.models import Movie, WatchHistory, MovieCast, MovieGenre, MovieCrew

# Recommend only movies with at least this many IMDb votes. The IMDb dump holds
# hundreds of thousands of obscure titles; scoring all of them on every page view
# is what made the home page slow (and they were never good recommendations).
MIN_VOTES = 1000

# Recommendations depend only on the recently watched movie ids, so they can be
# cached by exactly that key: when the user watches something new the key changes
# and the entry is recomputed. Per-process (fine for one container / a few workers).
CACHE_TTL_SECONDS = 3600
CACHE_MAX_ENTRIES = 512
_recommendation_cache: dict = {}

# Cards only show these columns; skipping summary/keywords/... keeps rows small.
CARD_COLUMNS = load_only(Movie.id, Movie.title, Movie.release_year, Movie.poster_path, Movie.imdb_rating)


def get_new_recommendations(maximum: int = 30, recent_limit: int = 20):
    """Get number of new recommended movies
    based on the recent watch history."""

    recent_ids = list(dict.fromkeys(db.session.scalars(
        select(WatchHistory.movie_id)
        .where(WatchHistory.user_id == current_user.id)
        .order_by(WatchHistory.date_watched.desc())
        .limit(recent_limit)
    )))
    if not recent_ids:
        return []

    key = (tuple(recent_ids), maximum)
    cached = _recommendation_cache.get(key)
    now = monotonic()
    if cached and cached[0] > now:
        best_ids = cached[1]
    else:
        best_ids = _recommended_ids(recent_ids, maximum)
        if len(_recommendation_cache) >= CACHE_MAX_ENTRIES:
            _recommendation_cache.clear()
        _recommendation_cache[key] = (now + CACHE_TTL_SECONDS, best_ids)

    return _load_cards(best_ids)


def _load_cards(movie_ids):
    """Load card-sized Movie rows for the given ids, keeping the given order."""
    if not movie_ids:
        return []
    movies = {
        movie.id: movie
        for movie in db.session.scalars(
            select(Movie).options(CARD_COLUMNS).where(Movie.id.in_(movie_ids))
        )
    }
    return [movies[movie_id] for movie_id in movie_ids if movie_id in movies]


def _taste_profile(key_column, movie_id_column, recent_ids, *extra_conditions):
    """How many of the recently watched movies share each genre / actor / director."""
    rows = db.session.execute(
        select(key_column, func.count())
        .where(movie_id_column.in_(recent_ids), *extra_conditions)
        .group_by(key_column)
    )
    return dict(rows.all())


def _contributions(model, key_column, counts, recent_ids, slot):
    """One row per (candidate movie, matching genre/actor/director) carrying that
    match's weight in column `slot` (0=genre, 1=cast, 2=director), zeros elsewhere.
    Starts from the matching keys (index lookup), not from the whole table."""
    weight = case(counts, value=key_column, else_=0).label('w')
    columns = [literal_column('0')] * 3
    columns[slot] = weight
    return (
        select(model.movie_id.label('movie_id'),
               columns[0].label('g'), columns[1].label('c'), columns[2].label('d'))
        .join(Movie, Movie.id == model.movie_id)
        .where(key_column.in_(list(counts)),
               model.movie_id.not_in(recent_ids),
               Movie.imdb_votes >= MIN_VOTES)
    )


def find_and_calculate_recommendations(recent_ids, maximum):
    """Best `maximum` recommended movies for the given recently watched movie ids (uncached)."""
    return _load_cards(_recommended_ids(recent_ids, maximum))


def _recommended_ids(recent_ids, maximum):
    """Score candidate movies against the user's recent taste; return the best movie ids."""

    genres = _taste_profile(MovieGenre.genre_id, MovieGenre.movie_id, recent_ids)
    cast = _taste_profile(MovieCast.person_id, MovieCast.movie_id, recent_ids)
    directors = _taste_profile(MovieCrew.person_id, MovieCrew.movie_id, recent_ids,
                               MovieCrew.role == 'director')

    parts = []
    if genres:
        parts.append(_contributions(MovieGenre, MovieGenre.genre_id, genres, recent_ids, 0))
    if cast:
        parts.append(_contributions(MovieCast, MovieCast.person_id, cast, recent_ids, 1))
    if directors:
        parts.append(_contributions(
            MovieCrew, MovieCrew.person_id, directors, recent_ids, 2
        ).where(MovieCrew.role == 'director'))
    if not parts:
        return []

    contributions = union_all(*parts).subquery()
    scores = (
        select(
            contributions.c.movie_id,
            func.sum(contributions.c.g).label('genre_score'),
            func.sum(contributions.c.c).label('cast_score'),
            func.sum(contributions.c.d).label('director_score'),
        )
        .group_by(contributions.c.movie_id)
        .having(func.sum(contributions.c.g) + func.sum(contributions.c.c)
                + func.sum(contributions.c.d) >= 2)
        .subquery()
    )

    # Rank using only the columns the score needs (rating, year). The covering
    # index on popular movies serves this without touching the wide movie rows;
    # full rows are then fetched for just the winners.
    final_score = (
        scores.c.genre_score * 3 +
        scores.c.cast_score * 4 +
        scores.c.director_score * 6 +
        func.coalesce(Movie.imdb_rating, 0) / 2 +
        case((func.abs(Movie.release_year - func.avg(Movie.release_year).over()) <= 5, 2), else_=0)
    )
    return list(db.session.scalars(
        select(Movie.id)
        .join(scores, Movie.id == scores.c.movie_id)
        .where(Movie.imdb_votes >= MIN_VOTES)
        .order_by(desc(final_score))
        .limit(maximum)
    ))


def get_watch_again():
    """Get movies that could be watched again based on watch patterns."""

    # Only the two columns needed, not whole Movie rows for every watch.
    rows = db.session.execute(
        select(WatchHistory.movie_id, WatchHistory.date_watched)
        .where(WatchHistory.user_id == current_user.id)
        .order_by(WatchHistory.movie_id, WatchHistory.date_watched)
    ).all()

    now = datetime.now()
    overdue = []  # (seconds overdue, movie_id)
    for movie_id, group in groupby(rows, key=lambda row: row[0]):
        dates = [date for _, date in group]
        if len(dates) < 2:
            continue
        intervals = [(dates[j] - dates[j - 1]).days for j in range(1, len(dates))]
        predicted_next_watch = dates[-1] + timedelta(days=sum(intervals) / len(intervals))
        if predicted_next_watch < now:
            overdue.append(((now - predicted_next_watch).total_seconds(), movie_id))

    if not overdue:
        return []

    overdue.sort(key=lambda item: item[0], reverse=True)  # most overdue first
    return _load_cards([movie_id for _, movie_id in overdue])
