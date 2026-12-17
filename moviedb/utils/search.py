"""Shared definition of the searchable movie title.

The trigram index created by ``flask optimize-db`` is built on exactly this
expression. If you change ARTICLE_RE or the expression, the index stops being
used (search silently becomes a sequential scan again), so keep them together.
"""

from sqlalchemy import func

from moviedb.models.movie import Movie

ARTICLE_RE = r'^(the |a |an )'

# SQL spelling, used for CREATE INDEX
NORMALIZED_TITLE_SQL = f"regexp_replace(lower(unaccented_title), '{ARTICLE_RE}', '', 'i')"


def normalized_title():
    """SQLAlchemy spelling of the same expression, used in queries."""
    return func.regexp_replace(func.lower(Movie.unaccented_title), ARTICLE_RE, '', 'i')
