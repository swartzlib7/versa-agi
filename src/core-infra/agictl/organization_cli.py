"""`agictl organization` command group (Deliverable D9).

Top-level group chosen by the Primary User: ``agictl organization <entity> <action>``.
Entities and their columns come from :data:`organization_store.ENTITIES`, so the
add / get / list / update / upsert commands are generated consistently from one
source of truth rather than hand-copied per entity.

Money options are plain integers (cents, D1); the store passes them through
unchanged. Effectful commands emit the standard agictl JSON envelope via
``json_response``; read commands print a JSON ``{"success": true, ...}`` payload
so agents and scripts can parse them.

Times (state_time_display.md §1 rule 10): ``created_at`` and ``updated_at`` are
shown in local time with the zone name. The calendar dates of a record (issue,
due, paid, expiry, transaction date) are never shifted. ``--stored`` prints the
row as stored, for a script that reads those two fields.
"""

from __future__ import annotations

import json
import os
import sys

import click

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import organization_store as store  # noqa: E402
import organization_demo as demo  # noqa: E402
import local_time  # noqa: E402

# The stored UTC times in an Organization row. Not local_time.TIME_FIELDS: that
# set holds `due_date`, which here is an invoice's calendar date.
ROW_TIME_FIELDS = frozenset({"created_at", "updated_at"})
_STORED_HELP = "Print created_at / updated_at as stored (UTC), for a script."


def _shown(rows, stored: bool):
    """Rows as printed: the two time fields local, unless the caller asked for stored values."""
    return rows if stored else local_time.localize(rows, fields=ROW_TIME_FIELDS)


def _field_options(entity: str):
    """Build the list of click.option decorators for an entity's columns."""
    s = store.spec(entity)
    decorators = []
    for col in s["columns"]:
        flag = "--" + col.replace("_", "-")
        if col in s["money"]:
            dec = click.option(flag, type=int, default=None,
                               help="integer cents")
        elif col in s["int"] or col in s.get("bool", []):
            dec = click.option(flag, type=int, default=None)
        elif col in s["real"]:
            dec = click.option(flag, type=float, default=None)
        else:
            dec = click.option(flag, default=None)
        decorators.append(dec)
    if entity in SECRET_FIELD:
        # A command line is written to the system log by sudo and can be read by
        # every account while the command runs: a secret comes on standard input.
        column = SECRET_FIELD[entity]
        decorators.append(click.option(
            "--" + column + "-stdin", column + "_stdin", is_flag=True,
            help=f"Read --{column} from standard input, so a secret is not on the command line"))
    return decorators


# The field of an entity that holds secrets (a credential's settings, as JSON).
SECRET_FIELD = {"credential": "configuration"}
HIDDEN = "[hidden]"
# A setting is a secret when its name, case and separators set aside, holds one of these.
_SECRET_NAME_PARTS = ("pass", "pwd", "secret", "token", "key", "authorization", "cookie", "credential")
_SECRET_HELP = ("Print the secret values as stored. For a program that signs in with them: "
                "without it each secret value reads [hidden]")


def _is_secret_name(name) -> bool:
    plain = "".join(ch for ch in str(name).lower() if ch.isalnum())
    return any(part in plain for part in _SECRET_NAME_PARTS)


