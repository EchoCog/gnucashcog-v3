#!/usr/bin/env python3
"""Place a verified commerce document in the fincosys repository that owns it.

``commerce_import.py`` is the *consumer* end of the commerce schema: it reads
a ``fincosys-commerce-sync/v1`` document and books it. accospace's three
normalizers are the *producer* end: they turn a QuickBooks or Shopify capture
into such a document. Between the two there was nothing, and the step was
done by hand each time -- resolve which entity repository the document belongs
in, put it at that repository's own canonical path, and write the manifest
that seals it by SHA-256.

Doing it by hand cost something measurable. accospace's commerce runbook
records three runs (2026-09-08, 2026-10-05, 2026-10-20); the 2026-10-05
documents for six repositories were refused by the GitHub App grant, lived
only on a session container's disk, and were gone when it was re-provisioned.
A tool that places them makes the step repeatable, and -- with
``--staging-root`` -- gives a document whose repository refuses writes a
committed home laid out exactly as the destination, so it lifts across
unchanged when the grant arrives.

What it will not do
-------------------

**It will not place a document that does not book.** The runbook's bar is
``rejected: 0`` through ``commerce_import.py``; a document failing the
schema's reconciling identity on any record is a data problem to record, not
to file away. The verification runs first and a rejection refuses the
placement.

**It will not guess which repository a document belongs in.** Three sources
state it and they do not all agree:

* the document's own ``entity.repository``, written by the producer;
* the destination repository's ``entity.yaml``, which declares its own
  ``entity.repository_slug`` -- the repository speaking about itself;
* fincosys's ``MASTER_ENTITIES.json`` ``canonical_repo``.

For RZL the first two say ``entity-rzl``, which is the repository holding all
seventeen of its commerce documents, and the third says
``entity-regima-zone-uk`` (so do ``ENTITY_REPO_REGISTRY.json`` and
``ENTITY_IDENTITY_MAP.json``). So a registry disagreement is **reported** --
on the run and in the manifest -- and the document is placed where the
producer and the destination agree. Where *those two* disagree the placement
is refused: the producer and the destination cannot both be right about where
the document goes, and a near-name repository is not a recoverable place to
put evidence. ``--repository`` answers either case explicitly.

**It will not invent the path.** Each entity repository's ``entity.yaml``
declares its canonical paths per source, under an explicit contract --
*"Pipelines must write only to canonical paths declared in this file unless
the schema is intentionally extended"* -- so the destination is read from
there. Failing that it is read from where the repository already keeps
documents of that source, which is not uniform across the corpus: RZL's
Shopify documents are under ``accounting/shopify/raw-json/``, DRH's
QuickBooks ones under ``accounting/qbo/reports/`` *and*
``accounting/qbo/raw-json/``. Failing both, the default is stated in the
output rather than applied quietly.

**It will not write the sync log.** The manifest is derivable from the
document and the verification; the log is prose about what the capture means,
and a tool writing it would be fabricating narrative. The expected path is
printed so the run can write it.

Usage::

    # dry run, which is the default
    python3 commerce_place.py <document>... --repos-root ~/fincosys-repos

    # write it
    python3 commerce_place.py <document>... --repos-root ~/fincosys-repos \\
        --date 2026-12-07 --apply

    # a repository that refuses writes gets the same tree, committed elsewhere
    python3 commerce_place.py <document>... --repos-root ~/fincosys-repos \\
        --staged-repo entity-rzl \\
        --staging-root ~/fincosys-repos/fincosys-core/staging --apply
"""
Place a verified ``fincosys-commerce-sync/v1`` document into the fincosys
entity repository it belongs to, and write the manifest beside it.

This is the third leg of the commerce path. The first two already exist:

``fincosys/accospace``            produces the document -- three normalizers,
``scripts/normalize_*.py``        one per provider shape (see that repo's
                                  ``docs/COMMERCE_SYNC_RUNBOOK.md``)
``commerce_import.py`` here       reads it, books it double-entry, and
                                  refuses to plug a record whose components
                                  do not reconcile to its own total
this script                       decides *where* the document goes, writes
                                  it there, and seals it by SHA-256 in the
                                  repository's own manifest

Why that last step is a tool and not a copy command
---------------------------------------------------

Every one of the six RZL windows and the RDH captures before 2026-12-07 was
placed by hand: the producer's ``--out`` was pointed straight at a path
inside an entity checkout, and the manifest was typed afterwards. Three
things went wrong often enough to be worth automating away:

* **A document was written somewhere nothing reads.** The canonical paths
  are per-source (``accounting/shopify/raw-json`` versus
  ``accounting/qbo/reports``) and a document one directory out is invisible
  to ``commerce_import.py --repos-root``, to the ecosystem sync, and to
  every consumer downstream of them. It is not an error anywhere; it is
  simply absent.

* **The manifest's SHA-256 was computed over a file that was then rewritten.**
  The hash is the only tamper-evidence the corpus has for these captures
  (see ``entity-regima-dr-h-uk``'s own
  ``integrations/sync-logs/2026-09-22_qbo_verification.md``), and a hash
  taken before a final edit seals the wrong bytes while looking right.

* **An unverified document was committed.** "A document is not finished until
  it books" is the runbook's rule, and the only thing that enforced it was
  remembering to run the importer first. Here the booking *is* the placement
  step: a document whose records do not reconcile is not written at all.

What it deliberately does not do
--------------------------------

**It does not write the sync log.** ``integrations/sync-logs/`` holds prose
about what a capture means -- which orders settled, what the window did not
cover, what a zero-record window says about the ledger as opposed to about
the capture. None of that is derivable from the document, and a tool that
generated it would be inventing the one artifact in the pair that carries
judgement. The log is written by the run, by hand, next to what this places.

**It does not commit or push.** Where the document lands is a decision this
makes; whether that lands on a branch is the operator's.

Usage
-----

::

    # dry run (the default): resolve, verify, and print what would be written
    python3 commerce_place.py <document>... \\
        --repos-root ~/fincosys-repos \\
        --master-entities ../../../../fincosys-core/data

    # write it
    python3 commerce_place.py <document>... \\
        --repos-root ~/fincosys-repos \\
        --master-entities ../../../../fincosys-core/data \\
        --note "Placed by the scheduled run of 2026-12-14." --apply

    # stage instead, for a repository that answers 403 on push
    python3 commerce_place.py <document>... \\
        --staged-repo ../../../../fincosys-core/staging \\
        --repo-name entity-rzl --apply

