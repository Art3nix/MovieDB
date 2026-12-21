

def tmdb_image(path, size='w500'):
    """Full TMDb image URL. Cards use a smaller size (e.g. 'w342'); the detail page keeps w500."""
    if not path:
        return ""
    return f"https://image.tmdb.org/t/p/{size}{path}"


def compact_number(value):
    """2343110 -> '2.3M', 12500 -> '13K', 850 -> '850'."""
    if value is None:
        return ""
    value = int(value)
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if value >= 10_000:
        return f"{round(value / 1000)}K"
    if value >= 1_000:
        return f"{value / 1000:.1f}".rstrip("0").rstrip(".") + "K"
    return str(value)