def _hide_all(value):
    """Every value below a secret name, hidden. An empty value stays empty."""
    if isinstance(value, dict):
        return {k: _hide_all(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_hide_all(v) for v in value]
    return value if value in ("", None) else HIDDEN


def _hide_in(value):
    if isinstance(value, dict):
        return {k: (_hide_all(v) if _is_secret_name(k) else _hide_in(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_hide_in(v) for v in value]
    return value


def hide_secrets(stored):
    """A stored secret field as it is printed: (text, whether anything was hidden).

    The field holds a JSON object. Text that is not one is hidden whole: its
    parts cannot be told apart.
    """
    if stored in ("", None):
        return stored, False
    try:
        settings = json.loads(stored) if isinstance(stored, str) else stored
    except ValueError:
        settings = None
    if not isinstance(settings, dict):
        return HIDDEN, True
    shown = _hide_in(settings)
    return json.dumps(shown), shown != settings


def _without_secrets(entity: str, row: dict):
    """(row as printed, whether a secret was hidden). Rows of other entities are returned as they are."""
    column = SECRET_FIELD.get(entity)
    if not column or column not in row:
        return row, False
    shown, hidden = hide_secrets(row[column])
    return {**row, column: shown}, hidden


def _fields_given(entity: str, kwargs: dict):
    """The fields a command was given, the secret field read from standard input when asked.

    Returns (fields, error).
    """
    column = SECRET_FIELD.get(entity)
    from_stdin = bool(kwargs.pop(column + "_stdin", False)) if column else False
    fields = {k: v for k, v in kwargs.items() if v is not None}
    if from_stdin:
        if column in fields:
            return fields, f"Give --{column} or --{column}-stdin, not both."
        fields[column] = sys.stdin.read().strip()
    return fields, ""


def _apply(decorators, fn):
    for dec in reversed(decorators):
        fn = dec(fn)
    return fn


def register(cli, *, json_response):
    """Attach the `organization` group to the root agictl `cli`."""

    @cli.group("organization")
    def organization():
        """Organization domain — orgs, products, invoices, estimates,
        transactions, and the integration exchange. Money is integer cents."""
        pass

    for entity in store.entity_names():
        _attach(organization, entity, json_response)

    _attach_demo(organization, json_response)


def _attach_demo(organization, json_response):
    """Demo dataset commands for activation showcase (seed/clear/status)."""

    @organization.group("demo")
    def demo_grp():
        """Sample data for exploring the Organization feature after activation.
        Safe: clear only ever wipes a pure-demo database."""
        pass

    @demo_grp.command("seed")
    def demo_seed():
        """Populate a clean database with a full demo dataset."""
        try:
            result = demo.seed()
        except demo.DemoError as e:
            return json_response(False, error=str(e), code="demo_refused")
        return json_response(True, action="seeded", **result)

    @demo_grp.command("clear")
    def demo_clear():
        """Remove all demo data (refuses if any real data is present)."""
        try:
            result = demo.clear()
        except demo.DemoError as e:
            return json_response(False, error=str(e), code="demo_refused")
        return json_response(True, action="cleared", **result)

    @demo_grp.command("status")
    def demo_status():
        """Report whether demo data is present."""
        import json as _json
        print(_json.dumps({"success": True, **demo.status()}))
        return True


def _attach(organization, entity: str, json_response):
    spec = store.spec(entity)
    grp = organization.group(entity)(lambda: None)
    grp.help = f"Manage {spec['table']}."

    # ── add ──
    def add(**kwargs):
        fields, problem = _fields_given(entity, kwargs)
        if problem:
            return json_response(False, error=problem, code="bad_options")
        try:
            row_id = store.insert(entity, fields)
        except store.OrganizationStoreError as e:
            return json_response(False, error=str(e), code=e.code)
        return json_response(True, entity=entity, id=row_id, action="created")
    add.__name__ = f"{entity}_add"
    add = _apply(_field_options(entity), add)
    grp.command("add")(add)

    # ── get <id> ──
    def get(row_id, stored, secret=False):
        row = store.get(entity, row_id)
        if row is None:
            return json_response(False, error=f"{entity} {row_id} not found",
                                 code="not_found")
        reply = {"success": True}
        if not secret:
            # One record's secrets are printed only when asked for; a list never prints one.
            row, hidden = _without_secrets(entity, dict(row))
            if hidden:
                reply["secrets_hidden"] = True
        reply["row"] = _shown(row, stored)
        print(json.dumps(reply))
        return True
    get.__name__ = f"{entity}_get"
    if entity in SECRET_FIELD:
        get = click.option("--secret", is_flag=True, help=_SECRET_HELP)(get)
    get = click.option("--stored", is_flag=True, help=_STORED_HELP)(get)
    get = click.argument("row_id", type=int)(get)
    grp.command("get")(get)

    # ── list ──
    @grp.command("list")
    @click.option("--external-id", default=None)
    @click.option("--org-id", type=int, default=None)
    @click.option("--status", default=None)
    @click.option("--limit", type=int, default=100)
    @click.option("--stored", is_flag=True, help=_STORED_HELP)
    def list_cmd(external_id, org_id, status, limit, stored):
        where = {}
        cols = spec["columns"]
        if external_id is not None and "external_id" in cols:
            where["external_id"] = external_id
        if org_id is not None and "org_id" in cols:
            where["org_id"] = org_id
        if status is not None and "status" in cols:
            where["status"] = status
        try:
            rows = store.list_rows(entity, where=where or None, limit=limit)
        except store.OrganizationStoreError as e:
            return json_response(False, error=str(e), code=e.code)
        rows = [_without_secrets(entity, dict(row))[0] for row in rows]
        print(json.dumps({"success": True, "count": len(rows), "rows": _shown(rows, stored)}))
        return True

    # ── update <id> ──
    def update(row_id, **kwargs):
        fields, problem = _fields_given(entity, kwargs)
        if problem:
            return json_response(False, error=problem, code="bad_options")
        if not fields:
            return json_response(False, error="No fields to update",
                                 code="empty_update")
        try:
            changed = store.update(entity, row_id, fields)
        except store.OrganizationStoreError as e:
            return json_response(False, error=str(e), code=e.code)
        if not changed:
            return json_response(False, error=f"{entity} {row_id} not found",
                                 code="not_found")
        return json_response(True, entity=entity, id=row_id, action="updated")
    update.__name__ = f"{entity}_update"
    update = _apply(_field_options(entity), update)
    update = click.argument("row_id", type=int)(update)
    grp.command("update")(update)

    # ── upsert (external_id entities only) ──
    if spec["external_id"]:
        def upsert(**kwargs):
            fields, problem = _fields_given(entity, kwargs)
            if problem:
                return json_response(False, error=problem, code="bad_options")
            try:
                row_id, created = store.upsert(entity, fields)
            except store.OrganizationStoreError as e:
                return json_response(False, error=str(e), code=e.code)
            return json_response(True, entity=entity, id=row_id,
                                 action="created" if created else "updated")
        upsert.__name__ = f"{entity}_upsert"
        upsert = _apply(_field_options(entity), upsert)
        grp.command("upsert")(upsert)

    # ── delete <id> ──
    @grp.command("delete")
    @click.argument("row_id", type=int)
    def delete(row_id):
        try:
            removed = store.delete(entity, row_id)
        except store.OrganizationStoreError as e:
            return json_response(False, error=str(e), code=e.code)
        if not removed:
            return json_response(False, error=f"{entity} {row_id} not found",
                                 code="not_found")
        return json_response(True, entity=entity, id=row_id, action="deleted")

