# fincosys_sync

Sync tool that brings canonical financial-forensics data from the
[`fincosys`](../../../../../fincosys) repository (case 2025-137857,
Peter Faucitt v. Jacqueline Faucitt et al.) into a GnuCash book, plus a
data bridge that maps the synced data onto this repo's Cognitive Engine
atom vocabulary (`libgnucash/engine/gnc-cognitive-accounting.h`).

This directory contains two independent scripts:

| Script | Requires `gnucash` bindings? | What it does |
|---|---|---|
| `sync_fincosys.py` | Only in `--apply` mode | fincosys data → validated plan → (optionally) a real GnuCash book |
| `cognitive_bridge.py` | No | plan → `cognitive_atoms.json` (GncAtomType vocabulary mapping) |

## Data flow

```
                     ┌──────────────────────────────┐
                     │  accospace (atomspace_builder)│
                     │  GnuCashSyncExporter (feed)   │   (optional; format
                     │        sync_feed.json         │    documented below)
                     └───────────────┬───────────────┘
                                     │ --feed
                                     ▼
  fincosys/data/*.json  ──--data-dir──►  sync_fincosys.py --plan-only  ──►  plan.json
  (MASTER_ENTITIES,                            │  (pure Python,                │
   MASTER_ACCOUNTS,                             │   no gnucash import)          │
   transaction_index)                           │                               │
                                                 ▼                               ▼
                                     sync_fincosys.py --apply           cognitive_bridge.py
                                     --book <path>                              │
                                     (requires `gnucash`                       ▼
                                      Python bindings)              cognitive_atoms.json
                                                 │                  (GncAtomType-vocabulary
                                                 ▼                   mapping; NOT wired into
                                        GnuCash book (Accounts        the compiled engine --
                                        + Transactions + Splits)      see FINCOSYS_COGNITIVE_
                                                                       BRIDGE.md)
```

`sync_fincosys.py` has two independent input paths and two independent
output modes, which can be mixed:

* **Input**: either `--feed <path>` (a normalized sync-feed JSON -- the
  format `fincosys-atomspace-builder`'s `GnuCashSyncExporter`
  (`atomspace_builder/exporters/gnucash_exporter.py`) produces; a real
  document captured from that exporter's own test fixture is checked in at
  `tests/fixtures/atomspace_builder_sync_feed.json`, and
  `tests/test_atomspace_builder_feed.py` verifies `load_feed()` +
  `build_plan()` + `cognitive_bridge.build_atoms()` all accept it cleanly
  -- see schema below) or `--data-dir <path>` (reads `fincosys/data/*.json`
  directly; this is the fallback loader and the one exercised by the smoke
  test in this README, for when no `fincosys-atomspace-builder` checkout is
  at hand).
* **Output**: `--plan-only` (validate + write `plan.json`, pure Python) or
  `--apply --book <path>` (drive the real `gnucash` Python bindings).

## Prerequisites

* **`--plan-only`**: Python 3.9+, standard library only. No GnuCash build
  required.
* **`--apply`**: GnuCash built with `-DWITH_PYTHON=ON` and the resulting
  `bindings/python` package importable as `gnucash` (`import gnucash`
  must succeed). See this repository's top-level build docs. If the
  module isn't importable, `--apply` exits with a clear error (exit code
  3) rather than a raw traceback.
* **`cognitive_bridge.py`**: Python 3.9+, standard library only, always.

## Usage

### 1. Validate + plan (no GnuCash build needed)

```bash
# From a fincosys checkout's data/ directory:
python3 sync_fincosys.py --plan-only \
    --data-dir /path/to/fincosys/data \
    --out plan.json

# ...or from a normalized sync-feed JSON:
python3 sync_fincosys.py --plan-only \
    --feed /path/to/sync_feed.json \
    --out plan.json
```

Exit code is `0` if the plan is clean (no issues), `1` if issues were
found (still writes the plan; inspect `plan["issues"]`), `2` on a
structural load error (bad JSON / missing required fields).

### 2. Apply to a GnuCash book

