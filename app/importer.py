"""CSV / Excel import and export with automatic column matching."""
from __future__ import annotations

import csv
import os
import re
import unicodedata

from .models import LoginRecord

COLUMNS = ["name", "category", "municipality", "province", "link",
           "username", "password", "notes"]

# Portal used by BPLO/Treasury/Admin logins; the municipality + province name
# forms the URL slug (verified against the user's sample: Piat + Cagayan).
PORTAL_URL_TEMPLATE = "https://bpbc.ibpls.com/{slug}/login"

_HEADER_ALIASES: dict[str, list[str]] = {
    "name": ["name", "label", "title", "portal", "portal name", "account name", "entry"],
    "category": ["category", "type", "group", "system", "office", "department"],
    "municipality": ["municipality", "city", "town", "lgu"],
    "province": ["province", "region", "district"],
    "link": ["link", "url", "website", "web site", "web address", "address", "site", "portal link"],
    "username": ["username", "user name", "user", "email", "e-mail", "login", "account", "account id"],
    "password": ["password", "pass", "pwd", "passcode"],
    "notes": ["notes", "note", "remarks", "comment", "comments", "description", "details"],
}


def _normalize(text: str) -> str:
    return "".join(ch for ch in (text or "").lower() if ch.isalnum())


def _match_columns(headers: list[str]) -> dict[str, int]:
    normalized = [_normalize(h) for h in headers]
    mapping: dict[str, int] = {}
    # Pass 1: exact alias match.
    for field_name, aliases in _HEADER_ALIASES.items():
        for alias in aliases:
            key = _normalize(alias)
            for idx, head in enumerate(normalized):
                if head == key and idx not in mapping.values():
                    mapping[field_name] = idx
                    break
            if field_name in mapping:
                break
    # Pass 2: substring match for anything still unmapped.
    for field_name, aliases in _HEADER_ALIASES.items():
        if field_name in mapping:
            continue
        for alias in aliases:
            key = _normalize(alias)
            for idx, head in enumerate(normalized):
                if head and key in head and idx not in mapping.values():
                    mapping[field_name] = idx
                    break
            if field_name in mapping:
                break
    return mapping


def _normalize_link(link: str) -> str:
    link = (link or "").strip()
    if link and "://" not in link and ("." in link or link.startswith("localhost")):
        return "https://" + link
    return link


def _record_from_row(mapping: dict[str, int], row: list[str]) -> LoginRecord | None:
    def cell(field_name: str) -> str:
        idx = mapping.get(field_name)
        if idx is None or idx >= len(row):
            return ""
        return str(row[idx] or "").strip()

    name = cell("name")
    link = _normalize_link(cell("link"))
    if not name and link:
        name = link
    if not name and not link:
        return None
    return LoginRecord(
        name=name,
        link=link,
        category=cell("category"),
        username=cell("username"),
        password=cell("password"),
        notes=cell("notes"),
        municipality=cell("municipality"),
        province=cell("province"),
    )


def _rows_from_file(path: str) -> list[list[str]]:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        return _rows_from_xlsx(path)
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.reader(fh))


def _rows_from_xlsx(path: str) -> list[list[str]]:
    from openpyxl import load_workbook  # lazy: only needed for Excel files

    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook.active
    rows = [
        [("" if cell is None else str(cell)) for cell in row]
        for row in sheet.iter_rows(values_only=True)
    ]
    workbook.close()
    while rows and not any(str(c).strip() for c in rows[-1]):
        rows.pop()
    return rows


def _records_from_rows(rows: list[list[str]]) -> list[LoginRecord]:
    if not rows:
        return []
    if _is_wide_format(rows[0]):
        return _records_from_wide(rows)
    mapping = _match_columns(rows[0])
    if "name" not in mapping and "link" not in mapping:
        raise ValueError(
            "Could not find a Name or Link column. Expected headers like: "
            + ", ".join(c.capitalize() for c in COLUMNS)
        )
    records: list[LoginRecord] = []
    for row in rows[1:]:
        if not any(str(c or "").strip() for c in row):
            continue
        record = _record_from_row(mapping, row)
        if record:
            records.append(record)
    return records


def import_file(path: str) -> list[LoginRecord]:
    return _records_from_rows(_rows_from_file(path))


# -- wide format: one row per municipality, credential sets across columns ----
# Headers seen in the wild:
#   Municipality | Province | URL for Renewal Period (auto-populated) |
#   ADMIN UserName | ADMIN Password | BPLO UserName | BPLO Password |
#   TREASURY | TREASURY Password | Level 2 Link


def _is_wide_format(headers: list[str]) -> bool:
    normalized = [_normalize(h) for h in headers]
    has_municipality = any("municipality" in h for h in normalized)
    has_credential_sets = any(
        key in h for h in normalized for key in ("admin", "bplo", "treasury"))
    return has_municipality and has_credential_sets


