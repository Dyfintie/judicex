"""Fictional, reproducible showcase data. Not a login or legal authority."""

from .review_features import save, now
from uuid import uuid4

PROFILE = dict(
    name="Adv. Mira Sen",
    firm="Cedar & Finch Demo Chambers",
    email="mira.sen@example.test",
    role="Demo reviewing lawyer",
    location="Fictional local workspace",
    fictional=True,
    bio="A fictional lawyer profile for the Judicex team presentation. All clients, documents, and decisions are demonstration data.",
)


def populate_showcase(store, matter_id, invoice, email):
    save(store, matter_id, "profile", PROFILE)
    store.conn.execute(
        "UPDATE matters SET title=?,summary=? WHERE id=?",
        (
            "Fictional · Mira Sen / Northstar invoice dispute",
            "Fictional showcase: EUR 2400 invoice, disputed EUR 1200 part-payment, missing bank receipt. Reviewing lawyer: Mira Sen.",
            matter_id,
        ),
    )
    revision = store.add_matter_document(
        matter_id,
        title="Invoice 1042 · corrected version",
        kind="invoice",
        content="FICTIONAL SHOWCASE DATA. Invoice 1042 issued on 2026-11-01. Northstar Studio billed Example Retail EUR 2200. Payment due on 2026-12-08. Amount corrected after a EUR 200 service credit. Payment status remains under review.",
    )["document"]
    store.add_matter_document(
        matter_id,
        title="Northstar service agreement",
        kind="contract",
        content="FICTIONAL SHOWCASE DATA. Northstar Studio and Example Retail agreed to a design project on 2026-10-01. Fee EUR 2400. Delivery scheduled for 2026-10-28. Invoice discrepancies must be checked against the agreed scope. This is a fictional contract.",
    )
    for date, title, doc in [
        ("2026-11-01", "Invoice issued", invoice["id"]),
        ("2026-12-02", "Client disputes payment balance", email["id"]),
        (
            "2026-12-08",
            "Corrected invoice received — lawyer review required",
            revision["id"],
        ),
    ]:
        store.conn.execute(
            "INSERT INTO matter_events VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                matter_id,
                date,
                title,
                "Fictional demonstration event.",
                doc,
                now(),
                now(),
            ),
        )
    store.commit()
    draft = store.list_generated_artifacts(matter_id=matter_id, full=True)[0]
    save(
        store,
        matter_id,
        "revision",
        dict(
            draft_id=draft["id"],
            content=draft["content"] + "\nPlease also clarify the EUR 200 credit.",
            original=draft["content"],
            reviewer=PROFILE["name"],
            status="pending",
        ),
    )
    approved_text = "Dear Example Retail,\nPlease provide the bank receipt for your claimed EUR 1200 payment against invoice 1042.\nWe are reviewing the corrected invoice before stating the remaining balance.\nFictional showcase message for rehearsal only."
    save(
        store,
        matter_id,
        "revision",
        dict(
            draft_id=draft["id"],
            content=approved_text,
            original=draft["content"],
            reviewer=PROFILE["name"],
            status="approved",
            approved_content=approved_text,
            decision_by=PROFILE["name"],
            decided_at=now(),
            accepted_lines=list(range(4)),
        ),
    )
    save(
        store,
        matter_id,
        "citation",
        dict(
            source_id="review-demo-source",
            quote="A payment reminder should identify the invoice and request evidence of any disputed payment.",
            rationale="Demonstrates source linking only; not legal authority.",
            draft_id=draft["id"],
            source_title="Fictional payment guidance (not legal authority)",
            source_ref="demo://fictional-payment-guidance",
        ),
    )
    save(
        store,
        matter_id,
        "note",
        dict(
            title="Questions for client follow-up",
            content="Obtain the bank receipt. Reconcile the corrected invoice before requesting a balance. Ask whether the service credit was agreed.",
            document_id=email["id"],
            quote="We paid EUR 1200 on 2026-11-28.",
            pinned=True,
            archived=False,
        ),
    )
    save(
        store,
        matter_id,
        "followup",
        dict(
            content="Please share the bank receipt for the claimed EUR 1200 transfer and confirmation of the EUR 200 credit.",
            reviewer=PROFILE["name"],
            approved=True,
            approved_at=now(),
        ),
    )
