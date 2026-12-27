# Fincosys Ecosystem Sync — Status

This documents how gnucashcog-v3 connects to the wider fincosys financial
ecosystem: `fincosys/accospace`, `cogpy/fincosys`,
`fincosys/helix`, `cogpy/revstream1`, and `cogpy/ad-res-j7`.


> **Repository move (2026-09-06).** The AtomSpace builder is now
> `fincosys/accospace`. It was `RegimA-Zone/fincosys-atomspace-builder`, and
> sections below still name it that where they describe events from that
> time. The pip package and import name are unchanged --
> `fincosys-atomspace-builder` / `atomspace_builder` -- so only checkout
> paths and repository references move, and
> `scripts/sync_fincosys_ecosystem.py` accepts a sibling checkout under
> either directory name.
>
> This does not on its own unblock the sync workflow. gnucashcog-v3 lives in
> `EchoCog`, so `fincosys/accospace` is still a private cross-org checkout
> that `github.token` cannot read; the workflow still needs an
> `ECOSYSTEM_SYNC_TOKEN` PAT, now scoped to the `fincosys` org rather than
> `RegimA-Zone`. Since `fincosys/helix` was already on that list, one PAT
> scoped to `fincosys` now covers two of the four cross-org checkouts
> instead of one.

## What already exists

`libgnucash/engine/gnc-fincosys-bridge.h/.cpp` (see
[COGNITIVE_ACCOUNTING.md](../COGNITIVE_ACCOUNTING.md)) implements the C++
side of the shared **Fincosys Ecosystem Sync Schema v1**
(`"schema": "fincosys-ecosystem-sync/v1"`):

- `gnc_cognitive_export_fincosys_json()` — export every ConceptNode /
  PredicateNode / InheritanceLink / EvaluationLink atom in the cognitive
  AtomSpace, including generic attributes recorded via
  `gnc_atomspace_set_atom_attribute()`.
- `gnc_cognitive_import_fincosys_json()` — materialize ConceptNode /
  PredicateNode / InheritanceLink / EvaluationLink / HierarchyLink atoms
  from a document in this schema into the cognitive AtomSpace.

These are exercised by `libgnucash/engine/test/test-fincosys-bridge.cpp`,
but until now nothing outside that test suite ever produced or consumed a
real sync document. (`gnc-ontogenesis-bridge.h/.cpp` is a second, similarly
structured external-sync bridge in this repo, unrelated to the fincosys
schema.)

## What this change adds

`scripts/sync_fincosys_ecosystem.py` drives
`fincosys-atomspace-builder`'s `gnucash_ecosystem` preset (fincosys master
data + this repo's own prior export, if any + gnucashm's organizations +
helix's manifest + revstream1's case-evidence records) and writes the
result to `data/fincosys_sync/gnucashcog_ecosystem_sync.json` — a real,
schema-conformant document ready for `gnc_cognitive_import_fincosys_json()`
to import into the cognitive AtomSpace.

`.github/workflows/sync-fincosys-ecosystem.yml` runs that script on manual
dispatch: dry-run by default (build + validate + print counts only), or
`write: true` to persist a snapshot and open a draft PR for review. It
never runs on a schedule and never commits without an explicit run.

```bash
# Local usage, with sibling checkouts of the repos above:
python scripts/sync_fincosys_ecosystem.py \
    --atomspace-builder-dir ../accospace \
    --fincosys-data-dir ../fincosys/data \
    --helix-manifest ../helix/ecosystem/related_artifacts.json \
    --revstream1-data-dir ../revstream1/data_models \
    --write
```

**Update (2026-08-03)**: the `gnucash_ecosystem` preset now also enables
`include_transaction_index`, which loads fincosys's canonical, balance-
hash-verified `data/transaction_index.json` ledger (22K+ reconciled
transactions across all entities) via `TransactionIndexLoader` — additive
alongside the per-statement `include_transactions` extract loader already
in use, with a disjoint node-ID namespace (`TXI_<txid>` vs.
`TX_<account>_<stmt>_<index>`), so both run together. No flag change is
needed on this side to pick it up; it flows through automatically via
`gnucash_ecosystem_config()`, giving `gnc_cognitive_import_fincosys_json()`
access to the reconciled ledger's TRANSACTION_NODE atoms once merged.

## Cross-repo contract verification (this change)

The Python-bindings sync tool at
`bindings/python/example_scripts/fincosys_sync/` (`sync_fincosys.py` +
`cognitive_bridge.py`) has its own, separate `--feed` input path for
`fincosys-atomspace-builder`'s `GnuCashSyncExporter`
(`atomspace_builder/exporters/gnucash_exporter.py`) — distinct from the
`gnc_cognitive_*_fincosys_json()` C++ bridge described above, and already
reachable without building the full engine (`--plan-only` is pure Python;
`--apply`/`cognitive_bridge.py` need only the SWIG Python bindings, not a
full menu/report integration). Until now, that `--feed` path and the
exporter it targets had never actually been run against each other — each
side was built and tested in its own repository against a shared *written*
schema description, with no fixture proving the two agree on the wire
format.

`bindings/python/example_scripts/fincosys_sync/tests/fixtures/atomspace_builder_sync_feed.json`
closes that gap: it's a real document captured from
`generate_feed()`/`GnuCashSyncExporter` run against that repo's own
`tests/test_gnucash_exporter.py` fixture (provenance and regeneration
instructions in `tests/fixtures/README.md` alongside it), and
`tests/test_atomspace_builder_feed.py` feeds it through `load_feed()` +
`build_plan()` + `cognitive_bridge.build_atoms()` and asserts a clean
result. This does not change the C++-bridge status below — it verifies the
independent Python `--feed` path, which is the one with the shortest path
to actually consuming real exporter output today.

## CLI entry point