def _classify_wide(headers: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for idx, header in enumerate(headers):
        h = _normalize(header)
        if not h:
            continue
        if "municipality" in h:
            cols["municipality"] = idx
        elif "province" in h:
            cols["province"] = idx
        elif "url" in h or "renewal" in h:
            # "URL for Renewal Period (auto-populated)" - the actual login link
            # for Admin/BPLO/Treasury; empty falls back to the slug-built URL.
            cols["portal_url"] = idx
        elif "level" in h:  # "Level 2 Link"
            cols["level2_link"] = idx
        elif "admin" in h:
            cols["admin_password" if "pass" in h else "admin_username"] = idx
        elif "bplo" in h:
            cols["bplo_password" if "pass" in h else "bplo_username"] = idx
        elif "treasury" in h:
            cols["treasury_password" if "pass" in h else "treasury_username"] = idx
    return cols


def _records_from_wide(rows: list[list[str]]) -> list[LoginRecord]:
    cols = _classify_wide(rows[0])
    records: list[LoginRecord] = []

    def cell(row: list[str], key: str) -> str:
        idx = cols.get(key)
        if idx is None or idx >= len(row):
            return ""
        return str(row[idx] or "").strip()

    for row in rows[1:]:
        if not any(str(c or "").strip() for c in row):
            continue
        municipality = cell(row, "municipality")
        if not municipality:
            continue
        province = cell(row, "province")
        # "San José" + "Cagayan" -> "sanjosecagayan": drop accents/punctuation/spaces.
        slug = re.sub(r"[^a-z0-9]", "", unicodedata.normalize(
            "NFKD", municipality + province).encode("ascii", "ignore").decode().lower())
        # Use the provided renewal-period URL when present; otherwise build
        # the standard portal link from the municipality name.
        provided_url = _normalize_link(cell(row, "portal_url"))
        portal = provided_url or PORTAL_URL_TEMPLATE.format(slug=slug)
        location = ", ".join(part for part in (municipality, province) if part)

        for category, username_key, password_key in (
            ("Admin", "admin_username", "admin_password"),
            ("BPLO", "bplo_username", "bplo_password"),
            ("Treasury", "treasury_username", "treasury_password"),
        ):
            username = cell(row, username_key)
            password = cell(row, password_key)
            if not username and not password:
                continue
            records.append(LoginRecord(
                name=f"{municipality} - {category}",
                category=category,
                link=portal,
                username=username,
                password=password,
                notes=location,
                municipality=municipality,
                province=province,
            ))

        # Always create the Level 2 entry so its button shows on the row;
        # with no link yet it renders disabled until one is filled in.
        records.append(LoginRecord(
            name=f"{municipality} - Level 2",
            category="Level 2 Support",
            link=_normalize_link(cell(row, "level2_link")),
            notes=location,
            municipality=municipality,
            province=province,
        ))
    return records


def export_xlsx(records: list[LoginRecord], path: str) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Logins"
    sheet.append([c.capitalize() for c in COLUMNS])
    for r in records:
        sheet.append([r.name, r.category, r.municipality, r.province, r.link,
                      r.username, r.password, r.notes])
    workbook.save(path)


def export_csv(records: list[LoginRecord], path: str) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([c.capitalize() for c in COLUMNS])
        for r in records:
            writer.writerow([r.name, r.category, r.municipality, r.province, r.link,
                             r.username, r.password, r.notes])


def write_template(path: str) -> None:
    """The import template: one example row per login shape.

    BPLO and Treasury rows need a link plus username and password; a Level 2
    row needs only its link - it opens without typing anything.
    """
    samples = [
        LoginRecord(
            name="BPLO - City Hall",
            category="BPLO",
            link="https://bpbc.ibpls.com/piatcagayan/login",
            username="your-bplo-username",
            password="change-me",
            notes="Needs link, username and password",
        ),
        LoginRecord(
            name="Treasury Portal",
            category="Treasury",
            link="https://bpbc.ibpls.com/piatcagayan/login",
            username="your-treasury-username",
            password="change-me",
            notes="Needs link, username and password",
        ),
        LoginRecord(
            name="Level 2 Support Console",
            category="Level 2 Support",
            link="https://support.example.gov.ph/console",
            notes="Link only - opens without typing anything",
        ),
    ]
    export_csv(samples, path)


def write_wide_template(path: str) -> None:
    """The municipality template: one row per LGU with its credential sets.

    Matches the user's existing spreadsheet headers (including the empty
    spacer column). Each row expands into Admin, BPLO, Treasury and Level 2
    logins on import; the portal link is built from Municipality + Province.
    """
    headers = [
        "Municipality", "Province", "URL for Renewal Period (auto-populated)",
        "ADMIN UserName", "ADMIN Password",
        "BPLO UserName", "BPLO Password", "TREASURY", "TREASURY Password",
        "Level 2 Link",
    ]
    sample = [
        "Piat", "Cagayan", "https://bpbc.ibpls.com/piatcagayan/login",
        "admin-piat", "change-me", "bplo-piat", "change-me",
        "treasury-piat", "change-me",
        "https://support.example.gov.ph/console",
    ]
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerow(sample)