```bash
python3 sync_fincosys.py --apply --book /path/to/book.gnucash --plan plan.json

# or build the plan inline:
python3 sync_fincosys.py --apply --book /path/to/book.gnucash \
    --data-dir /path/to/fincosys/data
```

`--apply` refuses to run (exit code 4) if the plan has duplicate txids,
unbalanced transactions, or unknown account references -- fix those with
`--plan-only` first. It is **idempotent**: re-running against the same
book only creates transactions whose txid hasn't been synced yet (see
"Idempotency approach" below).

### 3. Cognitive atom bridge

```bash
python3 cognitive_bridge.py --plan plan.json --out cognitive_atoms.json
```

Pure Python; works on any plan produced by `sync_fincosys.py
--plan-only`, whether or not that plan was ever `--apply`'d.

## Sync-feed JSON schema

```json
{"schema_version": "1.0",
 "accounts": [{"code": "...", "name": "...", "parent_code": "... or null",
   "account_type": "ASSET|LIABILITY|BANK|EXPENSE|INCOME|EQUITY",
   "entity_code": "...", "currency": "ZAR", "description": "..."}],
 "transactions": [{"txid": "...", "date": "YYYY-MM-DD", "description": "...",
   "currency": "ZAR", "entity_code": "...",
   "splits": [{"account_code": "...", "amount": 0.0, "memo": "..."}, ...],
   "metadata": {"is_intercompany": true, "category": "...", "xero_account_code": "..."}}]}
```

This is the format `fincosys-atomspace-builder`'s `GnuCashSyncExporter`
(`atomspace_builder/exporters/gnucash_exporter.py`, alongside
`json_exporter.py`, `viz_exporter.py`, `neon_exporter.py` and
`ecosystem_sync_exporter.py` under `atomspace_builder/exporters/`)
produces. `tests/fixtures/atomspace_builder_sync_feed.json` is a real
document generated by that exporter (see `tests/fixtures/README.md` for
provenance), and `tests/test_atomspace_builder_feed.py` is a cross-repo
contract test asserting `sync_fincosys.py` and `cognitive_bridge.py` both
consume it cleanly -- so schema drift between the two repos surfaces here
as a test failure rather than at apply time.

## Imbalance-account rationale

`fincosys/data/transaction_index.json` rows are **single-sided
bank-statement lines**: one amount, one bank account, no offsetting side
(they were extracted from bank statement PDFs, not from a double-entry
ledger). GnuCash requires every `Transaction`'s `Split`s to sum to zero.

Rather than inventing a fictitious counterparty account, the `--data-dir`
loader (`load_fallback()` in `sync_fincosys.py`) synthesizes the
offsetting split into a placeholder account named `Imbalance-<category>`,
scoped per entity (account code `<entity_code>-Imbalance-<category>`,
e.g. `SLG-Imbalance-PAYMENT`). A row with no `category` is bucketed by its
`xero_account_code`, and only a row with neither goes to `UNCATEGORIZED`.
This mirrors the convention GnuCash's own
OFX/QIF importers use internally: `libgnucash/engine/Scrub.cpp`
(`get_balance_split()`) creates an account literally named
`Imbalance-<commodity-mnemonic>` of type `ACCT_TYPE_BANK` to hold the
unmatched side of a transaction. This tool mirrors that `ACCT_TYPE_BANK`
choice, but keys the account on `(entity_code, category)` instead of just
currency -- fincosys already classifies every row into a `category`
(`INCOME`, `PAYMENT`, `FEE`, `CARD_PURCHASE`, ...), and the case is
entity-scoped forensic analysis rather than personal bookkeeping, so a
single per-currency suspense account would bury the very distinctions a
forensic accountant needs (e.g. keeping `SLG-Imbalance-PAYMENT` distinct
from `RST-Imbalance-FEE`).

These accounts are placeholders for further work, not a claim that the
offsetting side is unknowable -- reconciling them against the actual
counterparty ledger entry (where one exists in fincosys's own
`intercompany_transfers.json` / `entity_relationships.json` or in Xero)
is exactly the kind of gap this sync tool is meant to make visible, not
paper over.

## The `helix` non-finding