`gnucash-cli --import-fincosys-sync <path> [--export-fincosys-sync <out>]`
(see `Gnucash::import_fincosys_sync()` in `gnucash/gnucash-commands.cpp`,
wired into `gnucash-cli.cpp`'s option parsing) initializes the cognitive
AtomSpace, reads the sync document at `<path>`, and calls
`gnc_cognitive_import_fincosys_json()` against it. If `--export-fincosys-sync`
is also given, the (now-merged) AtomSpace is immediately re-exported via
`gnc_cognitive_export_fincosys_json()` to that path — the cognitive
AtomSpace has no on-disk persistence of its own (see
`gnc-cognitive-accounting.h`), so a CLI invocation's imported atoms would
otherwise vanish at process exit. This closes the previously-missing
wiring the note below used to describe; the file
`scripts/sync_fincosys_ecosystem.py` produces can now be applied directly:

```bash
gnucash-cli --import-fincosys-sync data/fincosys_sync/gnucashcog_ecosystem_sync.json \
    --export-fincosys-sync data/fincosys_sync/gnucashcog_ecosystem_sync.merged.json
```

**Verified end-to-end (2026-07-23)**: a full CMake build of the `gnc-engine`,
`test-fincosys-bridge`, and `gnucash-cli` targets succeeded with zero source
changes needed (`gnc-fincosys-bridge.cpp/.h`, `gnc-cognitive-accounting.cpp/.h`,
`gnucash-commands.cpp`, and `gnucash-cli.cpp` all compiled and linked cleanly
against current headers). `test-fincosys-bridge` passed all 15 cases (export
schema header, ConceptNode/InheritanceLink/HierarchyLink/EvaluationLink
export, truth-value round-trip, invalid/unsupported-atom handling, full
round-trip preservation). The real CLI round-trip was also exercised:

```bash
./bin/gnucash-cli --import-fincosys-sync data/fincosys_sync/gnucashcog_ecosystem_sync.json \
    --export-fincosys-sync /tmp/roundtrip.json
```

imported 99 atoms from this repo's own generated sync snapshot into the
cognitive AtomSpace and re-exported an identical 99 atoms / 0 links with no
data loss. Building required `-DWITH_AQBANKING=OFF` plus the `libofx-dev`/
`libdbi-dev` system packages (unrelated optional GnuCash backends, not part
of this bridge) — with those, the gcc13/glib2.80 breakage
`COGNITIVE_ACCOUNTING.md` flags in *other* subsystems was never triggered by
this build path (`gnc-engine`/`gnucash-cli`); it may still affect subsystems
those targets don't pull in.

## Snapshot freshness (2026-08-17)

The committed `data/fincosys_sync/gnucashcog_ecosystem_sync.json` /
`gnucashcog_ecosystem_atomspace.json` had not been regenerated since
2026-07-23 — three weeks stale, and from *before*
`fincosys-atomspace-builder`'s 2026-08-03 `TransactionIndexLoader` change
landed (see "What this change adds" above). Despite that section's text
already describing the transaction-index merge as automatic, the checked-in
snapshot never actually reflected it: it held 379 nodes / 21 organizations,
none of them transaction-index-derived.

Since the required sibling checkouts (`fincosys-atomspace-builder`,
`fincosys`, `helix`, `revstream1`) are all available locally in this
environment, this refresh ran the documented local-usage command directly
(no `ECOSYSTEM_SYNC_TOKEN` needed — that secret only gates the GitHub
Actions workflow's cross-org checkout step, not a local run against
existing sibling working copies) and re-committed the output. The new
snapshot: **24,035 nodes / 5,348 edges / 5 inferred rules**, 777
organizations (21 fincosys entities + counterparty pseudo-organizations
newly surfaced by the transaction-index merge, prefixed `CP_`), picking up
`cogpy/fincosys`'s 2026-08-12+ `MASTER_ACCOUNTS.json` refinement-tooling
changes and `cogpy/revstream1`'s subsequent case-evidence-model sync. This
is a data refresh only — no loader/exporter/bridge code changed.

## Why helix's contribution is not treated as financial data

`fincosys/helix` is a fork of an unrelated generic AI-agent research-loop
tool. It holds no ledger data; the `ecosystem/related_artifacts.json`
manifest it publishes is hand-authored/self-reported, with no code in that
repo that computes or verifies the row/object counts it claims.
`fincosys-atomspace-builder`'s `loaders/helix.py` already accounts for this:
every node it produces from that manifest is tagged
`verification_status: "unverified_self_reported"` with a low-confidence
truth value, and the manifest's raw numbers are namespaced under
`helix_self_reported` rather than merged into verified attributes. This
script inherits that behavior unchanged — do not strip the tagging when
consuming its output, and do not cite `helix_self_reported` figures as
verified case evidence.


## Exporting a book's AtomSpace to accospace (2026-09-14)

`--export-fincosys-sync` existed, but only as a sidecar of
`--import-fincosys-sync`: given on its own it matched no branch in
`gnucash-cli.cpp` and the command fell through to "Missing command or
option". So the only way to produce the `gnucashcog_export.json` that
`fincosys/accospace`'s `loaders/gnucashcog.py` reads was to import a sync
document first and re-export the merge. There was no path from a real
GnuCash book to that file at all -- and since the cognitive AtomSpace has no
persistence of its own, a book's cognitive projection could not reach
accospace by any route.

The flag now stands alone (`Gnucash::export_fincosys_sync()` in
`gnucash/gnucash-commands.cpp`). With a datafile it opens it **read-only**,
maps it in with `gnc_book_to_atomspace()` and exports the whole atom/link
set; without one it exports whatever a fresh init holds. Used together with
`--import-fincosys-sync` the old behaviour is unchanged -- import first,
then the merged re-export.

```bash
# book -> cognitive AtomSpace -> accospace
gnucash-cli --export-fincosys-sync gnucashcog_export.json book.gnucash
```

**Verified end-to-end (2026-09-14)**, full `ninja` with
`-DWITH_AQBANKING=OFF -DWITH_OFX=OFF -DWITH_SQL=OFF -DWITH_PYTHON=OFF`, no
compile fixes needed. Against a book built by importing this ecosystem's
own commerce feed (the 25 Shopify orders of `fincosys/entity-rzl`'s
2026-09-14 capture, imported through gnucashm): `5 account(s) mapped, 129
atom(s)`, written as a `fincosys-ecosystem-sync/v1` document with
`"source": "gnucashcog-v3"`, 15 atoms and 64 links, the accounts appearing
as `ConceptNode` `Account:Accounts Receivable` and the rest.
`test-fincosys-bridge` still passes 15/15.

### Known limitation: books written by gnucashm

gnucashm persists its `GncOrganization` records through an XML backend
module this fork does not have. Loading such a book here logs

```
ERROR <gnc.io> [gnc_counter_end_handler()] Unknown type: gnc:GncOrganization
ERROR <gnc.backend.file.sixtp> Tag <gnc:GncOrganization> not allowed in current context.
```

and the parse gives up on the rest of the file, so only the root account
survives. Exporting that book reports `1 account(s) mapped, 5 atom(s)` --
technically correct, and small enough to notice, which is why the command
prints the mapped count rather than just succeeding quietly.

This is not caused by the change above: the pre-existing
`--cognitive-validate` reports the same `accounts_mapped: 1` on the same
book. The two forks' datafiles are not interchangeable once organizations
are in play. Until `GncOrganization` exists here too, feed this fork books
without organization records, or feed accospace the two forks' documents
separately -- they land in disjoint node-ID namespaces (`GNCCOG_` vs. entity
codes) and are designed to be loaded together.

## Commerce records in more than one currency (2026-09-14)

Syncing RegimA @ Dr H Ltd's QuickBooks ledger (see
`fincosys/entity-regima-dr-h-uk`) produced the first commerce document
stating two currencies: 257 GBP invoices and 10 EUR ones. Every account
`bindings/python/example_scripts/fincosys_sync/commerce_import.py` creates
is single-currency, and it used to create them in whichever currency it saw
first and book everything into them, emitting a warning. So a EUR 15,869.82
invoice became GBP 15,869.82 in the receivable -- a wrong number that no
later reconciliation can tell apart from a real GBP balance, since the
transaction still balances, and which would then flow on into the cognitive
atoms as a confident, well-formed falsehood.

