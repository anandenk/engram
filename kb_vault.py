"""Project a KB vault into Engram's local, read-only memory map."""

import stat
from datetime import date
from tempfile import NamedTemporaryFile


# Display thresholds from the KB decay policy. Saved scores and statuses are
# authoritative, including the pinned exception and the persisted archive timer.
CUTOFFS = {"active": 0.50, "cooling": 0.30, "archive": 0.15}
ARCHIVE_DAYS = 60
KINDS = ("memory", "state", "themes")


def _text(fields, name):
    value = fields.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or invalid {name}")
    return value


def _links(fields, name, *, typed=False):
    values = fields.get(name)
    if not isinstance(values, list):
        raise ValueError(f"{name} must be a list")
    targets = values
    if typed:
        targets = [value.get("to") if isinstance(value, dict) else None for value in values]
    if any(not isinstance(target, str) for target in targets):
        raise ValueError(f"{name} must contain record IDs")
    return sorted(set(targets))


def _memory(fields, body, path, today, valid_date):
    scores = {key: fields.get(key) for key in ("importance", "strength")}
    for name, score in scores.items():
        if type(score) not in (int, float) or not 0 <= score <= 1:
            raise ValueError(f"{name} must be a number between 0 and 1")
    pinned = fields.get("pinned")
    if type(pinned) is not bool:
        raise ValueError("pinned must be a boolean")
    if fields["status"] not in ("active", "cooling", "fading"):
        raise ValueError("invalid memory status")
    activity = [fields.get(name) for name in ("created", "last_used", "last_mentioned")]
    low_since = fields.get("low_since")
    if not valid_date(activity[0]) or any(
        value is not None and not valid_date(value) for value in [*activity, low_since]
    ):
        raise ValueError("invalid memory date")

    archived = path.parts[:2] == ("memory", "_archive")
    days = None
    if low_since is not None and not pinned and not archived:
        days = max(0, (today - date.fromisoformat(low_since)).days)
    return {
        **scores,
        "pinned": pinned,
        "archived": archived,
        "activity": max(value for value in activity if value is not None),
        "lowDays": days,
        "body": body.strip(),
        "links": _links(fields, "links", typed=True),
    }


def load_snapshot(vault, today):
    try:
        from kb.vault_files import read_record, valid_date, valid_id, vault_files, vault_root_error
    except ImportError as exc:
        raise ValueError("Run --kb-vault with the Python environment where kb-app is installed.") from exc

    if error := vault_root_error(vault):
        raise ValueError(error)
    if not (vault / "memory").is_dir():
        raise ValueError("The KB vault must contain a memory directory.")
    errors = []
    records = {}
    for path in sorted(vault_files(vault, errors)):
        kind = path.parts[0]
        if kind not in KINDS or path.suffix.lower() != ".md":
            continue
        try:
            fields, body = read_record(vault / path)
            key = fields.get("id")
            if not valid_id(kind, key) or key in records:
                raise ValueError("invalid or duplicate record ID")
            record = {
                "id": key, "kind": kind,
                "title": _text(fields, "title"), "status": _text(fields, "status"),
            }
            if kind == "memory":
                record.update(_memory(fields, body, path, today, valid_date))
            elif kind == "state":
                due = fields.get("due")
                if due is not None and not valid_date(due):
                    raise ValueError("due must be an ISO date")
                record.update(tracker=_text(fields, "tracker"), due=due, links=_links(fields, "links"))
            else:
                record["links"] = _links(fields, "members")
            records[key] = record
        except (OSError, ValueError, RecursionError) as exc:
            errors.append(f"{path}: {exc}")
    if errors:
        raise ValueError("\n".join(errors))

    memories = [record for record in records.values() if record["kind"] == "memory"]
    memory_ids = {record["id"] for record in memories}
    outgoing = {target for record in memories for target in record["links"]}
    related = [
        record for key, record in records.items()
        if key not in memory_ids and (key in outgoing or memory_ids.intersection(record["links"]))
    ]
    included = memory_ids | {record["id"] for record in related}
    for record in [*memories, *related]:
        record["links"] = [key for key in record["links"] if key in included and key != record["id"]]

    def sort_key(record):
        return record["title"].casefold(), record["id"]

    config = {
        "title": "KB Vault",
        "today": today.isoformat(),
        "cutoffs": CUTOFFS,
        "archiveDays": ARCHIVE_DAYS,
    }
    return config, {
        "memories": sorted(memories, key=sort_key),
        "related": sorted(related, key=sort_key),
    }


def write_snapshot(vault, out, html):
    """Write a private snapshot atomically and leave an identical file alone."""
    if out.resolve().is_relative_to(vault.resolve()):
        raise ValueError("Choose an output path outside the KB vault.")
    data = html.encode("utf-8")
    try:
        mode = out.lstat().st_mode
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(mode):
            raise ValueError("The KB snapshot output must be a regular file.")
        if not mode & 0o077 and out.read_bytes() == data:
            return

    with NamedTemporaryFile(dir=out.parent, delete=False) as output:
        temporary = out.parent / output.name
        try:
            output.write(data)
            output.close()
            temporary.replace(out)
        finally:
            temporary.unlink(missing_ok=True)