`CLAUDE.md` for this task named `fincosys/helix` as a repository to check
for integration. `/home/user/helix` was inspected: it is
[`VectorInstitute/helix`](https://github.com/VectorInstitute/helix), a
generic open-source "give an agent a codebase, a metric, and a time
budget, wake up to results" autonomous research-loop tool (`helix.yaml` +
`program.md` + `experiments.tsv`, agent-agnostic). It has no financial
data, no case-specific content, and no existing connection to fincosys or
this sync tool. This bridge does **not** integrate with it, and no such
integration should be assumed or fabricated elsewhere in this ecosystem.

## Idempotency approach

Real GnuCash import backends (OFX/QIF) store an external transaction ID in
a KVP slot conventionally named `online_id` via `xaccTransSetOnlineID()`.
That C function is not currently exposed by this repository's Python SWIG
bindings (`bindings/python/*.i`; no KVP/slot wrapper was found there at
the time this tool was written).

As a practical stand-in, `--apply` stores each fincosys `txid` in the
`Transaction`'s **`Num`** field (`trans.SetNum(txid)` /
`xaccTransSetNum()`) -- a plain text field GnuCash already provides for
exactly this kind of external reference. Before applying, it walks the
account tree, collects every existing transaction's `Num`, and skips any
plan transaction whose txid is already present. Re-running `--apply`
against the same book is therefore safe: it only creates the delta.

**Known limitation** (documented rather than silently accepted): `Num` is
a plain user-editable text field, not a dedicated external-ID slot, so it
offers weaker collision/tamper resistance than a real `online_id` KVP
slot would. Wiring a proper KVP-backed idempotency key through the Python
bindings (via a new SWIG-exposed `xaccTransSetOnlineID`/`GetOnlineID`, or
equivalent) is an open follow-up, not something this tool works around
silently.

### Account codes are the same on both input paths

Accounts are matched by **code** (`GetCode()`), so `--data-dir` and `--feed`
must code the same account the same way, or a book built with one and later
synced with the other grows a second, parallel account tree. Every existing
transaction is skipped as already synced, every new one lands in the new
tree, and each entity's history ends up split between the two.

Both loaders therefore use the codes accospace's `GnuCashSyncExporter` emits:

| account | code |
|---|---|
| entity root | `<entity_code>` |
| bank account | `<account_number>` |
| imbalance placeholder | `<entity_code>-Imbalance-<category, else Xero code, else UNCATEGORIZED>` |

`tests/test_loader_equivalence.py` checks this against a feed accospace
actually produced from the same data directory.

**Books built before this change** used `ENTITY-<entity_code>`,
`BANK-<account_number>` and `IMBALANCE-<entity_code>-<category>`. `--apply`
adopts such accounts instead of duplicating them: when it cannot find an
account under its current code, it looks for the old one and, if found,
changes that account's code in place, keeping its name, type and
transactions. After one run the book uses the current codes throughout.

One placeholder can keep its old code. A row with a Xero code but no
category used to go to `IMBALANCE-<entity>-UNCATEGORIZED`; it now goes to
`<entity>-Imbalance-<xero code>`. The old `UNCATEGORIZED` placeholder may
also hold rows that really are uncategorized, so it is not renamed to a
Xero code: it keeps its old code and its existing splits, and the
Xero-coded placeholder starts empty for later rows. Nothing is posted twice.
Account *types* still differ between the loaders (entity root `ASSET` vs
`EQUITY`, imbalance `BANK` vs `EXPENSE`); an account keeps whichever type
it was created with.

## Tests

```bash
cd /home/user/gnucashcog-v3
python3 -m pytest bindings/python/example_scripts/fincosys_sync/tests/ -v
```

`tests/test_plan.py` mirrors the equivalent suite in the `gnucashm`
sibling repo: pure-Python coverage of `load_feed`, `load_fallback`,
`validate`, and `build_plan`, including a synthetic fixture with a
duplicate txid and an unknown-account reference. `tests/test_cognitive_bridge.py`
asserts `cognitive_atoms.json` is well-formed against the GncAtomType
vocabulary and that every `strength`/`confidence` truth value is a valid
probability in `[0, 1]`.