It now rejects such a record instead, through the same rejection report that
already handles a record whose components don't reconcile.
`--per-currency-accounts` books them properly, into `COMM-<entity>-<CCY>-AR`
and siblings. The document's primary currency keeps its existing unscoped
codes under both modes, so a book already imported from a single-currency
document is unaffected and re-imports idempotently.

`tests/fixtures/commerce_quickbooks_rdh.json` is a real 19-record subset of
that ledger (GBP and EUR, standard-rated, zero-rated and discounted
invoices) and the suite checks both modes against it. 83 tests pass.

## Commerce records reach this repository through accospace (2026-09-22)

Until now `commerce_import.py` took commerce documents by path only, so the
ecosystem-sync path -- the one this document is about -- carried no sales at
all. accospace's `EcosystemSyncExporter` serialized `organizations` and
`atoms` and simply dropped every commerce record on the floor.

Worse, it did not drop all of them. The commerce loader creates a
counterparty as an `ENTITY` node and `organizations` was defined as "every
`ENTITY` node", so Shopify **retail customers were exported as fincosys group
organizations** and imported here by
`gnc_organizations_from_fincosys_json()` as `GncOrganization` records. One
month of RZL orders produces 78 of them.

accospace now excludes them and carries the records in a `commerce` section
instead (`fincosys/accospace`, `docs/COMMERCE_SYNC_SCHEMA.md`). This side
consumes it:

```bash
# accospace's hypergraph export, commerce section and all
python3 commerce_import.py ../accospace/out/ecosystem_sync.json --out feed.json

# or scan a directory of entity-repository checkouts
python3 commerce_import.py --repos-root ~/fincosys-repos --out feed.json

python3 sync_fincosys.py --feed feed.json --plan-only
```

### What `--repos-root` had to learn from the real corpus

Run against the 43 checked-out repositories it finds 15 record documents and
books 23,135 transactions for DRH, DRHW and RZL into a clean plan. Three
things were needed to get there, each from something the corpus actually
contains:

- **Report captures carry this schema too.** Four QuickBooks documents in
  `entity-regima-dr-h-uk` declare `fincosys-commerce-sync/v1` but hold a
  `report` or `items` block rather than `records` -- a balance sheet, a
  product/service list, two sales summaries. They are not this script's
  input and not errors; they are skipped and counted. A fifth,
  `2026-09-08_ap_aging_detail.json`, *does* carry records but spells its
  entity `entity.entity_code` instead of the schema's `entity.code`, so it
  is reported as unreadable and the run exits non-zero. One malformed file
  no longer stops the other fourteen.

- **The corpus keeps superseded captures on purpose.** RZL holds both the
  109-order Shopify window of 2026-09-06 and the 9,449-order history that
  replaced it, and both the 1,000-row and 13,051-row QuickBooks invoice
  exports. Feeding all of them produced 1,109 duplicate txids and an unclean
  plan. Copies that agree are collapsed -- complete capture over partial,
  then later `generated_at`, with more detail breaking the tie -- and the
  supersession is reported, not silent.

- **Differing detail is not differing figures.** The two QuickBooks exports
  decompose the same invoices differently: the older states total, tax and
  balance, the newer adds subtotal, shipping and discounts. All 1,000
  overlapping invoices agree on every stated figure. So the test for a
  conflict is the amount charged, not the whole decomposition; otherwise a
  thousand real invoices go unbooked over a disagreement that does not
  exist.

