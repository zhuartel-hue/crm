"""Kraje (kod ISO 3166-1 alfa-2, jak w KSeF KodKraju i u kurierow) z polskimi nazwami do list wyboru."""

COUNTRIES: dict[str, str] = {
    "PL": "Polska", "DE": "Niemcy", "CZ": "Czechy", "SK": "Słowacja", "LT": "Litwa", "LV": "Łotwa", "EE": "Estonia",
    "UA": "Ukraina", "BY": "Białoruś", "AT": "Austria", "BE": "Belgia", "BG": "Bułgaria", "HR": "Chorwacja",
    "CY": "Cypr", "DK": "Dania", "FI": "Finlandia", "FR": "Francja", "GR": "Grecja", "ES": "Hiszpania",
    "NL": "Holandia", "IE": "Irlandia", "LU": "Luksemburg", "MT": "Malta", "PT": "Portugalia", "RO": "Rumunia",
    "SI": "Słowenia", "SE": "Szwecja", "HU": "Węgry", "IT": "Włochy", "GB": "Wielka Brytania", "NO": "Norwegia",
    "CH": "Szwajcaria", "IS": "Islandia", "LI": "Liechtenstein", "MD": "Mołdawia", "RS": "Serbia", "TR": "Turcja",
    "US": "Stany Zjednoczone", "CA": "Kanada", "CN": "Chiny", "JP": "Japonia", "KR": "Korea Południowa",
    "AE": "Zjednoczone Emiraty Arabskie", "IL": "Izrael", "IN": "Indie", "AU": "Australia",
}


def norm(code: str | None) -> str:
    """Kod kraju: 2 wielkie litery, pusty -> PL."""
    code = (code or "").strip().upper()[:2]
    return code if len(code) == 2 and code.isalpha() else "PL"


def name(code: str | None) -> str:
    c = norm(code)
    return COUNTRIES.get(c, c)