A `pytest.ini` in this directory pins `--import-mode=importlib` and
anchors pytest's rootdir here. Without it, pytest's default module-name
resolution for a test file this deep under `bindings/python/` walks back
up through `bindings/python/__init__.py` -- the real `gnucash` package
init, which unconditionally does `from gnucash.gnucash_core import *` --
and fails to even *collect* these tests on a machine without a compiled
GnuCash. That would defeat the entire point of `--plan-only` being
build-independent, so the ini file is required, not optional local
config.

## Smoke test

Run directly against a real fincosys checkout:

```bash
cd bindings/python/example_scripts/fincosys_sync
python3 sync_fincosys.py --plan-only --data-dir /path/to/fincosys/data --out /tmp/plan.json
python3 cognitive_bridge.py --plan /tmp/plan.json --out /tmp/cognitive_atoms.json
```

Against the `fincosys` checkout used to build this tool: 22,055
transactions loaded from `transaction_index.json`, 141 accounts
synthesized (15 entity roots + bank accounts + per-category Imbalance
accounts for the 15 `entity_code`s that actually appear in
`transaction_index.json`), 44,110 splits, zero validation issues. Note:
`MASTER_ENTITIES.json` lists 24 entities total, but only 15 of those
entity codes have any rows in `transaction_index.json` at present (the
loader only ever materializes an entity root / accounts for entities that
actually have transaction data) -- the other 9 are individuals/entities
fincosys tracks without associated bank-statement extracts yet.
`cognitive_bridge.py` then emitted 408 atoms (156 ConceptNodes + 252
InheritanceLinks) and 22,055 `balanced_transaction` evaluations, all with
`strength`/`confidence` in `[0, 1]`.

## Commerce records (QuickBooks Online / Shopify)

`commerce_import.py` is a second, independent input path. It reads
`fincosys-commerce-sync/v1` documents — the QuickBooks and Shopify records
written into the fincosys entity repositories (`fincosys/entity-rzl`, …)
under each repo's `accounting/<source>/` canonical paths — and emits the
same account/transaction shapes `sync_fincosys.py` plans and applies. The
schema is specified in `fincosys/accospace`,
`docs/COMMERCE_SYNC_SCHEMA.md`.

```bash
python3 commerce_import.py <entity-repo>/accounting/shopify/raw-json/*.json \
    --out commerce_feed.json
python3 sync_fincosys.py --feed commerce_feed.json --plan-only --out plan.json
python3 cognitive_bridge.py --plan plan.json --out cognitive_atoms.json
```

`to_sync_records()` converts the emitted dicts into this repo's
`AccountRec`/`TransactionRec` dataclasses, reusing `sync_fincosys.py`'s own
`_account_from_dict`/`_transaction_from_dict` rather than duplicating the
field mapping.

### Why it books differently from the bank-statement path

Bank-statement lines are **single-sided**, which is why that path invents
`Imbalance-<entity>-<category>` placeholders to balance them. A sales order
or invoice instead carries its own decomposition, so this books real
double-entry against named accounts with no placeholder and no plug:

```
Dr  COMM-<entity>-AR          total
    Cr  COMM-<entity>-REVENUE     subtotal
    Cr  COMM-<entity>-SHIPPING    shipping
    Cr  COMM-<entity>-TAX         tax
```

The identity `total == subtotal + shipping + tax` is checked per record, not
assumed; a record that fails it is reported with its discrepancy rather than
booked, because a document whose components don't reconcile to its own total
is a data problem to surface. `sales_period` and `product_sales_summary`
records are skipped with a reported count — they restate the same revenue as
the orders, so booking them would double-count every sale.

### Tax basis

Which identity applies depends on the record's `tax_basis` field:

| `tax_basis` | Identity checked | Credited to revenue |
|---|---|---|
| `exclusive` (default, and what an absent field means) | `total == subtotal + shipping + tax` | `subtotal` |
| `inclusive` | `total == subtotal + shipping` | `subtotal - tax` |