Where two captures *do* disagree on the amount charged, neither is booked
and both are named. Across the whole corpus exactly one record does:
`QBO_RZL_INVOICE_52168` (#9592) reads 276.76 with 0.76 outstanding in the
2026-09-06 export and 276.77 fully paid in the 2026-09-07 one. A penny of
rounding and a 76p payment in between -- immaterial, and still not resolved
here, because picking one would answer a question about the evidence
silently.

## Commerce records reach the ecosystem sync (this change)

Until now `scripts/sync_fincosys_ecosystem.py` produced ecosystem-sync
documents that carried **no QuickBooks or Shopify records at all**, however
many the entity repositories held.

The cause was a parameter nobody passed. accospace's `gnucash_ecosystem`
preset has accepted `commerce_record_paths` since the commerce schema
landed, and `include_commerce` is derived from it
(`include_commerce=bool(commerce_record_paths)`). This side called
`gnucash_ecosystem_config(data_dir=...)` and nothing else, so the flag was
always off. Both halves of the integration were built and documented — the
loader on accospace's side, `commerce_import.py` on this one — and the
producer in between never asked for them.

Two new flags close it:

```bash
# name documents, or a directory of them
python scripts/sync_fincosys_ecosystem.py --commerce-records ../entity-rzl/accounting

# or scan a directory of entity-repository checkouts
python scripts/sync_fincosys_ecosystem.py --entity-repos-root ~/fincosys-repos
```

Measured against the 43 checked-out repositories: **18,043 commerce nodes
from 18 record documents** (17,928 records plus 115 counterparty nodes),
against 0 before. The run reports the count, so
a sync that silently carried none again would be visible.

`.github/workflows/sync-fincosys-ecosystem.yml` gained an `entity_repos`
input that checks those repositories out and passes `--entity-repos-root`.
It defaults to the eight repositories known to hold a record document rather
than the whole corpus — checking out forty-odd repositories to read eight
files is not a reasonable default — and each clone is optional, because
access is granted per repository and a missing grant must not fail the sync.

### Ordering the documents is not cosmetic

`CommerceLoader` adds a record once (`if node_id not in hypergraph.nodes`)
and walks its configured paths in **sorted** order, so the first document to
carry a record wins and the winner is decided by filename.

That is the wrong authority. `entity-rzl` holds both a 1,000-row QuickBooks
invoice page and the 13,051-row export that superseded it, and
`2026-09-06_qbo_invoices.json` sorts *before* `2026-09-07_qbo_invoices.json`
— so every record the two share would have been taken from the partial
capture and pinned at the `partial_capture` confidence tier, in a build that
also held the complete one.

`select_commerce_documents()` therefore orders the paths by the rule the
booking side already uses to resolve a duplicate — a complete capture beats
a partial one, and among equals the later `generated_at` wins — which turns
the loader's first-wins into best-capture-wins without changing the loader.
Ordering by path would make the answer depend on where someone happened to
check the repositories out.

Discovery is `commerce_import.discover_documents`, reused rather than
rewritten, so "what counts as a commerce document" has one definition for
both the hypergraph path and the GnuCash-booking path.

### Two silent failures are now reported

`entity.code` is the schema's join key: the loader attaches each record to
the entity node the ecosystem-sync side already created from fincosys's
master data. Two things can go wrong with it and neither said anything.

**A code no entity node carries orphans every record in the document.**
`CommerceLoader._link` returns without adding the edge when a node it needs
is absent — deliberately, because inventing an entity would fabricate one —
so the record nodes are created and attach to nothing.

This is not hypothetical. `MASTER_ENTITIES.json` gives the entity at realm
`1366568670` the code **`RDH`**, listing `DRH` among its `qbo_aliases`. Two
documents in `entity-regima-dr-h-uk` declare the alias as `entity.code`.
Measured on a real build:

| | nodes | with an edge to their entity |
|---|---:|---:|
| `COMM_QBO_RDH_INVOICE_*` | 267 | **267** |
| `COMM_QBO_DRH_INVOICE_*` | 267 | **0** |

**One entity under two codes is counted twice.** Record ids embed the code,
so `QBO_RDH_INVOICE_12311` and `QBO_DRH_INVOICE_12311` are two different
record ids for one invoice. Neither the loader's node-id de-duplication nor
`commerce_import.resolve_duplicates` can see them as the same record, and
both are carried — which is why a corpus-wide plan reports `DRH 267` and
`RDH 267` as separate entities.

> **Corrected 2026-10-19.** This paragraph used to end "58 of the 267 also
> **disagree on the total**, so this is an unresolved conflict that the
> de-duplication machinery is blind to". That is withdrawn: measured against
> the documents, **0 of the 267 pairs disagree on the amount charged.** 58
> write the same figure differently (`15.20` against `15.2`) and 4 differ on
> the *balance* outstanding, because the two captures are six days apart and
> the invoice was paid in between. Neither is a disagreement about what was
> charged. The duplication was real; the conflict was an artefact of
> comparing the figures as text.

`audit_entity_codes()` reports both. It does not adjudicate: which code is
canonical is a question for fincosys's master data, and where two captures
of one invoice disagree on the amount charged, choosing one would answer a
question about the evidence silently.

The second test keys on **the entity's own identity** — `entity.repository`,
or failing that the provider realm — and not on the record id alone. The
distinction is the whole difference between a finding and a false alarm: a
provider's document numbering is scoped to the provider account, so
`QBO_RZI_INVOICE_100` and `QBO_RZL_INVOICE_100` are two unrelated invoices
in two different QuickBooks companies. Keyed on the record id alone the audit
reported **903** collisions across this corpus, of which exactly one was
real. The realm needs both spellings, too: the corpus writes
`provider.realm_id` and `provider.realm` for the same field, and keying on
one of them splits an entity's documents into two anchors — which reads as
no collision at all, the failure the pass exists to catch.

`known_entity_codes()` returns `None` rather than an empty set when the
master data cannot be read, because "no codes are canonical" would report
every document in the corpus as unknown and bury the one real finding.

## The alias is resolved, not just reported (2026-10-19)

Reporting the above was the right first move and it left the records where
they were: 267 of them attached to nothing, in a corpus whose master data
says exactly which entity they belong to. Three things changed.

**`known_entity_codes()` now does what its docstring always said.** It read
"aliases are included because `MASTER_ENTITIES.json` records them
(`qbo_aliases`), and a document using one is a reportable defect rather than
an unrecognised entity" — and then collected `code` only. So `DRH` was
reported as a code fincosys has never heard of, three fields away from the
entry naming it as RDH's QuickBooks alias. An unknown code and an alias are
different findings with different fixes, and `audit_entity_codes()` now
returns them separately (`unknown_codes`, `aliased_codes`).

**accospace's loader resolves the declared code**, from the aliases the
entity nodes themselves carry (see `fincosys/accospace`,
`docs/COMMERCE_SYNC_SCHEMA.md`). Reading them off the graph rather than the
master-data file again binds the resolution to the entities the build
actually loaded. Measured on the 13 record documents the checked-out corpus
holds: **267 of 267** aliased nodes now carry an edge to their entity, and
**no commerce record in the corpus attaches to no entity** (was 267).

**`commerce_import.py --master-entities` resolves it on the booking side**,
which is a different defect with the same cause. The account codes and the
txid are built from `entity.code`, so a corpus-wide run built two sets of
`COMM-*` accounts and booked the same invoices into both — revenue,
receivables and VAT each double-counted. With the map, the canonical code
builds both, so the two captures collide on txid and hand themselves to the
machinery that already knows what to do with a record captured twice:

| | without `--master-entities` | with it |
|---|---:|---:|
| entities booked | 4 (`DRH`, `DRHW`, `RDH`, `RZL`) | **3** |
| accounts | 16 | **12** |
| transactions | 14,042 | **13,785** |
| collapsed as one record captured twice | 999 | **1,256** |
| conflicts, not booked | 1 | **1** |

The 257 transactions that went away are the 267 aliased invoices less the 10
EUR ones that path rejects rather than booking into a GBP account. The single
conflict is unchanged and is the known penny-and-payment disagreement on
`QBO_RZL_INVOICE_52168` — so resolving the alias did not create a conflict or
hide one.

Three things none of this does:

- **It does not rewrite a record id.** The id ties a record back to a file
  sealed by sha256 in its repository's manifest. The booked transaction
  carries `record_id` and `declared_entity_code` in its metadata, and the
  hypergraph node carries `canonical_record_id` beside its own id.
- **It does not resolve an alias that is itself a canonical code**, or one
  two entities both claim. `DRH` and `DRHW` have been conflated in this
  corpus before; a near-name merge is not a recoverable mistake, so both
  cases are refused and reported. The live example is `REZQBO`, which lists
  `REZ` — an entity of its own — as an alias.
- **It does not resolve anything silently when it cannot.** Without
  `--master-entities` the booking run prints that no aliases were resolved
  and what that means, because an entity booked twice in a clean-looking
  plan is the failure this exists to stop.

**One migration consequence, stated rather than discovered.** A book already
applied from a plan built *without* the map holds the aliased invoices twice,
under both `COMMERCE:QBO_DRH_*` and `COMMERCE:QBO_RDH_*` txids, in two sets
of `COMM-*` accounts. The alias txids are no longer produced, so re-applying
with the map adds nothing and removes nothing: those transactions and the
four `COMM-DRH-*` accounts stay until someone deletes them. Idempotency
protects a re-import; it cannot retract a booking already made.

### A `report` block now wins over a `records` array

`entity-regima-dr-h-uk`'s `2026-09-08_ap_aging_detail.json` declares
`report: "ap_aging_detail"` **and** puts its 339 aging rows under `records`
— rows carrying `row_id`, `aging_bucket` and `days_past_due`, and no
`record_id`, `record_type` or `currency`. Read as a record document it is
simply malformed, and it made a corpus-wide `--repos-root` run exit
non-zero over one file.

It is not fixed at the source, on purpose: that capture is sealed by SHA-256
in its repository's own manifest, and editing the artifact to rewrite the
recorded hash would remove exactly the tamper-evidence the manifest exists
to provide (see that repository's
`integrations/sync-logs/2026-09-22_qbo_verification.md`, which records the
same decision). So `discover_documents` recognises it instead: a top-level
`report` or `items` block decides, even when `records` is also present.

The rule is narrow enough to be safe, and that was checked rather than
assumed — across the whole corpus exactly one document carries a `report` or
`items` key alongside records, and **no** genuine record document carries
either. With it, the corpus-wide booking run exits 0 and plans clean: 52
accounts, 16,393 transactions, 999 superseded captures collapsed, and the
one genuine figure conflict (`QBO_RZL_INVOICE_52168`) named and left
unbooked.

## The other half of the loop: placing a document in the repository that owns it (2026-12-07)

This repository could read a commerce document and book it, and accospace
could produce one. Between the two there was nothing. Resolving which entity
repository a document belongs in, writing it at that repository's own
canonical path, and writing the manifest that seals it by SHA-256 was done by
hand on every run — 2026-09-08, 2026-10-05 and 2026-10-20 — and the cost of
that is on the record: the 2026-10-05 documents for six repositories were
refused by the GitHub App grant, lived only on a session container's disk, and
were gone when it was re-provisioned (accospace's
`docs/COMMERCE_SYNC_RUNBOOK.md`, "Re-checked 2026-12-05").

`bindings/python/example_scripts/fincosys_sync/commerce_place.py` closes it:

```bash
# dry run, which is the default
python3 commerce_place.py <document>... --repos-root ~/fincosys-repos

# write it
python3 commerce_place.py <document>... --repos-root ~/fincosys-repos \
    --date 2026-12-07 --apply

# a repository that refuses writes gets the same tree, committed elsewhere
python3 commerce_place.py <document>... --repos-root ~/fincosys-repos \
    --staged-repo entity-rzl \
    --staging-root ~/fincosys-repos/fincosys-core/staging --apply
```

It verifies before it places, and it refuses rather than guess. Each refusal
is a question about the evidence that a placement would otherwise answer
silently:

- **A document that does not book is not placed.** The runbook's bar is
  `rejected: 0` through `commerce_import.py`, and the verification is that
  same `convert()` — not a second implementation of the schema's reconciling
  identity.
- **It will not guess the repository.** Three sources state it: the
  document's `entity.repository`, the destination's own `entity.yaml`
  (`entity.repository_slug`), and `MASTER_ENTITIES.json`'s `canonical_repo`.
  Where the producer and the destination disagree the placement is refused.
  Where the *registry* disagrees it is a **finding** carried on the run and in
  the manifest, and the document is placed where the producer and the
  destination agree — because refusing would stop a sync over a registry
  field, and resolving it would answer a question about fincosys's master
  data.
- **It will not invent the path.** Each entity repository's `entity.yaml`
  declares its canonical paths per source under an explicit policy
  (*"Pipelines must write only to canonical paths declared in this file"*),
  which is honoured as a **check** on the directory rather than read as the
  answer — the file does not say which of `raw_json`, `csv` or `reports` a
  normalized record document belongs in, and the corpus is not uniform: RZL
  keeps its Shopify documents in `accounting/shopify/raw-json/` and DRH its
  recent QuickBooks ones in `accounting/qbo/reports/`. So the directory is
  read from where that repository already keeps documents of that source,
  checked against what its contract allows, and the fallback default is
  stated in the output rather than applied quietly.
- **It places the producer's own bytes.** Not a re-serialization of the
  parsed document: accospace's Shopify normalizer writes `indent=1` and its
  two QuickBooks ones `indent=2`, so no single serialization is right for all
  three. Re-serializing was the first version of this and it placed a file
  whose *content* was identical and whose *bytes* were not — which made the
  sha256 the manifest seals a hash of this script's output rather than of the
  capture, and broke "rebuild it and compare against the producer", the check
  that makes a staged document liftable at all. Both of the 2026-12-07
  documents now rebuild byte-identical from their captures, and the RZL one
  did not before this was fixed.
- **It will not overwrite evidence.** Identical bytes at the destination are
  `unchanged`; different bytes are refused unless `--replace` says that is
  meant. A second `--apply` of the same run changes nothing.
- **It will not write the sync log.** The manifest is derivable from the
  document and the verification; the log is prose about what the capture
  means, and a tool writing it would be fabricating narrative. The expected
  path is printed.

`--master-entities` is optional because the master data is found inside
`--repos-root` when that is a corpus checkout
(`fincosys-core/data/MASTER_ENTITIES.json`). A run that resolves no alias
because nobody passed the path books one entity under two codes, which is the
defect the alias handling exists to prevent.

`--probe-writes` runs `git push --dry-run` per destination and routes a `403`
to `--staging-root`. It is off by default: placing a document should not need
the network. It exists because the grant can only be discovered by trying.

### What it found on its first run

**The registry and the repositories disagree about where RZL's records go.**
`MASTER_ENTITIES.json` gives RZL `canonical_repo: entity-regima-zone-uk`, and
so do `ENTITY_REPO_REGISTRY.json`, `ENTITY_IDENTITY_MAP.json` and
`qbo_entity_registry_overlay.json`. Every one of RZL's seventeen commerce
documents declares `fincosys/entity-rzl`, `entity-rzl/entity.yaml` declares
`repository_slug: entity-rzl`, and `entity-rzl` is the repository holding
them. Which name is canonical is a case-owner call on fincosys's master data;
nothing here changes it.

**Ten of the corpus's repositories refuse writes, not six.** Measured
2026-12-07 by dry-running a push of each designated branch in one pass:
`entity-rzl`, `entity-reu`, `entity-rzi`, `entity-uni`, `entity-rsa` and
`entity-rwd` — the six accospace's runbook has recorded since 2026-09-08 —
and also **`entity-djf`, `entity-regima-zone`, `entity-rezonance` and
`entity-regima-zone-academy`**. Thirty-three others, this repository among
them, accept writes from the same credential in the same pass, so it is still
a per-repository grant on the GitHub App.

### Placed on 2026-12-07

Two captures, both verified and both reproducible:

| Entity | Source | Window | Records | Destination |
|---|---|---|---:|---|
| RDH | QuickBooks realm `1366568670` | 2026-11-23 → 2026-12-07 | 0 | `fincosys/entity-regima-dr-h-uk` `accounting/qbo/reports/` |
| RZL | Shopify `regima-zone.myshopify.com` | 2026-11-30 → 2026-12-07 | 4 (GBP 759.48) | staged in fincosys-core `staging/entity-rzl/`; the repository answers 403 |

The RDH window is **empty and that is the record**: no invoice was raised in
the realm in the fortnight, `RG2611PZ` does not exist a week past its pattern
date of 2026-11-30, and the A/R aging as at 2026-12-07 agrees from the other
side. `record_count: 0` with the window stated is the difference between a
fortnight nobody pulled and one that came back empty — which needed a fix in
accospace, whose connector normalizer refused to write such a document at all
while the runbook said it should.
## A capture whose repository refuses writes reaches here too (2026-11-30)

Access to the entity repositories is granted per repository, and three of the
ones holding commerce records refuse writes: `fincosys/entity-rzl`,
`fincosys/entity-rwd` and `fincosys/entity-rsa` answer **403** to a `git push`
and to the GitHub API (re-tested 2026-11-30, alongside eleven that accept
them). A capture for one of those is laid out in `fincosys-core`'s
`staging/<repo>/` tree exactly as its destination, so it lifts across
unchanged when the grant arrives and every sha256 in its manifest still
verifies after the move.

**Neither side of this integration could see them.** `discover_documents`
globs `accounting/*/raw-json/*.json` and `accounting/*/reports/*.json` under
each directory in `--repos-root`; a staged path sits one directory deeper, so
it matched nothing — and because the globs also find nothing in a repository
that simply holds no captures, a run that skipped 8 documents looked exactly
like a run with nothing to skip.

Measured on the corpus as checked out here:

| | without the staging trees | with them |
|---|---:|---:|
| documents found | 13 | **22** |
| records carried | 10,149 fewer | 9 more documents |
| transactions booked (`commerce_import.py`) | 13,786 | **23,339** |
| collapsed as one record captured twice | 1,256 | **1,366** |
| conflicts, not booked | 1 | **1** |

The 9,553 that were missing are one entity's: the corpus holds RZL's
109-order September 2026 window in `entity-rzl` and the **9,449-order Shopify
history that superseded it** in staging, together with three later incremental
windows and a settlement refresh. So the ecosystem sync and the booking path
both held that entity's first month and not its trading history. RZL goes from
its Shopify bookings from **109 to 9,662** -- the entity from 13,158
transactions to 22,711, its 13,049 QuickBooks invoices being in its own
repository and never the gap -- and the plan is clean (`0` duplicate accounts,
`0` unbalanced). The one conflict is the known penny-and-payment disagreement on
`QBO_RZL_INVOICE_52168` and is the same with and without the staged records,
so reaching them neither created a conflict nor hid one.

Three things this does not do:

- **It does not treat a staged capture as a placed one.** `staged_for` names
  the repository the document is waiting for, on the converter's report and in
  every booked transaction's metadata. The basename cannot say it: a staged
  document and the committed one it is destined to become have the same
  filename by construction, which is what makes the tree lift across.
- **It does not let staging decide which capture is authoritative.** The
  supersession rule gains `staged` as its *last* tiebreak, below
  `generated_at`: at equal completeness and stamp the copy in the owning
  repository leads, and a later staged capture still supersedes an earlier
  committed one. That ordering is the whole point — the other way round would
  pin every shared record to RZL's partial September window while the complete
  history sat in the build.
- **It does not guess the destination from the document.** `entity.repository`
  says which repository owns the entity, never whether this copy has reached
  it, so the destination is read off the path (`staged_destination()`), and a
  trailing directory merely named `staging` is not a staged tree.

`select_commerce_documents()` needed no change: it reuses `discover_documents`
and `_supersession_rank`, which is why both halves moved at once. What did
change is `.github/workflows/sync-fincosys-ecosystem.yml`: `entity_repos`
gains `fincosys/fincosys-core` as the staging holder, and every clone is now
`--filter=blob:none --sparse` with `sparse-checkout set accounting staging`,
because those are the only paths discovery reads and fincosys-core's working
tree is some 2 GB against the 25 MB of staged records in it. That is the same
reasoning the input's existing default follows — checking out forty-odd
repositories to read eight files is not a reasonable default — applied to a
repository that is large rather than numerous.

**It is not a confidence input, and `cognitive_bridge.py` says so.** A
commerce transaction's truth value comes from whether its capture is
complete (`CONFIDENCE_COMMERCE_COMPLETE` / `_PARTIAL`, matching accospace's
`extracted` and `partial_capture` tiers). Where the document is *held* is a
fact about a GitHub grant, not about how well it saw the records, and the
staged tree is byte-for-byte what will be committed — so discounting it would
mark 9,662 of RZL's orders less trustworthy for a reason that has nothing to
do with the evidence. The fact travels on the booked transaction's metadata
instead, and the constant block carries the reasoning so a later pass does
not "fix" it by wiring it in.
## A record states more than the amount charged, and all of it is now read (2026-11-23)

`commerce_import.py` read `amounts` and nothing else. Every bookable record
debited `total` to `COMM-<entity>-AR` and credited revenue, shipping and tax,
and the three other things the schema states about the same record --
`financial_status`, `refunded` and `net_payment`, plus `cancelled_at` -- were
carried into the transaction's metadata or dropped, never read. Each of them
changes what is actually owed.

Measured on `fincosys/entity-rzl`'s own 9,449-order Shopify history (the
2026-09-22 whole-history capture):

