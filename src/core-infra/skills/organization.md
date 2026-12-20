# Keep business records with `agictl organization`: organizations, products, estimates, invoices, transactions

Not where FEATURE AVAILABILITY in your prompt says Organization is OFF. There the tool does not exist: do not look for another way in, and do not try to switch it on. The Primary User chooses that when they install or update Versa AGi.

In a cycle the tool is `agictl_organization`.

## Rules

- **Money is whole cents.** 45.00 is `4500`. Never a decimal number.
- **An organization is any party:** the Primary User's own company, a customer, a supplier. What it is to the business shows in the invoices, estimates and transactions that name it.
- **Look before you add.** `list` first. A second record for the same party or product is a fault someone has to merge later.
- **Who does what.** The agent with the Accountant role keeps invoices, estimates, expenses, products and the summaries. COA runs any connector to an outside accounting system. A subagent that finds a failed `exchange` row tells COA.
- **Demo data.** `demo clear` is refused when real records exist. Never clear or seed a store that is in use.
- **A credential record holds a secret.** Taking one from the Primary User: "Taking a secret from the owner" in `security_protocol`. `credential list` and `credential get <id>` show a record with each secret as `[hidden]`. `get <id> --secret` prints the secret: it is for a program that signs in, never for you to read or repeat. Store one with your organization tool (`credential add` or `update` with `--configuration '<json>'`): the tool hands the settings over on standard input, so they are not on a command line.

## When Versa - Business Admin is also installed

One system holds the records: the one the Primary User named.

- Until they say Business Admin has taken over, the records are here.
- After a move they asked for, Business Admin holds them: `business_admin_operate`.
- Never keep the same record in both. Not sure which system it is: ask them once.

## Commands

Every entity has the same actions:

```bash
agictl organization <entity> list
agictl organization <entity> get <id>
agictl organization <entity> add --help
agictl organization <entity> update <id> --help
agictl organization <entity> delete <id>
```

| Entities | |
|---|---|
| Parties | `org`, `org-address`, `org-email`, `org-staff`, `org-staff-address`, `address`, `email` |
| Sales | `product`, `estimate`, `estimate-item`, `invoice`, `invoice-item` |
| Money moved | `transaction` |
| Other | `credential`, `picklist`, `exchange` |

- `list` takes `--org-id <id>`, `--status <status>`, `--external-id <id>` and `--limit <n>`.
- `add` and `update` take one option per field. `--help` lists them; it works through the tool too.
- `upsert` exists on `org`, `product`, `estimate`, `invoice`, `transaction` and `exchange`. It needs `--external-id`: a record with that id is updated, otherwise one is added. It is for records that come from another system. `delete` removes a record for good.
- `exchange` rows are the queue of a connector: which record goes to or came from which outside system, its `status` and its `error_message`. The product ships no connector.
- `agictl organization demo status`, `demo seed`, `demo clear`: sample data for a new, empty store.

An invoice, start to end:

```bash
agictl organization org list
agictl organization org add --name "Acme LLC" --notes "customer"
agictl organization invoice add --customer-org-id <id> --status draft --issue-date 2027-01-15 --due-date 2027-02-14
agictl organization invoice-item add --invoice-id <id> --product-id <id> --quantity 1 --unit-price-cents 4500
agictl organization invoice get <id>
```

## Dates and times

- `created_at` and `updated_at` come back in local time with the zone name (`2027-01-15 11:30 EST`). A script that reads them adds `--stored` to `get` or `list` for the stored UTC value.
- `issue_date`, `due_date`, `paid_date`, `expiry_date` and `transaction_date` are calendar dates. They come back as stored.