On an inclusive record the tax is already **contained in** the stated
subtotal. Crediting that subtotal to revenue *and* the tax to the liability
would over-credit by the tax and the transaction would not balance, so the
contained tax is netted out of revenue and the credits still sum to what the
customer was charged.

This is not hypothetical: accospace's Shopify normalizer stamps `inclusive`
on the RegimA Zone orders predating its 2018 switch to exclusive pricing.
Read as exclusive, each of those misses its own total by exactly its tax and
is rejected — the orders go missing from the book rather than booking wrong,
which is quieter and no better.

A record declaring any other basis is rejected rather than guessed at: the
two differ by the whole tax amount, so a wrong guess is a wrong ledger. Each
booked transaction carries its basis in `metadata.tax_basis` — which is also
what reaches the cognitive atoms below — and the run report counts records by
basis.

### Documents stating more than one currency

Every account above is single-currency. A document stating two therefore has
no single right set of accounts, and this is not a corner case: RegimA @ Dr H
Ltd's QuickBooks ledger holds 257 GBP invoices and 10 EUR ones in one export.

Booking a EUR total into a GBP receivable is worse than an unbooked record.
The transaction still balances, so nothing downstream flags it; EUR 15,869.82
simply becomes GBP 15,869.82 in the ledger, indistinguishable from a real GBP
balance — and it then reaches the cognitive atoms below as a confident,
well-formed falsehood.

So a record outside the document's **primary currency** — the first one its
bookable records state — is rejected, with its own currency and the
document's named in the rejection, exactly as a record whose components don't
reconcile is rejected.

`--per-currency-accounts` books them properly instead, into accounts scoped
by currency:

```bash
python3 commerce_import.py \
    ../../../../entity-regima-dr-h-uk/accounting/qbo/raw-json/*.json \
    --per-currency-accounts --out commerce_feed.json
```

```
Dr  COMM-RDH-EUR-AR          total        # EUR invoices
    Cr  COMM-RDH-EUR-REVENUE     subtotal
Dr  COMM-RDH-AR              total        # GBP invoices, unchanged codes
    Cr  COMM-RDH-REVENUE         subtotal
```

The primary currency keeps its unscoped codes under both modes. That is what
makes the flag safe to turn on: a book already imported from a
single-currency document sees the same account codes and the same txids, so
re-importing stays a no-op rather than duplicating every account.

### One entity, one set of accounts — even under two codes

`entity.code` decides which accounts a record books to, and this corpus holds
one entity under two codes: fincosys's `MASTER_ENTITIES.json` gives the entity
at QBO realm `1366568670` the code `RDH` and lists `DRH` among its
`qbo_aliases`, while two documents in `entity-regima-dr-h-uk` declare the
alias.

Read literally that is two entities, and a corpus-wide run read it that way:
two sets of `COMM-*` accounts, and the same 267 invoices booked into both,
because the record ids differ only in the code segment and nothing could see
them as one record. Revenue, receivables and VAT were each double-counted.

`--master-entities` supplies the map, and the canonical code is then what the
accounts and the txid are built from:

```bash
python3 commerce_import.py --repos-root ~/fincosys-repos \
    --master-entities ../fincosys/data \
    --out commerce_feed.json
```

| | without the flag | with it |
|---|---:|---:|
| entities booked | 4 (`DRH`, `DRHW`, `RDH`, `RZL`) | **3** |
| accounts | 16 | **12** |
| transactions | 14,042 | **13,785** |
| collapsed as one record captured twice | 999 | **1,256** |
| conflicts, not booked | 1 | **1** |

The two captures of one invoice now collide on txid, which hands them to the
machinery that already resolves a record captured twice: the better capture
is kept, and copies that disagree on the amount charged are reported and left
unbooked. The 257 transactions that go away are the 267 aliased invoices less
the 10 EUR ones the currency rule above rejects; the single conflict is
unchanged, so resolving the alias neither created a conflict nor hid one.

Each booked transaction keeps `record_id` and `declared_entity_code` in its
metadata, because the txid may no longer be the id its document gave it and
that id is what ties the transaction back to a document sealed by sha256 in
its repository's manifest.