| | orders | value |
|---|---:|---:|
| `VOIDED`, nothing received, nothing refunded | 25 | **GBP 4,710.89** |
| `REFUNDED` | 5 | GBP 257.34 refunded of GBP 257.34 |
| `PARTIALLY_REFUNDED` | 12 | GBP 1,073.29 refunded of GBP 3,722.05 |

Booked the old way that is GBP 4,710.89 of revenue and receivables for sales
that were never charged, plus GBP 1,330.63 of refunds the document states and
the ledger never saw. Three changes:

- **A voided record is not booked, and is named.** The status alone does not
  decide: a voided authorization means nothing was captured, so the figures
  have to agree with it (`net_payment` 0 where stated, `refunded` 0). A record
  calling itself voided while stating money received is a contradiction, and
  is booked and reported rather than dropped -- dropping a sale that *was*
  charged is the worse of the two errors available. `net_payment` is absent
  from every QuickBooks record (they state `balance`), so an absent field
  corroborates nothing and only `refunded` is tested.
- **A stated `refunded` books a reversal of its own**, `COMMERCE:<record_id>:REFUND`,
  crediting receivables and debiting a new `COMM-<entity>-REFUNDS`
  (`EXPENSE`, built only for a currency that actually booked one, so a
  document with no refund leaves no empty account behind). Not a netting of
  the sale: the sale as issued and the reversal are both in the ledger and
  either can be traced to the record. The reversal is **not decomposed**
  across revenue, shipping and tax -- the record states one refund figure and
  no split of it, and apportioning it pro rata would invent three figures
  from one.
