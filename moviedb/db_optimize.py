"""One-off (idempotent) creation of the indexes the slow pages need."""

import logging

from sqlalchemy import text

from moviedb.extensions import db
from moviedb.utils.search import NORMALIZED_TITLE_SQL

logger = logging.getLogger(__name__)

INDEXES = {
    # search: trigram index on the normalized title (serves both % and LIKE '%x%')
    'ix_movie_search_title_trgm':
        f"CREATE INDEX IF NOT EXISTS ix_movie_search_title_trgm ON movie "
        f"USING gin (({NORMALIZED_TITLE_SQL}) gin_trgm_ops)",
    # home/recommendations: "which movies does this actor/director appear in"
    # (the primary keys start with movie_id, so they cannot answer this)
    'ix_movie_cast_person_id':
        "CREATE INDEX IF NOT EXISTS ix_movie_cast_person_id ON movie_cast (person_id)",
    'ix_movie_crew_person_role':
        "CREATE INDEX IF NOT EXISTS ix_movie_crew_person_role ON movie_crew (person_id, role)",
    # recommendations only consider movies with enough votes: a small covering
    # index of exactly those movies (keep the 1000 in sync with MIN_VOTES)
    'ix_movie_popular':
        "CREATE INDEX IF NOT EXISTS ix_movie_popular ON movie (id) "
        "INCLUDE (imdb_rating, release_year) WHERE imdb_votes >= 1000",
    # "latest N watched by this user"
    'ix_watch_history_user_date':
        "CREATE INDEX IF NOT EXISTS ix_watch_history_user_date ON watch_history (user_id, date_watched DESC)",
}


def optimize_database():
    """Create missing indexes and refresh planner statistics."""
    with db.engine.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
        conn.execute(text('CREATE EXTENSION IF NOT EXISTS pg_trgm'))
        for name, ddl in INDEXES.items():
            logger.info('Ensuring index %s', name)
            conn.execute(text(ddl))
        conn.execute(text('ANALYZE'))