Two aliases are refused rather than applied — one that is itself a canonical
code (`DRH`/`DRHW` have been conflated in this corpus before) and one two
entities both claim — and the refusal is printed. Without the flag, the run
prints that no aliases were resolved and what that means: an entity booked
twice inside a clean-looking plan is the failure this exists to stop.

**It cannot retract a booking already made.** A book applied from a plan built
without the map holds those invoices twice, under both txids, in both sets of
accounts. Re-applying with the map adds nothing and removes nothing; the
stale transactions and the four `COMM-DRH-*` accounts stay until someone
deletes them.

`tests/test_commerce_import.py` ends with four cross-repo contract tests over
real captured records. The Shopify ones
(`tests/fixtures/commerce_shopify_rzl.json`) run `convert()` into
`build_plan()` and assert the plan is clean and that booked receivable equals
the sum of the documents' own totals. The QuickBooks ones
(`tests/fixtures/commerce_quickbooks_rdh.json`, a real GBP+EUR ledger subset)
do the same and additionally assert that each currency's receivable equals
that currency's own stated totals — a cross-currency leak would still balance
per transaction, so only the per-currency comparison catches it.

### What `cognitive_bridge.py` adds for commerce records

Two things, both driven off the `metadata` the importer carries through:

- **Counterparties become atoms.** A commerce document names who was billed,
  so that party gets its own `GNC_ATOM_CONCEPT_NODE`
  (`counterparty:<source>:<external_id>`, deduplicated across documents) and
  a `billed_counterparty` `GNC_ATOM_EVALUATION_LINK` to the transaction.
  This is what makes "which customers does this entity bill, and does any of
  them also appear on the bank side" answerable from the atom document.

- **Confidence comes from capture status, not `balance_valid`.** Commerce
  records are not bank-statement rows and have no balance-chain provenance;
  their splits come from the document's own decomposition. What varies is
  whether the capture was complete. A partial capture is downgraded to
  `CONFIDENCE_COMMERCE_PARTIAL`. Both tiers match accospace's
  `extracted` / `partial_capture` truth values, so a hypergraph built from
  these atoms and one built there from the same records agree.

### Placing a document back in the repository that owns it

`commerce_place.py` is the step between accospace's normalizers and this
directory's importer: it puts a verified `fincosys-commerce-sync/v1` document
at its entity repository's own canonical path and writes the
`fincosys-commerce-sync-manifest/v1` beside it, sealing each artifact by
SHA-256.

```bash
# dry run, the default
python3 commerce_place.py <document>... --repos-root ~/fincosys-repos

python3 commerce_place.py <document>... --repos-root ~/fincosys-repos \
    --date 2026-12-07 --apply

# a repository that refuses writes gets the same tree, committed elsewhere,
# so it lifts across unchanged when the grant arrives
python3 commerce_place.py <document>... --repos-root ~/fincosys-repos \
    --staged-repo entity-rzl \
    --staging-root ~/fincosys-repos/fincosys-core/staging --apply
```

It verifies through `commerce_import.convert()` first and will not place a
document with a rejected record; it refuses to guess which repository a
document belongs in, or which directory inside it; it will not overwrite
bytes already there without `--replace`; and it does not write the sync log,
which is prose a tool would be fabricating. `--master-entities` is optional —
the master data is found inside `--repos-root`. Full reasoning and what the
first run found: `docs/FINCOSYS_ECOSYSTEM_SYNC.md`.
## A capture whose repository will not take it

Access to the entity repositories is granted per repository, and several of
them refuse writes: `entity-rzl`, `entity-rwd` and `entity-rsa` answer `403`
to a push and to the GitHub API, re-tested 2026-11-30. A capture for one of
those is laid out in `fincosys-core`'s `staging/<repo>/` tree exactly as its
destination, so it lifts across unchanged when the grant arrives and every
sha256 in its manifest still verifies after the move.

`--repos-root` could not see them. The staged paths sit one directory deeper
than the globs reach, and nothing said so, so a corpus-wide run read 13
documents where 22 exist:

