import logging
import re
import requests
import os
from dotenv import load_dotenv
from sqlalchemy import select, func, cast, case, or_, false, Text
from unidecode import unidecode

from moviedb.extensions import db
from moviedb.models.movie import Movie
from moviedb.utils.search import ARTICLE_RE, normalized_title

load_dotenv()

API_KEY = os.getenv("TMDB_API_KEY")

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger(__name__)

def refresh_tmdb_data(queried_movie):
    tmdb_data = fetch_tmdb_data(queried_movie.imdb_id)
    if not tmdb_data:
        tmdb_data = search_tmdb_by_title(queried_movie.title, queried_movie.release_year)
    if tmdb_data:
        queried_movie.tmdb_id = tmdb_data.get("tmdb_id") or None
        queried_movie.backdrop_path = tmdb_data.get("backdrop_path") or ""
        queried_movie.language = tmdb_data.get("language") or ""
        queried_movie.summary = tmdb_data.get("summary") or ""
        queried_movie.poster_path = tmdb_data.get("poster_path") or ""
        db.session.commit()

def fetch_tmdb_data(imdb_id: str) -> dict | None:
    """Fetch TMDb movie info by IMDb ID. Raises RuntimeError on rate limit."""
    url = f"https://api.themoviedb.org/3/find/{imdb_id}"
    params = {"api_key": API_KEY, "external_source": "imdb_id"}

    try:
        resp = requests.get(url, params=params)
        if resp.status_code == 429:  # TMDb rate limit hit
            raise RuntimeError("TMDb rate limit reached")
        resp.raise_for_status()
        results = resp.json().get("movie_results")
        if not results:
            return None
        movie = results[0]
        return {
            "tmdb_id": int(movie["id"]) if movie["id"] else None,
            "backdrop_path": movie["backdrop_path"] or "",
            "language": movie["original_language"] or "",
            "summary": movie["overview"] or "",
            "poster_path": movie["poster_path"] or "",
        }
    except requests.exceptions.HTTPError as e:
        logger.warning(f"TMDb fetch failed for {imdb_id}: {e}")
        return None
    except Exception as e:
        logger.warning(f"TMDb fetch failed for {imdb_id}: {e}")
        return None


def search_tmdb_by_title(title, year):
    url = "https://api.themoviedb.org/3/search/movie"
    params = {"api_key": API_KEY, "query": title, "year": year}

    try:
        resp = requests.get(url, params=params)
        if resp.status_code == 429:  # TMDb rate limit hit
            raise RuntimeError("TMDb rate limit reached")
        resp.raise_for_status()
        results = resp.json().get("results")
        if not results:
            return None

        for movie in results:
            if movie["title"] == title and int(movie["release_date"].split("-")[0]) == int(year):
                return {
                    "tmdb_id": int(movie["id"]) if movie["id"] else None,
                    "backdrop_path": movie["backdrop_path"] or "",
                    "language": movie["original_language"] or "",
                    "summary": movie["overview"] or "",
                    "poster_path": movie["poster_path"] or "",
                }
    except requests.exceptions.HTTPError as e:
        logger.warning(f"TMDb fetch failed for {title}: {e}")
        return None
    except Exception as e:
        logger.warning(f"TMDb fetch failed for {title}: {e}")
        return None


SEARCH_MAX_RESULTS = 240  # 10 pages of 24; ranking beyond that is noise anyway


def _escape_like(text: str) -> str:
    return text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def search_movies_query(prompt: str):
    """Build the SELECT for a title search: best SEARCH_MAX_RESULTS matches, ranked.

    Uses the trigram index on the normalized title. The inner query is capped so
    that pagination only ever counts/sorts a few hundred rows, not the whole table.
    """
    query = re.sub(ARTICLE_RE, '', unidecode(prompt.lower()))
    if not query:  # e.g. only emoji/symbols: nothing sensible to match
        return select(Movie).where(false())

    title = normalized_title()
    like_escape = '\\'
    contains = title.like(f'%{_escape_like(query)}%', escape=like_escape)
    prefix = title.like(f'{_escape_like(query)}%', escape=like_escape)

    if len(query) >= 3:
        # fuzzy (typos) OR substring; both are served by the GIN trigram index
        matches = or_(title.op('%')(cast(query, Text)), contains)
    else:
        # 1-2 characters have no usable trigrams: prefix match only
        matches = prefix

    score = (
        func.similarity(title, cast(query, Text))
        + case((contains, 5), else_=0)
        + case((prefix, 3), else_=0)
    )
    popularity = Movie.imdb_votes.desc().nulls_last()

    top = (
        select(Movie.id.label('movie_id'), score.label('score'), Movie.imdb_votes.label('votes'))
        .where(matches)
        .order_by(score.desc(), popularity, Movie.id)
        .limit(SEARCH_MAX_RESULTS)
        .subquery()
    )
    return (
        select(Movie)
        .join(top, Movie.id == top.c.movie_id)
        .order_by(top.c.score.desc(), top.c.votes.desc().nulls_last(), top.c.movie_id)
    )