- **A settled record short of its own total is reported.** `net_payment +
  refunded` against `total`, on a record whose status says it is settled.

### `refunded` is not enough, and that is the subtle part

A Shopify **return** -- goods back, the order credited, no money paid out --
leaves `refunded` at `0.00`. It shows up only in `net_payment`. Order #10675
of 2026-11-16 states `total: "139.5"`, `refunded: "0.0"`,
`net_payment: "63.9"` and reads `PAID`; its one `Refund` document refunds GBP
0.00 against a 63.00 line, and the order's own transactions show a single
manual `SALE` of 63.90 with `totalOutstanding` 0.00. On `refunded` alone it is
a fully collected GBP 139.50 sale.

141 of that history's 9,449 orders fail the test, GBP 8,586.67 in all -- 3 with
nothing received, 138 part-received. The report **names them and does not
adjudicate them**, because a settled record short of its own total is equally
what a document settled outside the provider looks like. Before this change
none of the 141 was visible anywhere.

### A void can retract a booking within a run, and not after

`resolve_duplicates` compares two captures of one record; a voided record
produces no transaction, so there is nothing to compare against and the
earlier capture's booking survived. `convert_paths` now drops a booked
transaction that a **better** capture (`_supersession_rank`: complete beats
partial, then the later `generated_at`) says was voided, and reports it. A
weaker capture cannot void a record a better one books, or a stale partial
window could unbook the live ledger.