| | without the staging trees | with them |
|---|---:|---:|
| documents found | 13 | **22** |
| transactions booked | 13,786 | **23,339** |
| collapsed as one record captured twice | 1,256 | **1,366** |
| conflicts, not booked | 1 | **1** |

The 9,553 that were missing are RZL's: the corpus holds that entity's
109-order September 2026 window in its own repository and the **9,449-order
Shopify history** that superseded it in staging, so the booking side had the
window and not the history, and said nothing about it. **RZL's Shopify
bookings go from 109 to 9,662**, and the entity from 13,158 transactions to
22,711 -- its 13,049 QuickBooks invoices are in its own repository and were
never the gap. The one conflict is the known penny-and-payment
disagreement on `QBO_RZL_INVOICE_52168` and is the same with and without, so
reaching the staged records neither created a conflict nor hid one.

Two things keep a staged capture from being mistaken for a placed one:

- **Every booked transaction says where it was read from.** `staged_for`
  carries the repository the capture is waiting for, on the report and in
  each transaction's metadata. The filename cannot say it: a staged document
  and the committed one it is destined to become have the same name by
  construction.
- **A committed copy outranks a staged one only at equal authority.** The
  supersession rule gains `staged` as its *last* tiebreak, below
  `generated_at`, so where two copies are equally complete and equally
  recent the one in the owning repository leads — and a later staged capture
  still supersedes an earlier committed one, which is exactly what makes the
  9,449-order history win over the 109-order window rather than lose to it.

`staged_destination()` reads the destination off the path, because the layout
is the statement: a document's own `entity.repository` says which repository
owns the entity, never whether this copy has reached it.

## QuickBooks general ledgers (Meridian captures)

`meridian_import.py` is a third input path. Where `commerce_import.py`
books documents, it books the ledger: each QuickBooks company's whole
general ledger, as fincosys places it in the entity repositories
(`accounting/qbo/meridian/<captured>/`), becomes one GnuCash account per
QuickBooks account and one transaction per QuickBooks transaction.

```bash
python3 meridian_import.py --repos-root ~/fincosys-repos \
    --master-entities ../fincosys-core/data/MASTER_ENTITIES.json \
    --out gl_feed.json
python3 sync_fincosys.py --feed gl_feed.json --plan-only
```

It verifies each capture against its manifest's SHA-256, books only
balanced transactions, ties every bank account to the capture's separate
bank-ledger report, and books one capture per company. Do not apply it and
the commerce feed for the same entity to one book: the ledger already holds
those invoices. Details and measurements: `docs/FINCOSYS_ECOSYSTEM_SYNC.md`,
"QuickBooks general ledgers reach GnuCash".
### What a record states beyond `amounts`, and what each of them changes

A record states more than the amount charged. `financial_status`, `refunded`,
`net_payment` and `cancelled_at` each change what is actually owed, and all of
them are read:

- **A voided record is not booked.** `financial_status` in
  (`VOIDED`, `VOID`, `CANCELLED`, `CANCELED`) means the authorization was
  voided and nothing was ever captured, so booking it would credit revenue and
  raise a receivable for a charge that never happened. The status alone is not
  taken as sufficient: the figures must agree that nothing was received and
  nothing refunded, and a record that contradicts itself is booked and reported
  rather than dropped. Each one is named, not just counted.
- **A stated `refunded` books a reversal of its own**, `COMMERCE:<id>:REFUND`,
  into `COMM-<entity>-REFUNDS` — never a quiet netting of the sale, so the sale
  as issued and the reversal are both in the ledger. It is not decomposed
  across revenue, shipping and tax, because the record does not say how the
  refund split between them and a pro-rata split would invent a figure. A
  refund larger than the sale it reverses is refused and the sale still books.
- **A settled record short of its own total is reported.** On a record whose
  status says it is settled, `net_payment + refunded` less than the amount
  charged is unexplained by the record's own figures. On Shopify that is a
  *return credited against the order with no money returned*, which `refunded`
  does not show at all. These are named, not adjudicated.
- **A better capture that voids a record drops an earlier capture's booking**
  within the run, because a voided record produces no transaction for the
  duplicate resolver to compare against. A weaker capture cannot void a record
  a better one books.

