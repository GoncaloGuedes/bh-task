"""ISO-2 → human-readable country name. Bundled to avoid a runtime dependency on `pycountry`."""

ISO2_TO_NAME: dict[str, str] = {
    "AT": "Austria",
    "BE": "Belgium",
    "CZ": "Czech Republic",
    "DE": "Germany",
    "EE": "Estonia",
    "FR": "France",
    "IT": "Italy",
    "LU": "Luxembourg",
    "NL": "Netherlands",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "SE": "Sweden",
    "SI": "Slovenia",
    "SK": "Slovakia",
}


def country_name(code: str | None) -> str | None:
    if code is None:
        return None
    return ISO2_TO_NAME.get(code, code)