entity-rzl holds exactly that pair: three orders its 2026-11-16 capture states
`PENDING` read `VOIDED` on 2026-11-23, **GBP 2,231.88** between them
(#10571 1,710.00, #10642 338.10, #10660 183.78).

The limit is stated rather than left to be discovered: this works on the
transactions a run produces. A transaction already applied to a book stays
until someone deletes it -- idempotency protects a re-import, it cannot
retract a booking already made.

### Verified

- **Both fork's suites pass**, 166 tests here (151 before), with 15 new cases each
  covering the behaviour above against the figures quoted here.
- **The corpus-wide run is unchanged in shape and still clean**: `--repos-root`
  over the 43 checked-out repositories with `--master-entities` (13 record
  documents discovered, 5 report captures skipped), 20 accounts, 13,797
  transactions, 1,266 captures collapsed, 0 rejected, the one known
  figure conflict (`QBO_RZL_INVOICE_52168`) named and unbooked, and
  `plan is clean: True`. In the *committed* corpus exactly one record is
  reported settled-short (#10364, charged 480.73 against 364.33 received) and
  there are no voided or refunded records at all -- the measured scale above
  lives in the capture that is staged rather than placed, because
  `fincosys/entity-rzl` refuses writes.
- **The two documents captured the same day book clean**: RDH's
  2026-11-23 QuickBooks invoices (2 records, 0 rejected) and RZL's
  2026-11-23 Shopify window (14 records, 0 rejected, #10675 named settled
  short).

The schema side of the contract is stated in `fincosys/accospace`,
`docs/COMMERCE_SYNC_SCHEMA.md` ("The settlement fields are part of the
contract, not decoration"), together with a fourth producer,
`scripts/shopify_settlement_refresh.py`, which says what the provider now
says about orders a capture already holds. Of the 196 RZL orders held at
2026-11-23, **43 no longer read as captured**; it writes that as a report
capture (`report: "settlement_refresh"`), which `discover_documents` skips,
so a settlement note can never be booked as a sale.
## QuickBooks general ledgers reach GnuCash (2026-11-16)

`commerce_import.py` books QuickBooks *invoices* into four summary accounts
per entity. Since 2026-10-27 fincosys has also placed each QuickBooks
company's **whole general ledger** in the entity repositories, as Meridian
captures (`accounting/qbo/meridian/<captured>/`, schema
`fincosys.qbo_meridian_capture.v1`), and nothing here read them.
`meridian_import.py` does: every QuickBooks account becomes a GnuCash
account, every QuickBooks transaction one GnuCash transaction whose splits
are its postings, in the feed shape `sync_fincosys.py --feed` already plans.

```bash
python3 meridian_import.py --repos-root ~/fincosys-repos \
    --master-entities ../fincosys-core/data/MASTER_ENTITIES.json \
    --account-types RST=../fincosys-core/data/qbo/coa_schema/live_RST_2026-10-29-applied.tsv \
    --account-types SLG=../fincosys-core/data/qbo/coa_schema/live_SLG_2026-10-29-applied.tsv \
    --out gl_feed.json
python3 sync_fincosys.py --feed gl_feed.json --plan-only
```

Measured on the checkouts of 2026-11-16 (17 captures of six companies; the
other 16 QuickBooks companies' canonical repositories were not checked out):

| entity | capture | postings | accounts | transactions | bank accounts tied |
|---|---|---:|---:|---:|---:|
| RST | 2026-11-11b | 57,897 | 158 | 16,241 | 17 of 17 |
| RDH | 2026-10-27 | 29,015 | 154 | 9,759 | 24 of 24 |
| SLG | 2026-11-11 | 8,437 | 38 | 2,607 | 8 of 8 |
| DRHW | 2026-10-27 | 5,382 | 25 | 910 | 4 of 4 |
| REG | 2026-11-11 | 2,080 | 27 | 279 | 12 of 12 |
| REZQBO (ZoE) | 2026-10-27 | 80 | 10 | 39 | 5 of 5 |

**The plan is clean on both planners: 412 accounts, 29,835 transactions,
every one balanced, 0 duplicate txids, 0 unknown accounts.**

What is checked before anything is booked, each with a test:

- **The capture is what its manifest says.** The decompressed CSV's SHA-256
  and posting count must equal the manifest's; a capture that does not is
  refused.
- **A transaction is the postings sharing `(txn_type, txn_type_id)`.**
  QuickBooks numbers ids per type, so Deposit 1 and Journal Entry 1 are two
  transactions. Each must net to zero in the home currency (all 29,835 do);
  one that does not is named and left out. Each capture must net to zero, or
  the report says it may be cut short.
- **Every bank account ties to a second report.** The capture's bank ledger
  is a separate GeneralLedger report fetched for bank-type accounts only.
  Each bank account's net in the feed equals its net there, to the cent, on
  all 70 bank accounts above.
- **One company, one capture.** A company is placed in its canonical
  repository and its mirrors (RST in `entity-rst` and
  `entity-regima-skin-treatments`). The newest capture wins (9 older ones
  reported superseded); byte-identical copies book once (2); copies of one
  capture that differ are a conflict and the company is not booked (none).

**Account types** are not in the GL report. Each account records which source
decided it (`type_basis`): an account list (the capture repository's own
`Account.csv` / `accounts.json`, or a list named with `--account-types`;
341 accounts), the bank ledger (19), QuickBooks' system names (2), the
Pastel class of a Sage code (1), the programme's clearing and
"Payments with" accounts by name (39, typed as assets: their QuickBooks type
is held nowhere), QuickBooks template names (6), and "Not Specified", the
section QuickBooks gives zero-amount postings with no account (2). **2 are
unresolved**: ZoE's `2900`/`2990` agglomeration threads, booked as assets
and counted. RST's own `Account.csv` of 2026-09-10 types only 8 of its 158
accounts, because the rest were created by the chart-schema apply of
2026-10-29; that is why fincosys-core's `coa_schema/live_*-applied.tsv` is
the list to pass for RST and SLG.

Three things it does not do:

- **Foreign currency.** QuickBooks reports postings in the home currency; the
  foreign currency and rate (RDH holds USD and ZAR postings) go into the split
  memo and the transaction metadata. The book is a home-currency book.
- **Rewrite a transaction QuickBooks changed after it was booked.** The txid
  is the QuickBooks identity (`QBO-GL:<entity>:<realm>:<type>:<id>`), so
  re-applying is idempotent and an edited transaction is skipped, not
  updated. Each carries `content_sha256` over its postings so a later run can
  name which booked transactions have changed.
- **Merge with the commerce feed.** The ledger already holds every QuickBooks
  invoice `commerce_import.py` books. Applying both feeds for one entity to
  one book double-counts its sales; the report names the entities where that
  would happen (DRHW and RDH on this corpus). Use separate books.

Not yet done: accospace reads no Meridian capture, so the hypergraph export
carries the commerce records and not the ledgers. That is the next step on
accospace's side (a ledger loader beside `loaders/commerce.py`).