Measured over RZL's 9,449-order Shopify history: 25 voided orders
(GBP 4,710.89) not booked as sales, 17 refunds (GBP 1,330.63) reversed, and
141 orders (GBP 8,586.67) reported settled short.

One limit, stated rather than discovered: a transaction already applied to a
book stays until someone deletes it. Idempotency protects a re-import; it
cannot retract a booking already made.

### An empty capture

A window a producer asked for and that held nothing is a document, not an
absent file — only the producer knows which happened. Such a capture has
`record_count: 0`, `records: []` and `window.complete: true` (complete is about
the span that was read), and it carries the producer's own
`window.capture_note` saying the window was pulled and came back empty.

That note is printed back as `empty window`, because `records 0, booked 0` on
its own reads as a capture that found nothing — the same ambiguity a `report`
document creates, and answered the same way. An empty capture with no note
reads as it always did.

## Placing a document into its entity repository — `commerce_place.py`

`commerce_import.py` reads a `fincosys-commerce-sync/v1` document wherever it
is. `commerce_place.py` decides **where that document belongs**, writes it
there, and seals it by SHA-256 in the repository's own manifest. It is the
step that used to be done by hand — pointing accospace's producer `--out`
straight into an entity checkout and typing the manifest afterwards.

```bash
# dry run (the default): resolve, verify, print what would be written
python3 commerce_place.py <document>... \
    --repos-root ~/fincosys-repos \
    --master-entities ../../../../fincosys-core/data

# write it
python3 commerce_place.py <document>... \
    --repos-root ~/fincosys-repos \
    --master-entities ../../../../fincosys-core/data \
    --note "Placed by the scheduled run of 2026-12-14." --apply

# stage it, for a repository that answers 403 on push
python3 commerce_place.py <document>... \
    --staged-repo ../../../../fincosys-core/staging \
    --repo-name entity-rzl --apply
```

What it writes, per document:

| | |
|---|---|
| the document | `accounting/shopify/raw-json/` or `accounting/qbo/reports/`, by the source it declares, under the producer's own filename |
| the manifest | `integrations/manifests/<date>_<source>_sync.json`, naming every artifact with its sha256, record count and per-key totals |

Four things it refuses, each from a way a document has gone wrong here before:

- **A document that does not book.** Verification is the placement step, not a
  thing to remember before it: every record goes through
  `commerce_import.convert()` first, and a document holding a record whose
  components do not reconcile to its own stated total is not written at all.
- **A destination the evidence does not settle.** `--master-entities`
  cross-checks the document's own `entity.repository` against
  `MASTER_ENTITIES.json`'s `canonical_repo`, and they genuinely disagree about
  one entity in this corpus: RZL's documents all declare
  `fincosys/entity-rzl`, which is the repository that holds them, while the
  registry says `entity-regima-zone-uk`. Either choice writes into a tree the
  other side does not read, so this stops and asks for `--repo-name`, and
  records the disagreement as a manifest `findings` entry when told.
- **A repository that is not checked out.** With `--repos-root` the directory
  must already exist; creating one named after a repository that is not there
  is how a document ends up in a tree nobody commits. `--staged-repo` creates
  it, because that is the point.
- **Different bytes at a path a manifest has already sealed.** A re-run that
  places the same document is a no-op and says so; a changed document at the
  same path stops, because the hash in the manifest is the only
  tamper-evidence these captures have.

**It does not write the sync log.** `integrations/sync-logs/` carries prose
about what a capture *means* — which orders settled, what a zero-record window
says about the ledger as opposed to about the capture — and none of that is
derivable from the document. A tool that generated it would be inventing the
one artifact in the pair that carries judgement. `--finding` is the narrow
exception: a thing the run knows and the document cannot state (a posting
back-dated into a window an earlier capture already called complete, say) goes
on the manifest rather than living only in the log.

`tests/test_commerce_place.py` covers all of it, the refusals above most of
all, and ends with a cross-repo contract test: the same captured document the
importer's contract test books is run through the placement path, so a
document that books must also place or the two halves of this repo's commerce
surface disagree about what is valid.
