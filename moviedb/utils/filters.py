

def tmdb_image(path, size='w500'):
    """Full TMDb image URL. Cards use a smaller size (e.g. 'w342'); the detail page keeps w500."""
    if not path:
        return ""
    return f"https://image.tmdb.org/t/p/{size}{path}"
