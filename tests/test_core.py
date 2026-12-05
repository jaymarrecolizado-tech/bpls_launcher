"""Core tests: vault encryption, storage, import/export. No GUI needed."""
import csv
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.importer import export_csv, export_xlsx, import_file, write_template, write_wide_template
from app.models import LoginRecord
from app.store import Vault
from app.vault import VaultError, WrongPassword


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="pl-core-")
    path = os.path.join(tmp, "vault.plv")

    # -- vault: create, reopen, wrong password, tamper -------------------
    assert not Vault.exists(path)
    vault = Vault.create(path, "correct horse battery")
    vault.add(LoginRecord(name="BPLO Portal", link="bplo.example.gov",
                          category="BPLO", username="juan", password="pw1"))
    vault.add(LoginRecord(name="Treasury", link="https://treasury.example.gov",
                          category="Treasury"))

    reopened = Vault.open(path, "correct horse battery")
    assert len(reopened.records) == 2
    assert reopened.records[0].password == "pw1"

    try:
        Vault.open(path, "wrong password")
        raise AssertionError("wrong password was accepted")
    except WrongPassword:
        pass

    document = json.load(open(path, encoding="utf-8"))
    document["ciphertext_b64"] = document["ciphertext_b64"][:-4] + "AAAA"
    tampered = os.path.join(tmp, "tampered.plv")
    json.dump(document, open(tampered, "w", encoding="utf-8"))
    try:
        Vault.open(tampered, "correct horse battery")
        raise AssertionError("tampered vault opened")
    except (WrongPassword, VaultError):
        pass

    # lock() must leave nothing readable in memory
    reopened.lock()
    assert reopened.records == []

    # -- import: messy real-world headers ---------------------------------
    messy = os.path.join(tmp, "messy.csv")
    with open(messy, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write("Portal,URL,User,Pass,Remarks\r\n")
        fh.write("BPLO,bplo.gov.ph,juan@x.com,pw1,city hall\r\n")
        fh.write(",,\r\n")  # blank row must be skipped
        fh.write("Treasury,treasury.gov.ph,maria,pw2,\r\n")
    records = import_file(messy)
    assert len(records) == 2, f"expected 2 records, got {len(records)}"
    assert records[0].link == "https://bplo.gov.ph"
    assert records[0].username == "juan@x.com"
    assert records[0].notes == "city hall"
    assert records[1].name == "Treasury"  # "Portal" is the name column here
    assert records[1].category == ""

    # -- template round-trip (BPLO + Treasury with creds, Level 2 link-only) --
    template = os.path.join(tmp, "template.csv")
    write_template(template)
    back = import_file(template)
    assert len(back) == 3, f"expected 3 template rows, got {len(back)}"
    assert back[0].category == "BPLO" and back[0].username and back[0].password
    assert back[1].category == "Treasury" and back[1].username and back[1].password
    assert back[2].category == "Level 2 Support"
    assert not back[2].username and not back[2].password  # link-only by design

    # -- wide municipality format (the user's existing spreadsheet) --------
    wide = os.path.join(tmp, "municipalities.csv")
    with open(wide, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Municipality", "Province",
                         "URL for Renewal Period\n(auto-populated)",
                         "ADMIN UserName", "ADMIN Password",
                         "BPLO UserName", "BPLO Password", "TREASURY ",
                         "TREASURY Password", "Level 2 Link"])
        writer.writerow(["Piat", "Cagayan",
                         "https://renewal.example.gov.ph/piat",
                         "adm-piat", "apw", "bplo-piat", "bpw", "tre-piat", "tpw",
                         "https://support.example.gov.ph/console"])
        writer.writerow(["Santa Ana", "Cagayan", "",
                         "adm-sa", "apw2", "bplo-sa", "bpw2", "tre-sa", "tpw2", ""])
        writer.writerow(["", "", "", "x", "y", "z"])  # no municipality: skipped
    records = import_file(wide)
    assert len(records) == 8, f"expected 8 logins (4+4), got {len(records)}"
    by_name = {r.name: r for r in records}
    # a provided renewal URL wins for Admin/BPLO/Treasury
    assert by_name["Piat - BPLO"].link == "https://renewal.example.gov.ph/piat"
    assert by_name["Piat - Admin"].link == "https://renewal.example.gov.ph/piat"
    assert by_name["Piat - Treasury"].link == "https://renewal.example.gov.ph/piat"
    assert by_name["Piat - BPLO"].username == "bplo-piat"
    assert by_name["Piat - Treasury"].username == "tre-piat"
    assert by_name["Piat - Level 2"].link == "https://support.example.gov.ph/console"
    assert by_name["Piat - BPLO"].municipality == "Piat"
    assert by_name["Piat - Treasury"].province == "Cagayan"
    assert by_name["Piat - Level 2"].municipality == "Piat"
    # an empty URL falls back to the slug-built portal link
    fallback = "https://bpbc.ibpls.com/santaanacagayan/login"
    assert by_name["Santa Ana - BPLO"].link == fallback
    assert by_name["Santa Ana - Admin"].link == fallback
    assert by_name["Santa Ana - Treasury"].password == "tpw2"
    # Level 2 is ALWAYS created, even without a link (button shows disabled)
    santa_l2 = by_name["Santa Ana - Level 2"]
    assert santa_l2.link == "" and not santa_l2.username and not santa_l2.password
    assert santa_l2.municipality == "Santa Ana"

    # long-format round-trip keeps municipality and province
    long_back = os.path.join(tmp, "long-back.csv")
    export_csv(records, long_back)
    reread = import_file(long_back)
    assert len(reread) == 8
    assert reread[0].municipality == "Piat" and reread[0].province == "Cagayan"

    # -- wide template round-trip -----------------------------------------
    wide_tpl = os.path.join(tmp, "wide-template.csv")
    write_wide_template(wide_tpl)
    back = import_file(wide_tpl)
    assert len(back) == 4
    assert back[1].link == "https://bpbc.ibpls.com/piatcagayan/login"

    # -- xlsx round-trip ---------------------------------------------------
    xlsx = os.path.join(tmp, "logins.xlsx")
    export_xlsx(reopened_records(), xlsx)
    from_xlsx = import_file(xlsx)
    assert len(from_xlsx) == 2
    assert from_xlsx[0].password == "pw1"
    assert from_xlsx[1].name == "Treasury"

    # -- import error when no recognizable columns --------------------------
    bad = os.path.join(tmp, "bad.csv")
    with open(bad, "w", encoding="utf-8", newline="") as fh:
        fh.write("a,b,c\r\n1,2,3\r\n")
    try:
        import_file(bad)
        raise AssertionError("import accepted a file with no Name/Link column")
    except ValueError:
        pass

    # -- v1 vault documents still open (and migrate to v2 on save) ----------
    import base64 as _b64

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM as _AESGCM

    from app.vault import derive_key as _derive
    legacy_salt = os.urandom(16)
    legacy_kdf = {"time_cost": 1, "memory_cost_kib": 1024, "parallelism": 1}
    legacy_key = _derive("legacy-pw", legacy_salt, legacy_kdf)
    legacy_nonce = os.urandom(12)
    legacy_doc = {
        "format": "portal-launcher-vault", "version": 1,
        "kdf": {"type": "argon2id",
                "salt_b64": _b64.b64encode(legacy_salt).decode(),
                "time_cost": 1, "memory_cost_kib": 1024, "parallelism": 1},
        "nonce_b64": _b64.b64encode(legacy_nonce).decode(),
        "ciphertext_b64": _b64.b64encode(_AESGCM(legacy_key).encrypt(
            legacy_nonce, json.dumps({"records": []}).encode(), None)).decode(),
    }
    legacy_path = os.path.join(tmp, "legacy.plv")
    json.dump(legacy_doc, open(legacy_path, "w", encoding="utf-8"))
    legacy = Vault.open(legacy_path, "legacy-pw")  # stored low-cost KDF params honored
    legacy.add(LoginRecord(name="Migrated", link="https://x.gov.ph"))
    assert json.load(open(legacy_path, encoding="utf-8"))["version"] == 2
    assert Vault.open(legacy_path, "legacy-pw").records[0].name == "Migrated"

    # -- v2 header tampering is detected (KDF params are authenticated) -----
    header_doc = json.load(open(legacy_path, encoding="utf-8"))
    header_doc["kdf"]["time_cost"] = 2  # legacy vault stored 1; stored params now bound by AAD
    header_path = os.path.join(tmp, "header-tampered.plv")
    json.dump(header_doc, open(header_path, "w", encoding="utf-8"))
    try:
        Vault.open(header_path, "legacy-pw")
        raise AssertionError("tampered KDF header was accepted")
    except (WrongPassword, VaultError):
        pass

    # -- damaged main file recovers from the .bak backup --------------------
    backup_path = os.path.join(tmp, "backup.plv")
    backup_vault = Vault.create(backup_path, "backup-pw")
    backup_vault.add(LoginRecord(name="Kept", link="https://kept.gov.ph"))
    backup_vault.add(LoginRecord(name="Lost", link="https://lost.gov.ph"))
    open(backup_path, "w", encoding="utf-8").write("{not json")
    recovered = Vault.open(backup_path, "backup-pw")
    assert [r.name for r in recovered.records] == ["Kept"]
    try:
        open(backup_path, "w", encoding="utf-8").write("{not json")
        Vault.open(backup_path, "wrong-pw")  # damaged + wrong pw: wrong pw must not magic-open .bak? (damaged raises VaultError)
        raise AssertionError("damaged vault with wrong password opened")
    except (WrongPassword, VaultError):
        pass

    # -- change master password ----------------------------------------------
    pw_path = os.path.join(tmp, "changepw.plv")
    pw_vault = Vault.create(pw_path, "old-password-1")
    pw_vault.add(LoginRecord(name="Guarded", link="https://g.gov.ph", password="s3cret"))
    try:
        pw_vault.change_password("not-the-old-one", "new-password-2")
        raise AssertionError("password change accepted a wrong current password")
    except WrongPassword:
        pass
    pw_vault.change_password("old-password-1", "new-password-2")
    try:
        Vault.open(pw_path, "old-password-1")
        raise AssertionError("old password still opens the vault after change")
    except WrongPassword:
        pass
    assert Vault.open(pw_path, "new-password-2").records[0].password == "s3cret"

    # -- lock() drops the cached key too --------------------------------------
    locked = Vault.open(pw_path, "new-password-2")
    locked.lock()
    assert locked._key == b"" and locked._password == "" and locked.records == []

    # -- slug building strips accents and punctuation --------------------------
    accented = os.path.join(tmp, "accented.csv")
    with open(accented, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Municipality", "Province", "BPLO UserName", "BPLO Password"])
        writer.writerow(["San José", "Cagayan", "u", "p"])
    accented_records = import_file(accented)
    assert accented_records[0].link == "https://bpbc.ibpls.com/sanjosecagayan/login"

    print("CORE TESTS PASS")


def reopened_records():
    return [
        LoginRecord(name="BPLO Portal", link="https://bplo.gov.ph",
                    category="BPLO", username="juan@x.com", password="pw1"),
        LoginRecord(name="Treasury", link="https://treasury.gov.ph",
                    category="Treasury", username="maria", password="pw2"),
    ]


if __name__ == "__main__":
    main()
