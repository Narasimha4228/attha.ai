import logging
from typing import Any

from fastapi import HTTPException, Request
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.errors import PyMongoError

from backend.core.constants import DEFAULT_CLASSIFICATIONS, DEFAULT_LEDGER_ACCOUNTS

logger = logging.getLogger("attha.api.database")


async def seed_master_data(db) -> None:
    """Idempotently seed configurable classifications and chart of accounts."""
    for category, items in DEFAULT_CLASSIFICATIONS.items():
        col = db[f"cls_{category}"]
        for item in items:
            await col.update_one(
                {"code": item["code"]},
                {"$setOnInsert": {**item, "category_type": category, "active": True}},
                upsert=True,
            )
    for acct in DEFAULT_LEDGER_ACCOUNTS:
        await db.ledger_accounts.update_one(
            {"account_code": acct["account_code"]},
            {"$setOnInsert": {**acct, "currency": "INR", "active": True}},
            upsert=True,
        )


async def _ensure_indexes(db) -> None:
    await db.users.create_index("user_id", unique=True, partialFilterExpression={"user_id": {"$type": "string"}}, name="users_id_unique")
    await db.users.create_index("email", unique=True)
    await db.users.create_index("mobile", unique=True, partialFilterExpression={"mobile": {"$type": "string"}}, name="users_mobile_unique")
    await db.users.create_index("company_id", name="users_company_id")
    await db.companies.create_index("company_id", unique=True, name="companies_id_unique")
    await db.companies.create_index([("company_name", ASCENDING)], name="companies_name")
    await db.companies.create_index("industry", name="companies_industry")
    await db.companies.create_index("state", name="companies_state")
    await db.companies.create_index("district", name="companies_district")
    await db.companies.create_index("verification_status", name="companies_verification")
    await db.companies.create_index("manufacturing_processes", name="companies_processes")
    await db.companies.create_index("machinery_capabilities", name="companies_machinery")
    await db.sessions.create_index("tokenHash", unique=True)
    await db.sessions.create_index("expiresAt", expireAfterSeconds=0)
    await db.password_resets.create_index("tokenHash", unique=True)
    await db.password_resets.create_index("expiresAt", expireAfterSeconds=0)
    await db.requirements.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)], name="requirements_owner_created")

    # Domain unique ID indexes
    unique_id_specs = [
        ("vendors", "vendor_id"),
        ("rfqs", "rfq_id"),
        ("match_results", "result_id"),
        ("auctions", "auction_id"),
        ("bids", "bid_id"),
        ("evaluations", "evaluation_id"),
        ("contracts", "contract_id"),
        ("purchase_orders", "order_id"),
        ("projects", "project_id"),
        ("tasks", "task_id"),
        ("deliveries", "delivery_id"),
        ("milestones", "milestone_id"),
        ("milestone_approvals", "approval_id"),
        ("inspection_plans", "plan_id"),
        ("inspections", "inspection_id"),
        ("non_conformances", "nc_id"),
        ("consultants", "consultant_id"),
        ("consultant_assignments", "assignment_id"),
        ("entity_vaults", "vault_id"),
        ("transaction_vaults", "vault_id"),
        ("vault_objects", "object_id"),
        ("kms_keys", "key_id"),
        ("payment_orders", "payment_order_id"),
        ("beneficiaries", "beneficiary_id"),
        ("commission_rules", "rule_id"),
        ("commission_accruals", "accrual_id"),
        ("settlement_records", "settlement_id"),
        ("ledger_accounts", "account_code"),
        ("journal_entries", "journal_id"),
        ("refund_requests", "refund_id"),
        ("disputes", "dispute_id"),
        ("digital_certificates", "certificate_id"),
        ("signature_requests", "request_id"),
        ("digital_stamps", "stamp_id"),
        ("notifications", "notification_id"),
        ("notification_templates", "template_id"),
        ("analytics_reports", "report_id"),
        ("security_alerts", "alert_id"),
        ("risk_assessments", "assessment_id"),
        ("audit_events", "event_id"),
        ("configurations", "config_id"),
        ("facilitation_centres", "centre_id"),
        ("assistance_cases", "case_id"),
        ("integrations", "provider_id"),
        ("webhooks", "webhook_id"),
        ("ai_jobs", "job_id"),
        ("fabric_transactions", "tx_id"),
        ("document_hashes", "hash_id"),
        ("indents", "indent_id"),
        ("indents", "indent_number"),
        ("indent_items", "item_id"),
        ("indent_documents", "document_id"),
        ("indent_approvals", "approval_id"),
        ("indent_audit_logs", "log_id"),
    ]
    for col_name, id_field in unique_id_specs:
        index_name = f"{col_name}_{id_field}_uniq"
        col = db[col_name]
        try:
            existing = await col.index_information()
            if index_name in existing and "partialFilterExpression" not in existing[index_name]:
                await col.drop_index(index_name)
            await col.create_index(
                id_field,
                unique=True,
                partialFilterExpression={id_field: {"$type": "string"}},
                name=index_name,
            )
        except PyMongoError as exc:
            logger.warning(
                "Skipped index %s.%s due to %s: %s",
                col_name,
                id_field,
                type(exc).__name__,
                exc,
            )

    await db.audit_events.create_index([("sequence", DESCENDING)], name="audit_sequence_desc")
    await db.bids.create_index([("auction_id", ASCENDING), ("amount_paise", ASCENDING)], name="bids_auction_amount")
    await db.notifications.create_index([("recipient_id", ASCENDING), ("created_at", DESCENDING)], name="notifications_recipient")
    await db.milestone_approvals.create_index("milestone_id", name="approvals_milestone")
    await db.journal_entries.create_index("created_at", name="journals_created")
    await db.document_hashes.create_index("sha256_hash", name="doc_hashes_sha256")
    await db.indents.create_index([("principal_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)], name="indents_principal_status_created")
    await db.indent_items.create_index("indent_id", name="indent_items_indent")
    await db.indent_documents.create_index("indent_id", name="indent_docs_indent")
    await db.indent_approvals.create_index([("indent_id", ASCENDING), ("revision", DESCENDING)], name="indent_approvals_indent_rev")
    await db.indent_approvals.create_index([("approver_user_id", ASCENDING), ("decision", ASCENDING)], name="indent_approvals_user_decision")
    await db.indent_audit_logs.create_index([("indent_id", ASCENDING), ("created_at", DESCENDING)], name="indent_audit_indent_created")
    await db.indent_upload_tokens.create_index("expires_at", expireAfterSeconds=0, name="indent_upload_tokens_ttl")


async def connect_database(app: Any) -> None:
    app.state.mongo_client = None
    app.state.db = None
    from backend.config import settings

    if not settings.mongodb_uri:
        logger.warning("MONGODB_URI is not configured; database-backed routes will return 503")
        return

    mongo_uri = settings.mongodb_uri.strip().strip('"').strip("'")
    if not (mongo_uri.startswith("mongodb://") or mongo_uri.startswith("mongodb+srv://")):
        logger.error("MONGODB_URI has an invalid scheme (must start with mongodb:// or mongodb+srv://)")
        return

    client = AsyncMongoClient(mongo_uri, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        await client.admin.command("ping")
        db = client[settings.mongodb_database]
        await _ensure_indexes(db)
        await seed_master_data(db)
        app.state.mongo_client = client
        app.state.db = db
        logger.info("Connected to MongoDB database %s", settings.mongodb_database)
    except PyMongoError as exc:
        await client.close()
        logger.error("MongoDB startup connection failed: %s: %s", type(exc).__name__, exc)


async def close_database(app: Any) -> None:
    client = getattr(app.state, "mongo_client", None)
    if client is not None:
        await client.close()


def get_db(request: Request):
    db = getattr(request.app.state, "db", None)
    if db is None:
        raise HTTPException(status_code=503, detail="MongoDB is unavailable. Check MONGODB_URI and database connectivity.")
    return db