Ten of the corpus's repositories refuse writes from the GitHub App (measured
2026-12-07; ``entity-rzl`` among them). ``--staged-repo`` writes the same
tree, at the same repository-relative paths, under a staging root -- so the
documents lift across byte-for-byte once the grant arrives and their
manifests' hashes still verify.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from collections import OrderedDict
from datetime import date, datetime, timezone
from pathlib import Path

MANIFEST_SCHEMA = "fincosys-commerce-sync-manifest/v1"

#: Where a document of each source goes when the destination repository holds
#: none to read the convention from. Stated, never silent -- the output says
#: the default was used.
DEFAULT_SUBDIR = {
    "shopify": ("shopify", "raw-json"),
    "quickbooks": ("qbo", "reports"),
}

#: The document's ``source`` against the block ``entity.yaml`` declares for
#: it. The schema says ``quickbooks``; the repositories say ``quickbooks``
#: too, but keep its files under ``accounting/qbo``.
CONTRACT_BLOCK = {
    "shopify": "shopify",
    "quickbooks": "quickbooks",
}

COMMERCE_IMPORT_PATH = Path(__file__).resolve().parent / "commerce_import.py"


def load_commerce_import():
    """Load commerce_import.py by path, not through its package.

    ``bindings/python/__init__.py`` imports the built GnuCash bindings, so a
    normal package import needs a built GnuCash. This script is pure Python
    and must run without one -- the same reason
    ``scripts/sync_fincosys_ecosystem.py`` loads it this way.
    """
    if not COMMERCE_IMPORT_PATH.exists():
        raise SystemExit(
            "commerce_import.py not found at {}; it ships beside this "
            "script".format(COMMERCE_IMPORT_PATH)
        )
    spec = importlib.util.spec_from_file_location(
        "fincosys_commerce_import", COMMERCE_IMPORT_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
import json
import os
import sys
from collections import OrderedDict
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import commerce_import as ci  # noqa: E402

#: What this writes into each manifest's ``run.placed_by``. The two forks
#: carry the same script under different names, and a manifest that says
#: which one placed it is the only record of that.
PLACED_BY = "gnucashcog-v3 commerce_place.py"

MANIFEST_SCHEMA = "fincosys-commerce-sync-manifest/v1"

#: Where a document goes inside its entity repository, by the source it
#: declares. These are the paths the corpus already uses and that
#: ``commerce_import.ENTITY_REPO_GLOBS`` searches; a document placed
#: anywhere else is not an error anywhere, it is just unread.
SOURCE_DESTINATIONS = {
    "shopify": "accounting/shopify/raw-json",
    "quickbooks": "accounting/qbo/reports",
}

#: Where a *report* goes -- a document carrying a top-level ``report`` key,
#: which states something about captures already held and carries no
#: ``records`` at all (see accospace's ``COMMERCE_SYNC_SCHEMA.md``, "Report
#: documents"). It does not belong beside the captures: a consumer reading
#: ``raw-json`` reads captures, and a record-less document sitting there reads
#: as a capture of nothing. The corpus already files RZL's two settlement
#: refreshes under ``reports``; this is that path, by source.
REPORT_DESTINATIONS = {
    "shopify": "accounting/shopify/reports",
    "quickbooks": "accounting/qbo/reports",
}

#: Manifests and sync logs sit together, one directory per kind, named
#: ``<date>_<source>_sync.<ext>``.
MANIFEST_DIR = "integrations/manifests"

#: The money keys a manifest's ``artifacts[].totals`` carries, in the order
#: the corpus's manifests print them. A key no record states is left out
#: rather than written as zero: absent and zero are different claims.
TOTAL_KEYS = (
    "subtotal",
    "discounts",
    "shipping",
    "shipping_gross",
    "shipping_discounts",
    "tax",
    "total",
    "refunded",
    "net_payment",
)


def repo_slug(repository):
    """The checkout directory name a document's ``repository`` field names.

    Documents state it owner-qualified (``fincosys/entity-rzl``); a checkout
    is the bare name. Both forms are accepted so a document is never refused
    over a prefix.
    """
    if not repository:
        return None
    return str(repository).rstrip("/").split("/")[-1]


def canonical_repos(master_entities_dir):
    """Map entity code -> ``canonical_repo`` from fincosys's master data.

    Returns ``{}`` when the file has no entities block, rather than raising:
    an unreadable registry is reported by the caller as "no cross-check was
    made", which is a weaker claim than a wrong cross-check.
    """
    path = os.path.join(master_entities_dir, "MASTER_ENTITIES.json")
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    entities = data.get("entities") or []
    if isinstance(entities, dict):
        entities = list(entities.values())
    mapping = {}
    for entity in entities:
        code = entity.get("code")
        repo = entity.get("canonical_repo")
        if code and repo:
            mapping[code] = repo_slug(repo)
    return mapping


def sha256_bytes(payload):
    return hashlib.sha256(payload).hexdigest()


def document_bytes(document):
    """Serialize a document for a test fixture. **Not** used to place one.

    A placement copies the producer's own bytes verbatim (see
    ``read_document``), because no single serialization is right for all
    three of accospace's normalizers: the Shopify one writes ``indent=1``
    and the two QuickBooks ones ``indent=2``. Re-serializing produced a
    document whose content was identical and whose bytes were not, so the
    sha256 the manifest seals it with was a hash of this script's output
    rather than of the capture -- and "rebuild it and compare" against the
    producer, which is what makes a staged document liftable, failed.
    """
    return (
        json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def read_document(path, commerce_import):
    """Return ``(document, bytes)`` -- the parsed document and the file as-is.

    The bytes are what gets placed. The parse is for verification only.
    """
    document = commerce_import.load_commerce_document(path)
    return document, Path(path).read_bytes()


def find_master_entities(repos_root, explicit=None):
    """Locate ``MASTER_ENTITIES.json``.

    When ``--repos-root`` is a corpus checkout the master data is inside it,
    so it is found rather than asked for: a run that resolves no alias
    because nobody passed the path books one entity under two codes, which
    is the defect ``commerce_import``'s alias handling exists to prevent.
    """
    if explicit:
        path = Path(explicit)
        if path.is_dir():
            path = path / "MASTER_ENTITIES.json"
        if not path.is_file():
            raise SystemExit("{}: no MASTER_ENTITIES.json".format(explicit))
        return path, "named"

    if not repos_root:
        return None, "not given"

    for relative in (
        "fincosys-core/data/MASTER_ENTITIES.json",
        "fincosys/data/MASTER_ENTITIES.json",
        "fincodat/data/MASTER_ENTITIES.json",
        "data/MASTER_ENTITIES.json",
    ):
        candidate = Path(repos_root) / relative
        if candidate.is_file():
            return candidate, "found under --repos-root"
    return None, "not found under --repos-root"


def read_master_entities(path):
    """Return ``{code: entity}`` from fincosys master data."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    entities = data if isinstance(data, list) else data.get("entities", data)
    if isinstance(entities, dict):
        entities = list(entities.values())
    if not isinstance(entities, list):
        raise SystemExit("{}: no entities array".format(path))
    by_code = OrderedDict()
    for entity in entities:
        if not isinstance(entity, dict):
            continue
        code = entity.get("code") or entity.get("entity_code")
        if code:
            by_code[code] = entity
    return by_code


def repo_name(value):
    """``fincosys/entity-rzl`` -> ``entity-rzl``; a bare name is kept."""
    if not value:
        return None
    return str(value).rstrip("/").rsplit("/", 1)[-1] or None


def read_entity_contract(repo_root):
    """Read a repository's own ``entity.yaml``, or ``None``.

    This is the repository speaking about itself: its slug, and the canonical
    path for each source, under a path policy that says pipelines must write
    only to the paths it declares. Without PyYAML it cannot be read, and the
    run says so rather than quietly falling back.
    """
    path = Path(repo_root) / "entity.yaml"
    if not path.is_file():
        return None, "no entity.yaml in {}".format(repo_root)
    try:
        import yaml
    except ImportError:
        return None, "PyYAML is not installed, so entity.yaml was not read"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            contract = yaml.safe_load(fh)
    except (OSError, ValueError) as exc:
        return None, "{}: {}".format(path, exc)
    if not isinstance(contract, dict):
        return None, "{}: not a mapping".format(path)
    return contract, None


def contract_slug(contract):
    if not contract:
        return None
    return repo_name((contract.get("entity") or {}).get("repository_slug"))


def resolve_repository(document, entity_code, master, override=None):
    """Return ``(repo, basis, conflict)`` -- the candidate destination.

    The candidate is the producer's statement, or the master data's where the
    document names none. Whether the destination agrees is checked against
    its own ``entity.yaml`` once the checkout is in hand
    (``confirm_repository``), and a registry disagreement is carried as a
    finding rather than resolved here.
    """
    if override:
        return repo_name(override), "named on the command line", None

    declared = repo_name((document.get("entity") or {}).get("repository"))
    canonical = repo_name((master.get(entity_code) or {}).get("canonical_repo"))

    if declared:
        basis = "the document's entity.repository"
        if canonical and canonical == declared:
            basis += ", which MASTER_ENTITIES agrees with"
        return declared, basis, None
    if canonical:
        return canonical, "MASTER_ENTITIES canonical_repo", None
    return (
        None,
        None,
        "neither the document nor MASTER_ENTITIES names a repository for "
        "{}".format(entity_code),
    )


def confirm_repository(repo, contract, contract_problem, entity_code, master,
                       override=None):
    """Return ``(findings, conflict)`` for a candidate destination.

    ``conflict`` refuses the placement; a finding is recorded and the
    placement goes ahead.
    """
    findings = []
    slug = contract_slug(contract)
    canonical = repo_name((master.get(entity_code) or {}).get("canonical_repo"))

    if slug and slug != repo:
        if override:
            findings.append(
                "{} declares repository_slug {}, which --repository "
                "overrode".format(repo, slug)
            )
        else:
            return findings, (
                "the document names {} and that checkout's entity.yaml "
                "declares repository_slug {}; pass --repository to say "
                "which".format(repo, slug)
            )
    if contract_problem:
        findings.append(contract_problem)
    if canonical and canonical != repo:
def document_bytes(path):
    """The exact bytes to place.

    The producer's output is placed unchanged -- not re-serialized -- so the
    hash in the manifest is a hash of a file that can be reproduced by
    re-running the producer, which is what ``--generated-at`` exists for.
    """
    with open(path, "rb") as fh:
        return fh.read()


def record_totals(document):
    """Sum each money key across a document's records.

    ``None`` when the document carries no records: a totals block of zeroes
    would read as "nine figures, all nil" where the truth is "nothing to
    total".
    """
    records = document.get("records") or []
    if not records:
        return None
    sums = OrderedDict()
    for key in TOTAL_KEYS:
        stated = [
            (record.get("amounts") or {}).get(key)
            for record in records
        ]
        present = [value for value in stated if value not in (None, "")]
        if not present:
            continue
        total = Decimal("0")
        for value in present:
            total += Decimal(str(value))
        sums[key] = str(total)
    return sums or None


def window_entries(document):
    """The document's window, in the shape ``run.windows`` holds it."""
    window = document.get("window") or {}
    return {
        "from": window.get("from"),
        "to": window.get("to"),
        "basis": window.get("basis"),
        "complete": bool(window.get("complete", False)),
        "records_from": window.get("records_from"),
        "records_to": window.get("records_to"),
    }


def describe_rejection(rejection):
    """One rejection as a line of prose.

    ``commerce_import`` returns these as dicts carrying the record id, the
    reason and the figures that failed; a refusal message that printed the
    dict would bury the reason in punctuation.
    """
    if not isinstance(rejection, dict):
        return str(rejection)
    parts = [str(rejection.get("record_id"))]
    reason = rejection.get("reason")
    if reason:
        parts.append(str(reason))
    return ": ".join(parts)


def verify_booking(document, label):
    """Book the document through ``commerce_import`` and report the outcome.

    Returns ``(verification, rejections)``. A non-empty rejection list is a
    refusal, not a warning: the importer rejects exactly the records whose
    stated components do not reconcile to their own stated total, and a
    document holding one is a data problem to resolve at the producer, not
    something to seal a hash over.
    """
    _accounts, transactions, report = ci.convert(document, source_path=label)
    rejections = list(report.get("rejected") or [])
    verification = {
        "tool": "commerce_import.py (convert) in this repository",
        "records": report.get("records_total", 0),
        "booked": len(transactions),
        "rejected": len(rejections),
        "all_records_booked": not rejections,
    }
    skipped = (
        report.get("skipped_aggregates", 0)
        + report.get("skipped_not_bookable", 0)
    )
    if skipped:
        # Aggregates restate the same revenue the order records carry and are
        # skipped on purpose (see commerce_import.py's header). Say so on the
        # manifest, so "records 20, booked 14" does not read as data loss.
        verification["skipped_not_booked"] = skipped
    return verification, rejections


def resolve_destination(document, path, canonical, repo_name=None):
    """Decide which repository a document goes to.

    Returns ``(slug, findings, refusal)``. ``refusal`` is a message when the
    destination cannot be settled from the evidence; the caller then places
    nothing for this document.

    The registry and the repositories genuinely disagree about one entity in
    this corpus: ``MASTER_ENTITIES.json`` gives RZL ``canonical_repo:
    entity-regima-zone-uk`` while all seventeen of RZL's commerce documents
    declare ``fincosys/entity-rzl``, which is the repository that holds them.
    Guessing either way writes a document into a tree nothing reads, so this
    refuses and asks, and records the disagreement on the manifest when the
    operator answers.
    """
    code = document["entity"]["code"]
    declared = repo_slug((document.get("entity") or {}).get("repository"))
    registry = canonical.get(code) if canonical is not None else None
    findings = []

    if not declared and not repo_name:
        return None, findings, (
            "{}: document declares no entity.repository and no --repo-name "
            "was given, so there is nothing that says where it goes"
            .format(path)
        )

    if declared and registry and declared != registry:
        if not repo_name:
            return None, findings, (
                "{}: the document says {} and MASTER_ENTITIES says {} for {}; "
                "pass --repo-name to say which, rather than having this guess"
                .format(path, declared, registry, code)
            )
        findings.append(
            "MASTER_ENTITIES gives {} canonical_repo {}, which is not where "
            "this document goes ({}); the registry and the repositories "
            "disagree and that is not resolved here".format(
                entity_code, canonical, repo)
        )
    return findings, None


def existing_document_dirs(repo_root, source, commerce_import):
    """Where this repository already keeps record documents of this source.

    Read, not assumed: the corpus is not uniform about ``raw-json`` against
    ``reports``, and a tool that picks one files a document where the
    repository's other documents are not.
    """
    root = Path(repo_root)
    if not root.is_dir():
        return []
    schema = commerce_import.SCHEMA
    seen = OrderedDict()
    for pattern in commerce_import.ENTITY_REPO_GLOBS:
        for candidate in sorted(root.glob(pattern)):
            try:
                with open(candidate, "r", encoding="utf-8") as fh:
                    held = json.load(fh)
            except (OSError, ValueError):
                continue
            if not isinstance(held, dict) or held.get("schema") != schema:
                continue
            if held.get("report") or held.get("items"):
                continue
            if held.get("source") != source:
                continue
            seen.setdefault(str(candidate.parent.relative_to(root)), True)
    return list(seen)


def contract_source_dirs(contract, source):
    """Every canonical directory ``entity.yaml`` declares for this source.

    Used as a check, not as the answer. The block declares ``raw_json``,
    ``csv``, ``reports`` and ``workbooks``, and which of them a *normalized
    record document* belongs in is not something the file says: RZL keeps
    its Shopify documents in ``raw-json`` and DRH its recent QuickBooks ones
    in ``reports``. So the corpus decides the directory and the contract
    decides whether that directory is one the repository allows -- which is
    what its path policy actually asks ("Pipelines must write only to
    canonical paths declared in this file").
    """
    if not contract:
        return None
    block = contract.get(CONTRACT_BLOCK.get(source, source))
    if not isinstance(block, dict):
        return None
    paths = block.get("canonical_paths")
    if not isinstance(paths, dict):
        return None
    return {
        str(value).strip("/")
        for key, value in paths.items()
        if key != "root" and value
    }


def contract_dir(contract, key, default):
    """A top-level canonical path from ``entity.yaml``, or ``default``."""
    paths = (contract or {}).get("canonical_paths")
    if isinstance(paths, dict) and paths.get(key):
        return str(paths[key]).strip("/")
    return default


def destination_relpath(repo_root, document, basename, commerce_import):
    """Return ``(relative path, basis)`` for the document inside its repo."""
    source = document.get("source", "unknown")
    held = existing_document_dirs(repo_root, source, commerce_import)
    if len(held) == 1:
        return "{}/{}".format(held[0], basename), "where this repository's " \
            "other {} documents are".format(source)
    if len(held) > 1:
        # More than one is the corpus's own inconsistency, not something to
        # resolve here. Prefer the default of the two if it is among them, so
        # the choice is the stated one rather than whichever sorted first.
        default = DEFAULT_SUBDIR.get(source)
        if default:
            preferred = "accounting/{}/{}".format(*default)
            if preferred in held:
                return (
                    "{}/{}".format(preferred, basename),
                    "the stated default; this repository keeps {} documents "
                    "in {}".format(source, ", ".join(held)),
                )
        return (
            "{}/{}".format(held[0], basename),
            "the first of {}, which this repository uses for {} "
            "documents".format(", ".join(held), source),
        )

    default = DEFAULT_SUBDIR.get(source)
    if not default:
        return None, "no convention held and no default for source {!r}".format(source)
    return (
        "accounting/{}/{}/{}".format(default[0], default[1], basename),
        "the stated default (this repository holds no {} document to read "
        "the convention from)".format(source),
    )


def verify_bookable(document, label, commerce_import, per_currency_accounts,
                    entity_aliases):
    """Book the document and return its report, or raise on a rejection."""
    _, transactions, report = commerce_import.convert(
        document,
        source_path=label,
        per_currency_accounts=per_currency_accounts,
        entity_aliases=entity_aliases,
    )
    return transactions, report


def push_is_refused(repo_root):
    """Whether ``git push`` to this checkout's origin answers 403.

    Opt-in (``--probe-writes``) because a placement tool should not reach the
    network by default. It exists because the whole reason this script has a
    staging path is a per-repository grant that can only be discovered by
    trying: ten of the corpus's repositories refuse writes from a session
    that writes thirty-three others.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "push", "--dry-run", "origin",
             "HEAD:refs/heads/commerce-place-write-probe"],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "probe failed: {}".format(exc)
    output = (result.stderr or "") + (result.stdout or "")
    if "403" in output:
        return True, "git push --dry-run answers 403"
    if result.returncode == 0:
        return False, "git push --dry-run succeeds"
    return None, "probe inconclusive: {}".format(output.strip().splitlines()[-1:])


def manifest_for(placements, run_date, run_note=None):
    """Build one manifest per (repository, source) from its placements."""
    manifests = OrderedDict()
    for placement in placements:
        key = (placement["repo"], placement["source"])
        document = placement["document"]
                code, registry, repo_name)
        )

    slug = repo_name or declared
    if repo_name and declared and repo_name != declared and not findings:
        findings.append(
            "placed into {} although the document declares {}".format(
                repo_name, declared)
        )
    return slug, findings, None


def destination_path(document, dest_subdir=None):
    """The repository-relative directory a document's source puts it in.

    A document carrying ``report`` is a restatement of captures already held,
    not a capture, and goes under ``reports`` rather than beside them. Routing
    it to the captures directory is the script's own first failure mode --
    "written somewhere nothing reads" -- in the one case where the document
    looks almost right: it lands in a real directory, under a sensible name,
    and every consumer that reads captures then finds a document with no
    records in it.
    """
    source = document.get("source")
    if dest_subdir:
        return dest_subdir, None
    if document.get("report"):
        subdir = REPORT_DESTINATIONS.get(source)
        if not subdir:
            return None, (
                "source {!r} has no canonical report destination here; pass "
                "--dest-subdir to say where report {!r} goes".format(
                    source, document.get("report"))
            )
        return subdir, None
    subdir = SOURCE_DESTINATIONS.get(source)
    if not subdir:
        return None, (
            "source {!r} has no canonical destination here; pass "
            "--dest-subdir to say where it goes".format(source)
        )
    return subdir, None


def plan_placement(paths, canonical, repo_name=None, dest_subdir=None,
                   note=None, manifest_date=None, extra_findings=None):
    """Work out every file this run would write, and why.

    Nothing is written here. The returned plan is what ``--apply`` executes
    and what a dry run prints, so the two cannot describe different work.

    ``extra_findings`` are things the *run* knows and the document cannot
    state -- that a back-dated posting defeated an earlier window's basis,
    say. They go on every manifest this run writes, because a finding the
    operator has to remember is a finding that is lost.
    """
    placements = []
    refusals = []
    # Several documents of one entity, source and date share one manifest, as
    # several artifacts -- a run that places two captures writes one record of
    # that run, not two that each omit the other.
    manifests = OrderedDict()

    for path in paths:
        try:
            document = ci.load_commerce_document(path)
        except (OSError, ValueError) as exc:
            refusals.append(str(exc))
            continue

        slug, findings, refusal = resolve_destination(
            document, path, canonical, repo_name=repo_name)
        if refusal:
            refusals.append(refusal)
            continue

        subdir, subdir_refusal = destination_path(document, dest_subdir)
        if subdir_refusal:
            refusals.append("{}: {}".format(path, subdir_refusal))
            continue

        verification, rejections = verify_booking(document, path)
        if rejections:
            refusals.append(
                "{}: {} record(s) do not reconcile to their own total and "
                "were not placed: {}".format(
                    path, len(rejections),
                    "; ".join(describe_rejection(r) for r in rejections[:3]))
            )
            continue

        payload = document_bytes(path)
        rel_path = "{}/{}".format(subdir, os.path.basename(path))
        source = document.get("source")
        date = manifest_date or (document.get("generated_at") or "")[:10]
        if not date:
            refusals.append(
                "{}: document states no generated_at and no --manifest-date "
                "was given, so the manifest has no date to be filed under"
                .format(path))
            continue

        # A report gets its own manifest, keyed by the report kind. Sharing
        # the captures' manifest for the same date would overwrite it with
        # one reading "0 records, 0 booked" -- a manifest that seals the
        # report and loses the capture it was meant to seal.
        key = (slug, document["entity"]["code"], source, date,
               document.get("report") or "")
        manifest = manifests.get(key)
        if manifest is None:
            manifest = OrderedDict((
                ("schema", MANIFEST_SCHEMA),
                ("generated_at", "{}T00:00:00Z".format(run_date)),
                ("entity_code", placement["entity_code"]),
                ("source", placement["source"]),
                ("provider", document.get("provider") or {}),
                ("run", OrderedDict((
                    ("placed_by", "gnucashcog-v3 commerce_place.py"),
                    ("repository", placement["repo"]),
                    ("staged", placement["staged"]),
                    ("windows", []),
                ("generated_at", document.get("generated_at")),
                ("entity_code", document["entity"]["code"]),
                ("source", source),
                ("provider", document.get("provider") or {}),
                ("run", OrderedDict((
                    ("placed_by", PLACED_BY),
                    ("repository", slug),
                    ("staged", None),  # filled in by the caller: it knows
                    ("windows", []),
                    ("note", note),
                ))),
                ("artifacts", []),
                ("findings", []),
                ("booking_verification", OrderedDict((
                    ("tool", "commerce_import.py (convert) in this repository"),
                    ("records", 0),
                    ("booked", 0),
                    ("rejected", 0),
                ))),
            ))
            if run_note:
                manifest["run"]["note"] = run_note
            manifests[key] = manifest

        window = document.get("window") or {}
        manifest["run"]["windows"].append(OrderedDict((
            ("from", window.get("from")),
            ("to", window.get("to")),
            ("basis", window.get("basis")),
            ("complete", window.get("complete")),
            ("records_from", window.get("records_from")),
            ("records_to", window.get("records_to")),
        )))
        manifest["artifacts"].append(OrderedDict((
            ("path", placement["relpath"]),
            ("sha256", placement["sha256"]),
            ("record_count", document.get("record_count",
                                          len(document.get("records") or []))),
            ("totals", document.get("totals")),
        )))
        for finding in placement["findings"]:
            if finding not in manifest["findings"]:
                manifest["findings"].append(finding)
        verification = manifest["booking_verification"]
        verification["records"] += placement["report"]["records_total"]
        verification["booked"] += placement["report"]["booked"]
        verification["rejected"] += len(placement["report"]["rejected"])
    for manifest in manifests.values():
        manifest["booking_verification"]["all_records_booked"] = (
            manifest["booking_verification"]["rejected"] == 0
        )
    return manifests


def write_if_changed(path, payload, replace=False):
    """Return one of ``written``, ``unchanged``, or raise on a difference."""
    path = Path(path)
    if path.exists():
        held = path.read_bytes()
        if held == payload:
            return "unchanged"
        if not replace:
            raise SystemExit(
                "{} already holds different bytes; refusing to overwrite "
                "evidence. Pass --replace if that is meant.".format(path)
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return "written"


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="Place verified fincosys commerce documents in the "
                    "entity repositories that own them."
    )
    parser.add_argument("documents", nargs="+",
                        help="fincosys-commerce-sync/v1 documents to place.")
    parser.add_argument("--repos-root",
                        help="Directory of fincosys entity-repository "
                             "checkouts. The destination is looked up here, "
                             "and MASTER_ENTITIES.json is found inside it.")
    parser.add_argument("--master-entities",
                        help="MASTER_ENTITIES.json, or the directory holding "
                             "it. Default: discovered under --repos-root.")
    parser.add_argument("--repository",
                        help="Place every document in this repository, "
                             "answering a disagreement between the document "
                             "and the master data.")
    parser.add_argument("--staged-repo", action="append", default=[],
                        metavar="NAME",
                        help="A repository that refuses writes. Its documents "
                             "go under --staging-root in the destination's own "
                             "layout. Repeatable.")
    parser.add_argument("--staging-root",
                        help="Where a staged repository's tree is written, "
                             "e.g. fincosys-core/staging.")
    parser.add_argument("--probe-writes", action="store_true",
                        help="Run git push --dry-run per destination and "
                             "route a 403 to --staging-root. Off by default: "
                             "placing a document should not need the network.")
    parser.add_argument("--date", default=None, metavar="YYYY-MM-DD",
                        help="The run's date, which names the manifest and "
                             "the sync log. Default: today, UTC.")
    parser.add_argument("--run-note", default=None,
                        help="One line recorded in the manifest's run block.")
    parser.add_argument("--per-currency-accounts", action="store_true",
                        help="Passed to the verification step, which "
                             "otherwise rejects a record outside the "
                             "document's primary currency.")
    parser.add_argument("--apply", action="store_true",
                        help="Write. Without it nothing is written and the "
                             "placement is printed.")
    parser.add_argument("--replace", action="store_true",
                        help="Allow replacing a document already at the "
                             "destination path with different bytes.")
                    ("tool", verification["tool"]),
                    ("records", 0),
                    ("booked", 0),
                    ("rejected", 0),
                    ("all_records_booked", True),
                ))),
            ))
            manifests[key] = manifest

        manifest["run"]["windows"].append(window_entries(document))
        for finding in list(extra_findings or []) + findings:
            if finding not in manifest["findings"]:
                manifest["findings"].append(finding)
        manifest["artifacts"].append(OrderedDict((
            ("path", rel_path),
            ("sha256", sha256_bytes(payload)),
            ("record_count", len(document.get("records") or [])),
            ("totals", record_totals(document)),
        )))
        booking = manifest["booking_verification"]
        booking["records"] += verification["records"]
        booking["booked"] += verification["booked"]
        booking["rejected"] += verification["rejected"]
        booking["all_records_booked"] = booking["rejected"] == 0
        if verification.get("skipped_not_booked"):
            booking["skipped_not_booked"] = (
                booking.get("skipped_not_booked", 0)
                + verification["skipped_not_booked"]
            )

        placements.append(OrderedDict((
            ("source_path", path),
            ("repository", slug),
            ("repo_path", rel_path),
            ("sha256", sha256_bytes(payload)),
            ("record_count", len(document.get("records") or [])),
            ("manifest_key", key),
            ("payload", payload),
        )))

    manifest_files = []
    for (slug, _code, source, date, report), manifest in manifests.items():
        # A capture's manifest keeps the corpus's established name,
        # ``<date>_<source>_sync.json``. A report's carries its kind, so the
        # two can sit in one directory for one date without either one
        # overwriting the other.
        name = ("{}_{}_sync.json".format(date, source) if not report
                else "{}_{}_{}.json".format(date, source, report))
        manifest_files.append(OrderedDict((
            ("repository", slug),
            ("repo_path", "{}/{}".format(MANIFEST_DIR, name)),
            ("manifest", manifest),
        )))

    return placements, manifest_files, refusals


def repo_root(slug, repos_root=None, staged_repo=None):
    """Where this run writes ``<slug>``'s tree, and whether that is staging.

    With ``--repos-root`` the checkout must already exist: creating a
    directory named after a repository that is not there is how a document
    ends up in a tree nobody ever commits. With ``--staged-repo`` it is
    created, because the whole point is a repository this session cannot
    write to.
    """
    if staged_repo:
        # ``--staged-repo`` takes the staging *root*, under which the tree is
        # written at ``<slug>/...`` -- the same repository-relative paths the
        # real checkout uses, so it lifts across byte-for-byte. Pointed at the
        # per-repository directory instead it writes ``entity-rzl/entity-rzl/``,
        # which is a tree nobody reads: not an error anywhere, simply absent,
        # which is the first failure this script exists to stop. The flag's
        # name invites exactly that, so refuse it rather than nest.
        if os.path.basename(os.path.normpath(staged_repo)) == slug:
            return None, True, (
                "{}: --staged-repo is the staging root, not the repository "
                "directory under it; {} already ends in {}, so the tree would "
                "be written at {}. Pass its parent.".format(
                    slug, staged_repo, slug, os.path.join(staged_repo, slug))
            )
        return os.path.join(staged_repo, slug), True, None
    root = os.path.join(repos_root, slug)
    if not os.path.isdir(root):
        return None, False, (
            "{}: no checkout at {} -- place it with --staged-repo, or clone "
            "the repository first".format(slug, root)
        )
    return root, False, None


def write_file(root, rel_path, payload, force=False):
    """Write one file, refusing to overwrite different bytes.

    Returns one of ``"written"``, ``"unchanged"`` or a refusal string. A
    re-run that places the same document again is a no-op and says so;
    different bytes at a path a manifest has already sealed is the one case
    where silence would be worst, so it stops instead.
    """
    target = os.path.join(root, rel_path)
    if os.path.exists(target):
        with open(target, "rb") as fh:
            existing = fh.read()
        if existing == payload:
            return "unchanged"
        if not force:
            return (
                "{} already holds different bytes (sha256 {} on disk, {} to "
                "write); refusing to overwrite".format(
                    rel_path, sha256_bytes(existing)[:12],
                    sha256_bytes(payload)[:12])
            )
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as fh:
        fh.write(payload)
    return "written"


def manifest_payload(manifest, staged):
    """Serialize a manifest, with ``run.staged`` settled."""
    manifest = json.loads(json.dumps(manifest))
    manifest["run"]["staged"] = bool(staged)
    return (json.dumps(manifest, indent=2) + "\n").encode("utf-8")


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "documents", nargs="+",
        help="fincosys-commerce-sync/v1 document(s) to place.")
    parser.add_argument(
        "--repos-root",
        help="Directory holding the entity-repository checkouts.")
    parser.add_argument(
        "--staged-repo",
        help="Stage under this directory instead (for a repository that "
             "refuses writes). The tree and the paths are identical.")
    parser.add_argument(
        "--repo-name",
        help="The destination repository, when the document and fincosys's "
             "master data disagree about it.")
    parser.add_argument(
        "--master-entities",
        help="fincosys data directory, to cross-check the destination "
             "against MASTER_ENTITIES.json canonical_repo.")
    parser.add_argument(
        "--dest-subdir",
        help="Repository-relative directory to place into, overriding the "
             "per-source default.")
    parser.add_argument(
        "--manifest-date",
        help="Date the manifest is filed under (default: the document's "
             "generated_at date).")
    parser.add_argument(
        "--note", help="run.note on the manifest.")
    parser.add_argument(
        "--finding", action="append", default=[], dest="findings",
        help="Something this run knows that the document cannot state. "
             "Repeat once per finding; each goes on every manifest written.")
    parser.add_argument(
        "--apply", action="store_true",
        help="Write the files. Without it nothing is written.")
    parser.add_argument(
        "--force", action="store_true",
        help="Overwrite a path that already holds different bytes.")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    commerce_import = load_commerce_import()

    run_date = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        date.fromisoformat(run_date)
    except ValueError:
        raise SystemExit("--date {!r}: expected YYYY-MM-DD".format(run_date))

    master_path, master_basis = find_master_entities(
        args.repos_root, args.master_entities
    )
    master = {}
    aliases = {}
    if master_path:
        master = read_master_entities(master_path)
        aliases, refusals = commerce_import.entity_code_aliases(str(master_path))
        print("master data        : {} ({})".format(master_path, master_basis))
        print("entity-code aliases: {}".format(len(aliases)))
        for refusal in refusals:
            print("  refused: {}".format(refusal))
    else:
        print("master data        : {}. No alias is resolved and no "
              "canonical_repo is read.".format(master_basis))

    placements = []
    problems = []

    for path in args.documents:
        try:
            document, payload = read_document(path, commerce_import)
        except (OSError, ValueError) as exc:
            problems.append(str(exc))
            continue

        declared_code = document["entity"]["code"]
        entity_code = aliases.get(declared_code, declared_code)
        source = document.get("source", "unknown")

        transactions, report = verify_bookable(
            document, os.path.basename(path), commerce_import,
            args.per_currency_accounts, aliases,
        )
        if report["rejected"]:
            problems.append(
                "{}: {} record(s) rejected by the importer, so it is not "
                "placed: {}".format(
                    path, len(report["rejected"]),
                    "; ".join(
                        "{}: {}".format(r.get("record_id"), r.get("reason"))
                        for r in report["rejected"][:3]
                    ),
                )
            )
            continue

        repo, repo_basis, conflict = resolve_repository(
            document, entity_code, master, args.repository
        )
        if conflict:
            problems.append("{}: {}".format(path, conflict))
            continue

        repo_root = Path(args.repos_root or ".") / repo
        contract, contract_problem = read_entity_contract(repo_root)
        findings, conflict = confirm_repository(
            repo, contract, contract_problem, entity_code, master,
            args.repository,
        )
        if conflict:
            problems.append("{}: {}".format(path, conflict))
            continue

        staged = repo in set(args.staged_repo)
        staged_basis = "named with --staged-repo" if staged else None

        if not staged and args.probe_writes and repo_root.is_dir():
            refused, probe_basis = push_is_refused(repo_root)
            if refused:
                staged, staged_basis = True, probe_basis
            elif refused is None:
                problems.append("{}: {}".format(repo, probe_basis))
                continue

        if not repo_root.is_dir() and not staged:
            problems.append(
                "{}: no checkout of {} under {!r}; name it with --staged-repo "
                "to stage it instead".format(path, repo, args.repos_root or ".")
            )
            continue

        relpath, path_basis = destination_relpath(
            repo_root, document, os.path.basename(path), commerce_import
        )
        if relpath is None:
            problems.append("{}: {}".format(path, path_basis))
            continue

        # entity.yaml's path policy: "Pipelines must write only to canonical
        # paths declared in this file". Honour it as a check on the directory
        # the corpus chose, rather than reading the answer out of one of its
        # keys -- see contract_source_dirs.
        declared_dirs = contract_source_dirs(contract, source)
        if declared_dirs is not None:
            chosen = os.path.dirname(relpath)
            if chosen not in declared_dirs:
                problems.append(
                    "{}: {} is not a canonical path {} declares for {} "
                    "({}); entity.yaml's path policy forbids writing "
                    "there".format(path, chosen, repo, source,
                                   ", ".join(sorted(declared_dirs)))
                )
                continue

        if staged:
            if not args.staging_root:
                problems.append(
                    "{}: {} is staged but --staging-root was not given".format(
                        path, repo)
                )
                continue
            target_root = Path(args.staging_root) / repo
        else:
            target_root = repo_root

        placements.append({
            "source_path": path,
            "document": document,
            "report": report,
            "transactions": len(transactions),
            "entity_code": entity_code,
            "declared_code": declared_code,
            "source": source,
            "repo": repo,
            "repo_basis": repo_basis,
            "staged": staged,
            "staged_basis": staged_basis,
            "target_root": target_root,
            "relpath": relpath,
            "path_basis": path_basis,
            "payload": payload,
            "sha256": sha256_bytes(payload),
            "findings": findings,
            "contract": contract,
        })

    print("\nplacements")
    print("=" * 52)
    for placement in placements:
        print("\n{}".format(placement["source_path"]))
        if placement["declared_code"] != placement["entity_code"]:
            print("  entity           : {} (document declares {}, an alias)"
                  .format(placement["entity_code"], placement["declared_code"]))
        else:
            print("  entity           : {}".format(placement["entity_code"]))
        print("  source           : {} ({} capture)".format(
            placement["source"], placement["report"]["capture_status"]))
        window = placement["document"].get("window") or {}
        print("  window           : {} -> {} (by {})".format(
            window.get("from"), window.get("to"), window.get("basis")))
        print("  records / booked : {} / {}, 0 rejected".format(
            placement["report"]["records_total"], placement["report"]["booked"]))
        print("  repository       : {}  [{}]".format(
            placement["repo"], placement["repo_basis"]))
        if placement["staged"]:
            print("  STAGED           : {} ({})".format(
                placement["target_root"], placement["staged_basis"]))
        print("  destination      : {}  [{}]".format(
            placement["relpath"], placement["path_basis"]))
        print("  sha256           : {}".format(placement["sha256"]))
        for finding in placement["findings"]:
            print("  FINDING          : {}".format(finding))

    manifests = manifest_for(placements, run_date, args.run_note)

    def manifest_target(repo, source):
        placement = next(p for p in placements
                         if p["repo"] == repo and p["source"] == source)
        directory = contract_dir(placement["contract"], "integration_manifests",
                                 "integrations/manifests")
        return (placement["target_root"] / directory
                / "{}_{}_sync.json".format(run_date, source))

    print("\nmanifests")
    for (repo, source), manifest in manifests.items():
        placement = next(p for p in placements
                         if p["repo"] == repo and p["source"] == source)
        print("  {}  ({} artifact(s))".format(
            manifest_target(repo, source), len(manifest["artifacts"])))
        logs = contract_dir(placement["contract"], "integration_sync_logs",
                            "integrations/sync-logs")
        print("  sync log to write by hand: {}".format(
            placement["target_root"] / logs
            / "{}_{}_sync.md".format(run_date, source)))

    if problems:
        print("\nnot placed")
        for problem in problems:
            print("  {}".format(problem))

    if not args.apply:
        print("\nDry run: nothing written. Re-run with --apply.")
        return 1 if problems else 0

    written = 0
    unchanged = 0
    for placement in placements:
        target = placement["target_root"] / placement["relpath"]
        outcome = write_if_changed(target, placement["payload"], args.replace)
        written += outcome == "written"
        unchanged += outcome == "unchanged"
        print("  {}: {}".format(outcome, target))

    for (repo, source), manifest in manifests.items():
        target = manifest_target(repo, source)
        payload = (
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
        outcome = write_if_changed(target, payload, args.replace)
        print("  {}: {}".format(outcome, target))

    print("\n{} document(s) written, {} already in place, {} not placed"
          .format(written, unchanged, len(problems)))
    return 1 if problems else 0

    if bool(args.repos_root) == bool(args.staged_repo):
        sys.stderr.write(
            "error: pass exactly one of --repos-root and --staged-repo\n")
        return 2

    # Checked here and not only at write time: a dry run that reads clean and
    # an apply that then refuses is the worst order to learn this in, and a
    # dry run is what a scheduled run reviews before it applies anything.
    if args.staged_repo and args.repo_name:
        if os.path.basename(os.path.normpath(args.staged_repo)) == args.repo_name:
            sys.stderr.write(
                "error: --staged-repo is the staging root, not the repository "
                "directory under it; {} already ends in {}, so the tree would "
                "be written at {}. Pass its parent.\n".format(
                    args.staged_repo, args.repo_name,
                    os.path.join(args.staged_repo, args.repo_name)))
            return 2

    canonical = None
    if args.master_entities:
        try:
            canonical = canonical_repos(args.master_entities)
        except (OSError, ValueError) as exc:
            sys.stderr.write("error: {}\n".format(exc))
            return 1
        print("Cross-checking against {} canonical_repo entries".format(
            len(canonical)))
    else:
        print("No --master-entities: the destination is the document's own "
              "claim, cross-checked against nothing")

    placements, manifest_files, refusals = plan_placement(
        list(args.documents), canonical,
        repo_name=args.repo_name, dest_subdir=args.dest_subdir,
        note=args.note, manifest_date=args.manifest_date,
        extra_findings=args.findings,
    )

    print("\nfincosys commerce -> entity repositories")
    print("=" * 52)
    for placement in placements:
        print("\n{}".format(placement["source_path"]))
        print("  -> {}/{}".format(
            placement["repository"], placement["repo_path"]))
        print("     {} record(s), sha256 {}".format(
            placement["record_count"], placement["sha256"]))
    for manifest_file in manifest_files:
        manifest = manifest_file["manifest"]
        print("\n{}/{}".format(
            manifest_file["repository"], manifest_file["repo_path"]))
        booking = manifest["booking_verification"]
        print("     {} record(s), {} booked, {} rejected".format(
            booking["records"], booking["booked"], booking["rejected"]))
        for finding in manifest["findings"]:
            print("     finding: {}".format(finding))

    for refusal in refusals:
        sys.stderr.write("\nrefused: {}\n".format(refusal))

    if not args.apply:
        print("\nDry run: nothing written. Re-run with --apply.")
        return 1 if refusals else 0

    wrote = 0
    unchanged = 0
    failures = []
    for placement in placements:
        root, staged, refusal = repo_root(
            placement["repository"], args.repos_root, args.staged_repo)
        if refusal:
            failures.append(refusal)
            continue
        result = write_file(
            root, placement["repo_path"], placement["payload"],
            force=args.force)
        if result == "written":
            wrote += 1
            print("wrote {}/{}".format(
                placement["repository"], placement["repo_path"]))
        elif result == "unchanged":
            unchanged += 1
            print("unchanged {}/{}".format(
                placement["repository"], placement["repo_path"]))
        else:
            failures.append(result)

    for manifest_file in manifest_files:
        root, staged, refusal = repo_root(
            manifest_file["repository"], args.repos_root, args.staged_repo)
        if refusal:
            failures.append(refusal)
            continue
        payload = manifest_payload(manifest_file["manifest"], staged)
        result = write_file(
            root, manifest_file["repo_path"], payload, force=args.force)
        if result == "written":
            wrote += 1
            print("wrote {}/{}".format(
                manifest_file["repository"], manifest_file["repo_path"]))
        elif result == "unchanged":
            unchanged += 1
            print("unchanged {}/{}".format(
                manifest_file["repository"], manifest_file["repo_path"]))
        else:
            failures.append(result)

    print("\n{} file(s) written, {} already identical".format(
        wrote, unchanged))
    print("The sync log is not written here: see this script's header.")
    for failure in failures:
        sys.stderr.write("refused: {}\n".format(failure))

    return 1 if (failures or refusals) else 0


if __name__ == "__main__":
    sys.exit(main())
