"""Birden fazla modülde kullanılan küçük ortak yardımcılar."""

FLOOR_MARKERS = frozenset({"1.", "2.", "3.", "4.", "5.", "zemin", "giriş", "bodrum", "asma"})


def normalize_zone_name(zone_name: str) -> str:
    """Bölge adındaki baş/son boşlukları siler ve ardışık boşlukları tek boşluğa indirir."""
    return " ".join(zone_name.split())


def parse_building_floor(zone_name: str) -> tuple[str, str]:
    """Bölge adından bina ve katı çıkarır; bulunmayan katı Bilinmiyor sayar."""
    parts = zone_name.split()
    building = parts[0] if parts else "Bilinmiyor"
    floor = "Bilinmiyor"

    for index, part in enumerate(parts):
        if part.casefold() in FLOOR_MARKERS:
            building = " ".join(parts[:index]) or "Bilinmiyor"
            marker = {"bodrum": "Bodrum", "asma": "Asma"}.get(part.casefold(), part)
            floor = f"{marker} Kat"
            break

    return building, floor
