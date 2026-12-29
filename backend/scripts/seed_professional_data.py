"""Idempotent professional manufacturing seed script for Attha.ai.

Populates realistic Indian B2B manufacturing-outsourcing records across all 25 modules
using safe $setOnInsert upserts, preserving existing real user accounts and records.

Usage:
    .venv/Scripts/python.exe -m backend.scripts.seed_professional_data
"""

from __future__ import annotations

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo import AsyncMongoClient

from backend.config import settings
from backend.core.helpers import append_audit_event, sha256_json
from backend.database import _ensure_indexes, seed_master_data
from backend.modules.matching.routes import DEFAULT_WEIGHTS, _score_vendor
from backend.utils.security import hash_password


def _ts(days_offset: int = 0) -> datetime:
    return datetime.now(UTC) + timedelta(days=days_offset)


def _sha(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


async def _upsert(col, key_field: str, doc: dict[str, Any]) -> bool:
    res = await col.update_one(
        {key_field: doc[key_field]},
        {"$setOnInsert": doc},
        upsert=True,
    )
    return res.upserted_id is not None


async def seed_all() -> dict[str, int]:
    if not settings.mongodb_uri:
        raise RuntimeError("MONGODB_URI is not configured")

    mongo_uri = settings.mongodb_uri.strip().strip('"').strip("'")
    client = AsyncMongoClient(mongo_uri, serverSelectionTimeoutMS=10000, tz_aware=True)
    counts: dict[str, int] = {}

    def bump(name: str, inserted: bool) -> None:
        counts[name] = counts.get(name, 0) + (1 if inserted else 0)

    try:
        await client.admin.command("ping")
        db = client[settings.mongodb_database]
        await _ensure_indexes(db)
        await seed_master_data(db)

        # Pick existing non-demo buyer/vendor users (if any) so imported workflow records
        # are immediately visible in the user's own workspace too!
        existing_users = await db.users.find(
            {"email": {"$not": {"$regex": r"@demo\.attha\.ai$"}}},
            {"_id": 1, "user_id": 1, "full_name": 1, "account_type": 1, "company_id": 1},
        ).to_list(length=50)

        primary_buyer = next(
            (u for u in existing_users if u.get("account_type") in {"buyer", "administrator"}),
            existing_users[0] if existing_users else None,
        )

        # 1. Realistic demo stakeholder accounts (no admin accounts created)
        demo_pw_hash = hash_password("AtthaDemo@2026")
        demo_users = [
            ("AT-USER-DEMO01", "Arjun Mehta", "arjun.mehta@demo.attha.ai", "9820112233", "buyer", "AT-COMP-DEMO01"),
            ("AT-USER-DEMO02", "Priya Deshmukh", "priya.deshmukh@demo.attha.ai", "9822334455", "vendor", "AT-VND-DEMO01"),
            ("AT-USER-DEMO03", "Srinivas Rao", "srinivas.rao@demo.attha.ai", "9849112233", "vendor", "AT-VND-DEMO02"),
            ("AT-USER-DEMO04", "Meenakshi Iyer", "meenakshi.iyer@demo.attha.ai", "9840112233", "vendor", "AT-VND-DEMO03"),
            ("AT-USER-DEMO05", "Rajesh Patel", "rajesh.patel@demo.attha.ai", "9825112233", "vendor", "AT-VND-DEMO04"),
            ("AT-USER-DEMO06", "Dr. Karthik Subramanian", "karthik.s@demo.attha.ai", "9845112233", "quality_inspector", None),
            ("AT-USER-DEMO07", "Ananya Sharma", "ananya.sharma@demo.attha.ai", "9811112233", "engineering_consultant", None),
            ("AT-USER-DEMO08", "Vikram Nair", "vikram.nair@demo.attha.ai", "9895112233", "project_management_consultant", None),
            ("AT-USER-DEMO09", "Sunita Kulkarni", "sunita.kulkarni@demo.attha.ai", "9823112233", "finance_partner", None),
            ("AT-USER-DEMO10", "Prakasam MSME Hub", "hub.prakasam@demo.attha.ai", "9866112233", "facilitation_centre", None),
        ]
        user_obj_ids: dict[str, ObjectId] = {}
        for uid, name, email, mobile, role, cid in demo_users:
            existing = await db.users.find_one({"$or": [{"user_id": uid}, {"email": email}]}, {"_id": 1})
            if existing:
                user_obj_ids[uid] = existing["_id"]
                continue
            oid = ObjectId()
            doc = {
                "_id": oid,
                "user_id": uid,
                "full_name": name,
                "email": email,
                "mobile": mobile,
                "password_hash": demo_pw_hash,
                "account_type": role,
                "roles": [role],
                "account_status": "active",
                "company_id": cid,
                "created_at": _ts(-45),
                "updated_at": _ts(-5),
            }
            inserted = await _upsert(db.users, "user_id", doc)
            bump("users", inserted)
            user_obj_ids[uid] = oid

        buyer_owner_oid = primary_buyer["_id"] if primary_buyer else user_obj_ids["AT-USER-DEMO01"]
        buyer_owner_str = str(buyer_owner_oid)
        buyer_user_id = primary_buyer["user_id"] if primary_buyer else "AT-USER-DEMO01"
        buyer_name = primary_buyer.get("full_name", "Arjun Mehta") if primary_buyer else "Arjun Mehta"

        # 2. Six verified Indian manufacturing vendors (also mirrored in companies)
        vendor_specs = [
            {
                "vendor_id": "AT-VND-DEMO01",
                "company_name": "Bharat Precision Engineering Pvt. Ltd.",
                "legal_name": "Bharat Precision Engineering Private Limited",
                "sector": "Heavy & Precision Engineering",
                "industry": "Pumps, Valves & Hydraulics",
                "company_type": "Private Limited",
                "gst_number": "27AABCB1234A1Z5",
                "udyam_number": "UDYAM-MH-26-0041201",
                "email": "sales@bharatprecision.demo.attha.ai",
                "mobile": "9822334455",
                "state": "Maharashtra",
                "district": "Pune",
                "city": "Chakan",
                "address": "Plot B-14, Chakan MIDC Phase II, Pune",
                "pincode": "410501",
                "description": "High-precision 5-axis CNC machining, motor & pump housings, stainless shafts and CMM-certified assemblies.",
                "manufacturing_processes": ["CNC Machining", "CNC Turning", "5-Axis Milling", "Electromechanical Assembly"],
                "machinery_capabilities": ["Vertical Machining Centre (VMC)", "Horizontal Machining Centre (HMC)", "CNC Turning Centre / Lathe", "Coordinate Measuring Machine (CMM)"],
                "materials": ["Stainless Steel 304/316", "Aluminium 6061/7075", "Mild Steel / Carbon Steel", "Cast Iron / SG Iron"],
                "production_capacity": 18000,
                "capacity_unit": "units/month",
                "years_experience": 16,
                "owner_id": str(user_obj_ids["AT-USER-DEMO02"]),
                "certifications": [
                    {"id": "AT-CRT-D01", "name": "ISO 9001:2015", "verification_status": "verified"},
                    {"id": "AT-CRT-D02", "name": "IATF 16949", "verification_status": "verified"},
                ],
                "financial_profiles": [{"id": "AT-FIN-D01", "fiscal_year": "FY2025-26", "annual_turnover_paise": 4800000000, "net_worth_paise": 1950000000, "credit_rating": "CRISIL A-", "bank_name": "HDFC Bank"}],
                "machinery": [
                    {"machine_id": "AT-MCH-D01", "name": "Vertical Machining Centre (VMC)", "make": "Haas", "model": "VF-4SS", "quantity": 4, "capacity": "50x20x25 in", "status": "operational"},
                    {"machine_id": "AT-MCH-D02", "name": "Coordinate Measuring Machine (CMM)", "make": "Zeiss", "model": "CONTURA", "quantity": 1, "capacity": "±1.5 µm", "status": "operational"},
                ],
            },
            {
                "vendor_id": "AT-VND-DEMO02",
                "company_name": "Deccan Forge & Cast Industries",
                "legal_name": "Deccan Forge & Cast Industries Pvt Ltd",
                "sector": "Automotive & Mobility",
                "industry": "Automobile",
                "company_type": "Private Limited",
                "gst_number": "36AABCD5678B1Z2",
                "udyam_number": "UDYAM-TS-09-0023811",
                "email": "rfq@deccanforge.demo.attha.ai",
                "mobile": "9849112233",
                "state": "Telangana",
                "district": "Sangareddy",
                "city": "Patancheru",
                "address": "Survey 88, IDA Patancheru, Hyderabad",
                "pincode": "502319",
                "description": "Closed-die forging, SG iron sand casting, heat treatment and rough machining for automotive & rail sectors.",
                "manufacturing_processes": ["Forging", "Sand & Die Casting", "Heat Treatment & Surface Finishing", "CNC Turning"],
                "machinery_capabilities": ["CNC Turning Centre / Lathe", "Vertical Machining Centre (VMC)"],
                "materials": ["Mild Steel / Carbon Steel", "Cast Iron / SG Iron"],
                "production_capacity": 12000,
                "capacity_unit": "units/month",
                "years_experience": 19,
                "owner_id": str(user_obj_ids["AT-USER-DEMO03"]),
                "certifications": [
                    {"id": "AT-CRT-D03", "name": "ISO 9001:2015", "verification_status": "verified"},
                    {"id": "AT-CRT-D04", "name": "ISO 14001:2015", "verification_status": "verified"},
                ],
                "financial_profiles": [{"id": "AT-FIN-D02", "fiscal_year": "FY2025-26", "annual_turnover_paise": 6200000000, "net_worth_paise": 2800000000, "credit_rating": "ICRA BBB+", "bank_name": "State Bank of India"}],
                "machinery": [
                    {"machine_id": "AT-MCH-D03", "name": "CNC Turning Centre / Lathe", "make": "LMW", "model": "SmartTurn", "quantity": 6, "capacity": "Ø320 mm", "status": "operational"},
                ],
            },
            {
                "vendor_id": "AT-VND-DEMO03",
                "company_name": "Kaveri Sheet Metal & Fabrication",
                "legal_name": "Kaveri Sheet Metal & Fabrication Pvt Ltd",
                "sector": "Electrical & Electronics",
                "industry": "Industrial Fabrication",
                "company_type": "Private Limited",
                "gst_number": "33AABCK9012C1Z9",
                "udyam_number": "UDYAM-TN-02-0076542",
                "email": "orders@kaverifab.demo.attha.ai",
                "mobile": "9840112233",
                "state": "Tamil Nadu",
                "district": "Chennai",
                "city": "Ambattur",
                "address": "34, Ambattur Industrial Estate, Chennai",
                "pincode": "600058",
                "description": "Fiber laser cutting, CNC press braking, MIG/TIG certified welding and powder-coated industrial enclosures.",
                "manufacturing_processes": ["Laser Cutting", "MIG/TIG Welding", "Electromechanical Assembly", "Heat Treatment & Surface Finishing"],
                "machinery_capabilities": ["Fiber Laser Cutting Machine", "Hydraulic / Mechanical Press Brake"],
                "materials": ["Mild Steel / Carbon Steel", "Stainless Steel 304/316", "Aluminium 6061/7075"],
                "production_capacity": 25000,
                "capacity_unit": "units/month",
                "years_experience": 12,
                "owner_id": str(user_obj_ids["AT-USER-DEMO04"]),
                "certifications": [
                    {"id": "AT-CRT-D05", "name": "ISO 9001:2015", "verification_status": "verified"},
                    {"id": "AT-CRT-D06", "name": "ISO 45001", "verification_status": "verified"},
                ],
                "financial_profiles": [{"id": "AT-FIN-D03", "fiscal_year": "FY2025-26", "annual_turnover_paise": 2950000000, "net_worth_paise": 1120000000, "credit_rating": "CRISIL BBB", "bank_name": "ICICI Bank"}],
                "machinery": [
                    {"machine_id": "AT-MCH-D04", "name": "Fiber Laser Cutting Machine", "make": "Trumpf", "model": "TruLaser 3030", "quantity": 2, "capacity": "6 kW / 20 mm MS", "status": "operational"},
                    {"machine_id": "AT-MCH-D05", "name": "Hydraulic / Mechanical Press Brake", "make": "Amada", "model": "HG 1303", "quantity": 3, "capacity": "130 Ton", "status": "operational"},
                ],
            },
            {
                "vendor_id": "AT-VND-DEMO04",
                "company_name": "Saurashtra Industrial Polymers LLP",
                "legal_name": "Saurashtra Industrial Polymers LLP",
                "sector": "Heavy & Precision Engineering",
                "industry": "Medical & Scientific Devices",
                "company_type": "LLP",
                "gst_number": "24AABCS3456D1Z1",
                "udyam_number": "UDYAM-GJ-01-0098412",
                "email": "info@saurashtrapolymers.demo.attha.ai",
                "mobile": "9825112233",
                "state": "Gujarat",
                "district": "Ahmedabad",
                "city": "Vatva",
                "address": "Phase IV, GIDC Vatva, Ahmedabad",
                "pincode": "382445",
                "description": "High-tonnage engineering polymer injection moulding, ABS/PA66/PEEK parts and in-house mould tooling.",
                "manufacturing_processes": ["Injection Moulding", "CNC Machining"],
                "machinery_capabilities": ["Vertical Machining Centre (VMC)"],
                "materials": ["Engineering Polymers (ABS/PA66/PEEK)"],
                "production_capacity": 60000,
                "capacity_unit": "units/month",
                "years_experience": 9,
                "owner_id": str(user_obj_ids["AT-USER-DEMO05"]),
                "certifications": [{"id": "AT-CRT-D07", "name": "ISO 9001:2015", "verification_status": "verified"}],
                "financial_profiles": [{"id": "AT-FIN-D04", "fiscal_year": "FY2025-26", "annual_turnover_paise": 1650000000, "net_worth_paise": 620000000, "credit_rating": "SME 2", "bank_name": "Kotak Mahindra Bank"}],
                "machinery": [],
            },
            {
                "vendor_id": "AT-VND-DEMO05",
                "company_name": "Nandi Aerospace & Defence Systems",
                "legal_name": "Nandi Aerospace & Defence Systems Pvt Ltd",
                "sector": "Aerospace & Defence",
                "industry": "Automobile",
                "company_type": "Private Limited",
                "gst_number": "29AABCN7890E1Z4",
                "udyam_number": "UDYAM-KA-03-0011298",
                "email": "contracts@nandiaero.demo.attha.ai",
                "mobile": "9845998877",
                "state": "Karnataka",
                "district": "Bengaluru Urban",
                "city": "Peenya",
                "address": "Peenya Industrial Area 3rd Stage, Bengaluru",
                "pincode": "560058",
                "description": "AS9100D certified 5-axis aerospace machining, titanium/aluminium flight hardware and NABL metrology lab.",
                "manufacturing_processes": ["5-Axis Milling", "CNC Machining", "CNC Turning"],
                "machinery_capabilities": ["Horizontal Machining Centre (HMC)", "Coordinate Measuring Machine (CMM)"],
                "materials": ["Aluminium 6061/7075", "Stainless Steel 304/316"],
                "production_capacity": 8500,
                "capacity_unit": "units/month",
                "years_experience": 14,
                "owner_id": str(user_obj_ids["AT-USER-DEMO02"]),
                "certifications": [
                    {"id": "AT-CRT-D08", "name": "AS9100D", "verification_status": "verified"},
                    {"id": "AT-CRT-D09", "name": "NABL Accredited Lab", "verification_status": "verified"},
                    {"id": "AT-CRT-D10", "name": "ISO 9001:2015", "verification_status": "verified"},
                ],
                "financial_profiles": [{"id": "AT-FIN-D05", "fiscal_year": "FY2025-26", "annual_turnover_paise": 7400000000, "net_worth_paise": 3500000000, "credit_rating": "CRISIL A", "bank_name": "Axis Bank"}],
                "machinery": [],
            },
            {
                "vendor_id": "AT-VND-DEMO06",
                "company_name": "Andhra Heavy Electricals & Assemblies",
                "legal_name": "Andhra Heavy Electricals & Assemblies Pvt Ltd",
                "sector": "Energy & Power",
                "industry": "Solar & Wind Equipment",
                "company_type": "Private Limited",
                "gst_number": "37AABCA2468F1Z8",
                "udyam_number": "UDYAM-AP-10-0032145",
                "email": "projects@andhraheavy.demo.attha.ai",
                "mobile": "9866445566",
                "state": "Andhra Pradesh",
                "district": "Visakhapatnam",
                "city": "Gajuwaka",
                "address": "Autonagar Industrial Park, Gajuwaka, Vizag",
                "pincode": "530012",
                "description": "Industrial switchgear panels, copper busbar fabrication, solar tracker brackets and heavy structural assemblies.",
                "manufacturing_processes": ["Electromechanical Assembly", "MIG/TIG Welding", "Laser Cutting"],
                "machinery_capabilities": ["Fiber Laser Cutting Machine", "Hydraulic / Mechanical Press Brake"],
                "materials": ["Copper & Brass Alloys", "Mild Steel / Carbon Steel", "Aluminium 6061/7075"],
                "production_capacity": 15000,
                "capacity_unit": "units/month",
                "years_experience": 11,
                "owner_id": str(user_obj_ids["AT-USER-DEMO03"]),
                "certifications": [
                    {"id": "AT-CRT-D11", "name": "ISO 9001:2015", "verification_status": "verified"},
                ],
                "financial_profiles": [{"id": "AT-FIN-D06", "fiscal_year": "FY2025-26", "annual_turnover_paise": 3100000000, "net_worth_paise": 1400000000, "credit_rating": "ICRA BBB", "bank_name": "Union Bank of India"}],
                "machinery": [],
            },
        ]

        for idx, vs in enumerate(vendor_specs, start=1):
            vdoc = {
                **vs,
                "authorized_user_ids": [vs["owner_id"]],
                "verification_status": "verified",
                "locations": [{"id": f"AT-LOC-D0{idx}", "name": f"{vs['city']} Main Plant", "category": "Plant", "details": vs["address"]}],
                "facilities": [{"id": f"AT-FAC-D0{idx}", "name": "Production Floor", "category": "Workshop", "details": "Covered shop floor with EOT crane and inspection bay"}],
                "capabilities": [{"id": f"AT-CAP-D0{idx}", "name": vs["manufacturing_processes"][0], "category": "Primary", "details": vs["description"]}],
                "experience": [{"id": f"AT-EXP-D0{idx}", "name": "OEM Supply Program", "category": vs["industry"], "details": f"{vs['years_experience']} years delivering Tier-1 industrial components"}],
                "capacity": {"monthly_capacity": vs["production_capacity"], "available_percent": 35 + (idx * 5) % 40, "unit": vs["capacity_unit"], "shift_count": 2},
                "created_at": _ts(-60 + idx * 3),
                "updated_at": _ts(-3),
            }
            bump("vendors", await _upsert(db.vendors, "vendor_id", vdoc))

            comp_id = f"AT-COMP-DEMO0{idx}"
            cdoc = {
                "company_id": comp_id,
                "company_name": vs["company_name"],
                "registered_name": vs["legal_name"],
                "company_type": vs["company_type"],
                "industry": vs["industry"],
                "sector": vs["sector"],
                "gst_number": vs["gst_number"],
                "email": vs["email"],
                "mobile": vs["mobile"],
                "state": vs["state"],
                "district": vs["district"],
                "city": vs["city"],
                "address": vs["address"],
                "pincode": vs["pincode"],
                "description": vs["description"],
                "manufacturing_processes": vs["manufacturing_processes"],
                "machinery_capabilities": vs["machinery_capabilities"],
                "production_capacity": vs["production_capacity"],
                "verification_status": "verified",
                "registration_status": "submitted",
                "owner_user_id": ObjectId(vs["owner_id"]),
                "authorized_user_ids": [ObjectId(vs["owner_id"])],
                "registered_at": _ts(-60 + idx * 3),
                "updated_at": _ts(-3),
            }
            bump("companies", await _upsert(db.companies, "company_id", cdoc))

        # 3. Buyer Requirements
        req_specs = [
            {
                "requirement_id": "AT-REQ-DEMO01",
                "title": "CNC Machined Industrial Motor Housings",
                "industry": "Pumps, Valves & Hydraulics",
                "process": "CNC Machining",
                "quantity": 12000,
                "material": "Aluminium 6061/7075",
                "location_state": "Maharashtra",
                "budget_paise": 780000000,  # ₹78,00,000
                "required_certifications": ["ISO 9001:2015"],
                "required_machinery": ["Vertical Machining Centre (VMC)", "Coordinate Measuring Machine (CMM)"],
                "status": "rfq_issued",
                "targetDate": _ts(45),
                "description": "Precision anodized Al-6061 motor housings with ±0.02 mm bearing bore tolerance, 100% CMM inspection batch reports, and export-grade packaging.",
                "documents": [{"document_id": "AT-DOC-D01", "file_name": "MH-204-RevC.pdf", "document_type": "drawing", "revision": "C", "checksum_sha256": _sha("MH-204-RevC.pdf"), "uploaded_at": _ts(-18)}],
                "bom_items": [{"bom_item_id": "AT-BOM-D01", "part_number": "MH-204-BODY", "description": "Finned motor housing body", "material": "Al-6061-T6", "quantity": 12000, "unit": "pcs"}],
                "specifications": [{"spec_id": "AT-SPC-D01", "parameter": "Bore Tolerance", "value": "±0.02", "unit": "mm", "tolerance": "H7"}],
            },
            {
                "requirement_id": "AT-REQ-DEMO02",
                "title": "Stainless Steel 316L Switchgear Enclosures",
                "industry": "Industrial Fabrication",
                "process": "Laser Cutting",
                "quantity": 2500,
                "material": "Stainless Steel 304/316",
                "location_state": "Tamil Nadu",
                "budget_paise": 420000000,  # ₹42,00,000
                "required_certifications": ["ISO 9001:2015"],
                "required_machinery": ["Fiber Laser Cutting Machine"],
                "status": "published",
                "targetDate": _ts(35),
                "description": "IP65-rated stainless steel outdoor control enclosures with TIG-welded seams, gasket channels, powder coat finish, and salt-spray compliance.",
                "documents": [],
                "bom_items": [],
                "specifications": [{"spec_id": "AT-SPC-D02", "parameter": "Ingress Protection", "value": "IP65", "unit": "rating", "tolerance": "IEC 60529"}],
            },
            {
                "requirement_id": "AT-REQ-DEMO03",
                "title": "Forged Alloy Drive Shafts for Commercial EVs",
                "industry": "Automobile",
                "process": "Forging",
                "quantity": 8000,
                "material": "Mild Steel / Carbon Steel",
                "location_state": "Telangana",
                "budget_paise": 640000000,  # ₹64,00,000
                "required_certifications": ["ISO 9001:2015", "ISO 14001:2015"],
                "required_machinery": ["CNC Turning Centre / Lathe"],
                "status": "validated",
                "targetDate": _ts(60),
                "description": "Closed-die forged EN24 drive shafts, induction hardened splines, finish ground journals, and 100% ultrasonic NDT verification.",
                "documents": [],
                "bom_items": [],
                "specifications": [],
            },
            {
                "requirement_id": "AT-REQ-DEMO04",
                "title": "Solar Tracker Galvanised Mounting Brackets",
                "industry": "Solar & Wind Equipment",
                "process": "MIG/TIG Welding",
                "quantity": 15000,
                "material": "Mild Steel / Carbon Steel",
                "location_state": "Andhra Pradesh",
                "budget_paise": 350000000,  # ₹35,00,000
                "required_certifications": ["ISO 9001:2015"],
                "required_machinery": ["Hydraulic / Mechanical Press Brake"],
                "status": "rfq_issued",
                "targetDate": _ts(50),
                "description": "Hot-dip galvanised (85 µm minimum) structural tracker mounting brackets compliant with IS 2062 E250 steel specification.",
                "documents": [],
                "bom_items": [],
                "specifications": [],
            },
            {
                "requirement_id": "AT-REQ-DEMO05",
                "title": "PEEK Precision Sensor Valve Housings",
                "industry": "Medical & Scientific Devices",
                "process": "Injection Moulding",
                "quantity": 20000,
                "material": "Engineering Polymers (ABS/PA66/PEEK)",
                "location_state": "Gujarat",
                "budget_paise": 280000000,  # ₹28,00,000
                "required_certifications": ["ISO 9001:2015"],
                "required_machinery": [],
                "status": "draft",
                "targetDate": _ts(70),
                "description": "High-temperature medical-grade PEEK sensor housings moulded in cleanroom environment with lot traceability certificates.",
                "documents": [],
                "bom_items": [],
                "specifications": [],
            },
        ]
        for idx, rs in enumerate(req_specs):
            rdoc = {
                **rs,
                "owner_id": buyer_owner_oid,
                "shortlisted_vendor_ids": ["AT-VND-DEMO01", "AT-VND-DEMO05"] if idx == 0 else [],
                "history": [{"event": "created", "actor_id": buyer_owner_str, "status": "draft", "at": _ts(-22 + idx * 3)}],
                "created_at": _ts(-22 + idx * 3),
                "updated_at": _ts(-2),
            }
            bump("requirements", await _upsert(db.requirements, "requirement_id", rdoc))

        # 4. AI Matchmaking results using real weighted scorer
        all_vendors = await db.vendors.find({"verification_status": "verified"}, {"_id": 0}).to_list(length=50)
        for m_idx, req in enumerate(req_specs[:2], start=1):
            ranked = sorted([_score_vendor(req, v, DEFAULT_WEIGHTS) for v in all_vendors], key=lambda x: x["score"], reverse=True)[:5]
            mdoc = {
                "result_id": f"AT-MTH-DEMO0{m_idx}",
                "requirement_id": req["requirement_id"],
                "owner_id": buyer_owner_str,
                "weights": DEFAULT_WEIGHTS,
                "matches": ranked,
                "shortlisted_vendor_ids": [r["vendor_id"] for r in ranked[:2]],
                "feedback": [{"user_id": buyer_user_id, "useful": True, "comments": "Accurate ranking of CNC/sheet metal partners.", "created_at": _ts(-10)}],
                "engine": "deterministic_weighted_v1",
                "advisory_only": True,
                "created_at": _ts(-12 + m_idx),
                "updated_at": _ts(-10),
            }
            bump("match_results", await _upsert(db.match_results, "result_id", mdoc))

        # 5. RFQs with confidential quotations
        rfq_specs = [
            {
                "rfq_id": "AT-RFQ-DEMO01",
                "requirement_id": "AT-REQ-DEMO01",
                "owner_id": buyer_owner_str,
                "title": "RFQ: CNC Machined Industrial Motor Housings (12,000 units)",
                "instructions": "Include tooling amortization, CMM inspection plan, and staggered monthly delivery schedule.",
                "due_date": _ts(10),
                "status": "open",
                "invitations": [
                    {"vendor_id": "AT-VND-DEMO01", "status": "quoted", "invited_at": _ts(-12)},
                    {"vendor_id": "AT-VND-DEMO05", "status": "quoted", "invited_at": _ts(-12)},
                ],
                "responses": [
                    {"response_id": "AT-QTE-D01", "vendor_id": "AT-VND-DEMO01", "quoted_amount_paise": 745000000, "currency": "INR", "lead_time_days": 38, "notes": "Includes Zeiss CMM first-article report.", "submitted_by": str(user_obj_ids["AT-USER-DEMO02"]), "submitted_by_user_id": "AT-USER-DEMO02", "submitted_at": _ts(-8)},
                    {"response_id": "AT-QTE-D02", "vendor_id": "AT-VND-DEMO05", "quoted_amount_paise": 768000000, "currency": "INR", "lead_time_days": 34, "notes": "5-axis single-setup machining with NABL cert.", "submitted_by": str(user_obj_ids["AT-USER-DEMO02"]), "submitted_by_user_id": "AT-USER-DEMO02", "submitted_at": _ts(-7)},
                ],
                "amendments": [],
                "created_at": _ts(-12),
                "updated_at": _ts(-7),
            },
            {
                "rfq_id": "AT-RFQ-DEMO02",
                "requirement_id": "AT-REQ-DEMO04",
                "owner_id": buyer_owner_str,
                "title": "RFQ: Solar Tracker Galvanised Mounting Brackets (15,000 units)",
                "instructions": "Quote per lot of 5,000 units with hot-dip galvanising DFT certificate.",
                "due_date": _ts(14),
                "status": "open",
                "invitations": [
                    {"vendor_id": "AT-VND-DEMO03", "status": "quoted", "invited_at": _ts(-9)},
                    {"vendor_id": "AT-VND-DEMO06", "status": "invited", "invited_at": _ts(-9)},
                ],
                "responses": [
                    {"response_id": "AT-QTE-D03", "vendor_id": "AT-VND-DEMO03", "quoted_amount_paise": 332000000, "currency": "INR", "lead_time_days": 28, "notes": "Ready laser capacity at Ambattur.", "submitted_by": str(user_obj_ids["AT-USER-DEMO04"]), "submitted_by_user_id": "AT-USER-DEMO04", "submitted_at": _ts(-5)},
                ],
                "amendments": [],
                "created_at": _ts(-9),
                "updated_at": _ts(-5),
            },
            {
                "rfq_id": "AT-RFQ-DEMO03",
                "requirement_id": "AT-REQ-DEMO02",
                "owner_id": buyer_owner_str,
                "title": "RFQ: SS316L IP65 Switchgear Enclosures",
                "instructions": "Provide IP65 test certification evidence with commercial quote.",
                "due_date": _ts(18),
                "status": "open",
                "invitations": [{"vendor_id": "AT-VND-DEMO03", "status": "invited", "invited_at": _ts(-4)}],
                "responses": [],
                "amendments": [],
                "created_at": _ts(-4),
                "updated_at": _ts(-4),
            },
        ]
        for r in rfq_specs:
            bump("rfqs", await _upsert(db.rfqs, "rfq_id", r))

        # 6. Reverse Auctions & Bids
        auction_specs = [
            {
                "auction_id": "AT-AUC-DEMO01",
                "title": "Q1 Motor Housing Reverse Auction",
                "description": "Sealed reverse bidding for 12,000 CNC machined Al-6061 motor housings.",
                "requirement_id": "AT-REQ-DEMO01",
                "owner_id": buyer_owner_str,
                "owner_user_id": buyer_user_id,
                "bid_deadline": _ts(7),
                "ceiling_amount_paise": 780000000,
                "minimum_decrement_paise": 2500000,
                "currency": "INR",
                "auction_type": "reverse_sealed",
                "status": "open",
                "invited_vendor_ids": ["AT-VND-DEMO01", "AT-VND-DEMO05"],
                "awarded_bid_id": None,
                "created_at": _ts(-6),
                "updated_at": _ts(-2),
            },
            {
                "auction_id": "AT-AUC-DEMO02",
                "title": "Solar Tracker Bracket Lot Bidding",
                "description": "Reverse auction for 15,000 galvanised mounting brackets.",
                "requirement_id": "AT-REQ-DEMO04",
                "owner_id": buyer_owner_str,
                "owner_user_id": buyer_user_id,
                "bid_deadline": _ts(12),
                "ceiling_amount_paise": 350000000,
                "minimum_decrement_paise": 1000000,
                "currency": "INR",
                "auction_type": "reverse_sealed",
                "status": "open",
                "invited_vendor_ids": ["AT-VND-DEMO03", "AT-VND-DEMO06"],
                "awarded_bid_id": None,
                "created_at": _ts(-4),
                "updated_at": _ts(-1),
            },
            {
                "auction_id": "AT-AUC-DEMO03",
                "title": "Precision Shaft Batch A — Closed & Awarded",
                "description": "Completed reverse auction awarded to Bharat Precision Engineering.",
                "requirement_id": "AT-REQ-DEMO03",
                "owner_id": buyer_owner_str,
                "owner_user_id": buyer_user_id,
                "bid_deadline": _ts(-15),
                "ceiling_amount_paise": 480000000,
                "minimum_decrement_paise": 1000000,
                "currency": "INR",
                "auction_type": "reverse_sealed",
                "status": "awarded",
                "invited_vendor_ids": ["AT-VND-DEMO01", "AT-VND-DEMO02"],
                "awarded_bid_id": "AT-BID-DEMO03",
                "awarded_vendor_id": "AT-VND-DEMO01",
                "award_justification": "Lowest compliant L1 bid with IATF 16949 & Zeiss CMM lab.",
                "awarded_at": _ts(-14),
                "created_at": _ts(-25),
                "updated_at": _ts(-14),
            },
        ]
        for a in auction_specs:
            bump("auctions", await _upsert(db.auctions, "auction_id", a))

        bid_specs = [
            {"bid_id": "AT-BID-DEMO01", "auction_id": "AT-AUC-DEMO01", "owner_id": str(user_obj_ids["AT-USER-DEMO02"]), "bidder_user_id": "AT-USER-DEMO02", "vendor_id": "AT-VND-DEMO01", "amount_paise": 738000000, "currency": "INR", "technical_response": "5-axis fixture ready, 35-day lead time.", "revision": 2, "revisions": [{"amount_paise": 745000000, "revision": 1, "revised_at": _ts(-4)}], "created_at": _ts(-5), "updated_at": _ts(-2)},
            {"bid_id": "AT-BID-DEMO02", "auction_id": "AT-AUC-DEMO01", "owner_id": str(user_obj_ids["AT-USER-DEMO05"]), "bidder_user_id": "AT-USER-DEMO05", "vendor_id": "AT-VND-DEMO05", "amount_paise": 759000000, "currency": "INR", "technical_response": "AS9100D line capacity reserved.", "revision": 1, "revisions": [], "created_at": _ts(-4), "updated_at": _ts(-4)},
            {"bid_id": "AT-BID-DEMO03", "auction_id": "AT-AUC-DEMO03", "owner_id": str(user_obj_ids["AT-USER-DEMO02"]), "bidder_user_id": "AT-USER-DEMO02", "vendor_id": "AT-VND-DEMO01", "amount_paise": 452000000, "currency": "INR", "technical_response": "Full PPAP Level 3 package included.", "revision": 1, "revisions": [], "created_at": _ts(-20), "updated_at": _ts(-20)},
            {"bid_id": "AT-BID-DEMO04", "auction_id": "AT-AUC-DEMO03", "owner_id": str(user_obj_ids["AT-USER-DEMO03"]), "bidder_user_id": "AT-USER-DEMO03", "vendor_id": "AT-VND-DEMO02", "amount_paise": 469000000, "currency": "INR", "technical_response": "In-house forging + heat treatment.", "revision": 1, "revisions": [], "created_at": _ts(-19), "updated_at": _ts(-19)},
        ]
        for b in bid_specs:
            bump("bids", await _upsert(db.bids, "bid_id", b))

        # 7. Vendor Evaluations
        eval_specs = [
            {
                "evaluation_id": "AT-EVL-DEMO01",
                "requirement_id": "AT-REQ-DEMO01",
                "vendor_id": "AT-VND-DEMO01",
                "auction_id": "AT-AUC-DEMO01",
                "owner_id": buyer_owner_str,
                "status": "approved",
                "technical": {"score": 94, "weight": 40, "remarks": "Strong CMM and 5-axis tolerance capability.", "assessed_by": "AT-USER-DEMO07", "assessed_at": _ts(-10)},
                "financial": {"score": 88, "weight": 35, "remarks": "Competitive L1 quote and CRISIL A- rating.", "assessed_by": "AT-USER-DEMO09", "assessed_at": _ts(-9)},
                "quality": {"score": 92, "weight": 25, "remarks": "IATF 16949 & ISO 9001 verified.", "assessed_by": "AT-USER-DEMO06", "assessed_at": _ts(-9)},
                "weighted_score": 91.4,
                "notes": "Recommended primary supplier.",
                "created_at": _ts(-11),
                "updated_at": _ts(-8),
            },
            {
                "evaluation_id": "AT-EVL-DEMO02",
                "requirement_id": "AT-REQ-DEMO04",
                "vendor_id": "AT-VND-DEMO03",
                "auction_id": "AT-AUC-DEMO02",
                "owner_id": buyer_owner_str,
                "status": "in_progress",
                "technical": {"score": 87, "weight": 40, "remarks": "Good laser & press brake capacity.", "assessed_by": "AT-USER-DEMO07", "assessed_at": _ts(-4)},
                "financial": {"score": 83, "weight": 35, "remarks": "Within budget ceiling.", "assessed_by": "AT-USER-DEMO09", "assessed_at": _ts(-3)},
                "quality": None,
                "weighted_score": 85.1,
                "notes": "Pending final quality audit confirmation.",
                "created_at": _ts(-5),
                "updated_at": _ts(-3),
            },
        ]
        for e in eval_specs:
            bump("evaluations", await _upsert(db.evaluations, "evaluation_id", e))

        # 8. Contracts & Purchase Orders
        contract_specs = [
            {"contract_id": "AT-CTR-DEMO01", "title": "Master Supply Agreement — Precision Shafts", "requirement_id": "AT-REQ-DEMO03", "vendor_id": "AT-VND-DEMO01", "owner_id": buyer_owner_str, "value_paise": 452000000, "currency": "INR", "terms": "Net 15 post-milestone approval; ISO 9001 & CMM test cert mandatory per batch.", "status": "active", "signatures": [], "start_date": _ts(-14), "end_date": _ts(90), "history": [{"event": "activated", "actor_user_id": buyer_user_id, "at": _ts(-13)}], "created_at": _ts(-14), "updated_at": _ts(-13)},
            {"contract_id": "AT-CTR-DEMO02", "title": "Sheet Metal Enclosure Supply Contract", "requirement_id": "AT-REQ-DEMO02", "vendor_id": "AT-VND-DEMO03", "owner_id": buyer_owner_str, "value_paise": 286000000, "currency": "INR", "terms": "Staggered delivery in 3 batches; IP65 witness test prior to final dispatch.", "status": "active", "signatures": [], "start_date": _ts(-20), "end_date": _ts(60), "history": [{"event": "activated", "actor_user_id": buyer_user_id, "at": _ts(-18)}], "created_at": _ts(-20), "updated_at": _ts(-18)},
            {"contract_id": "AT-CTR-DEMO03", "title": "Draft Contract — Pump & Motor Housings", "requirement_id": "AT-REQ-DEMO01", "vendor_id": "AT-VND-DEMO05", "owner_id": buyer_owner_str, "value_paise": 510000000, "currency": "INR", "terms": "Draft pending final auction award confirmation.", "status": "draft", "signatures": [], "start_date": _ts(5), "end_date": _ts(120), "history": [{"event": "created", "actor_user_id": buyer_user_id, "at": _ts(-3)}], "created_at": _ts(-3), "updated_at": _ts(-3)},
        ]
        for c in contract_specs:
            bump("contracts", await _upsert(db.contracts, "contract_id", c))

        order_specs = [
            {"order_id": "AT-PO-DEMO01", "title": "PO-2026-101 Precision Shaft Assembly Batch 1", "contract_id": "AT-CTR-DEMO01", "vendor_id": "AT-VND-DEMO01", "owner_id": buyer_owner_str, "amount_paise": 226000000, "currency": "INR", "status": "confirmed", "delivery_due_date": _ts(25), "notes": "First 50% batch delivery to Pune plant.", "history": [{"event": "confirmed", "at": _ts(-10)}], "created_at": _ts(-12), "updated_at": _ts(-10)},
            {"order_id": "AT-PO-DEMO02", "title": "PO-2026-102 SS316L Enclosures Lot 1", "contract_id": "AT-CTR-DEMO02", "vendor_id": "AT-VND-DEMO03", "owner_id": buyer_owner_str, "amount_paise": 143000000, "currency": "INR", "status": "confirmed", "delivery_due_date": _ts(18), "notes": "IP65 gasket fitment required.", "history": [{"event": "confirmed", "at": _ts(-14)}], "created_at": _ts(-16), "updated_at": _ts(-14)},
            {"order_id": "AT-PO-DEMO03", "title": "PO-2026-103 Forged Blanks Trial Lot", "contract_id": "AT-CTR-DEMO01", "vendor_id": "AT-VND-DEMO02", "owner_id": buyer_owner_str, "amount_paise": 84000000, "currency": "INR", "status": "issued", "delivery_due_date": _ts(30), "notes": "Heat treatment hardness test certificate required.", "history": [{"event": "created", "at": _ts(-5)}], "created_at": _ts(-5), "updated_at": _ts(-5)},
        ]
        for o in order_specs:
            bump("purchase_orders", await _upsert(db.purchase_orders, "order_id", o))

        # 9. Projects, Tasks & Deliveries
        project_specs = [
            {"project_id": "AT-PRJ-DEMO01", "title": "Precision Shaft Assembly Program", "description": "End-to-end CNC machining, grinding, induction hardening and CMM certification of 4,000 EV drive shafts.", "requirement_id": "AT-REQ-DEMO03", "contract_id": "AT-CTR-DEMO01", "vendor_id": "AT-VND-DEMO01", "owner_id": buyer_owner_str, "owner_user_id": buyer_user_id, "buyer_name": buyer_name, "contract_value_paise": 452000000, "currency": "INR", "progress": 82, "status": "in_progress", "start_date": _ts(-30), "target_date": _ts(20), "metadata": {}, "created_at": _ts(-30), "updated_at": _ts(-1)},
            {"project_id": "AT-PRJ-DEMO02", "title": "IP65 Sheet Metal Enclosure Fabrication", "description": "Laser cutting, welding, surface coating and assembly of 2,500 industrial switchgear enclosures.", "requirement_id": "AT-REQ-DEMO02", "contract_id": "AT-CTR-DEMO02", "vendor_id": "AT-VND-DEMO03", "owner_id": buyer_owner_str, "owner_user_id": buyer_user_id, "buyer_name": buyer_name, "contract_value_paise": 286000000, "currency": "INR", "progress": 64, "status": "in_progress", "start_date": _ts(-22), "target_date": _ts(28), "metadata": {}, "created_at": _ts(-22), "updated_at": _ts(-2)},
            {"project_id": "AT-PRJ-DEMO03", "title": "Aerospace Bracket Pilot Run", "description": "First-article qualification batch of 300 5-axis machined aerospace brackets.", "requirement_id": "AT-REQ-DEMO01", "contract_id": "AT-CTR-DEMO03", "vendor_id": "AT-VND-DEMO05", "owner_id": buyer_owner_str, "owner_user_id": buyer_user_id, "buyer_name": buyer_name, "contract_value_paise": 185000000, "currency": "INR", "progress": 38, "status": "planned", "start_date": _ts(-8), "target_date": _ts(42), "metadata": {}, "created_at": _ts(-8), "updated_at": _ts(-1)},
            {"project_id": "AT-PRJ-DEMO04", "title": "Switchgear Busbar Assembly — Completed", "description": "Delivered 1,200 tin-plated copper busbar kits with full continuity & torque testing.", "requirement_id": "AT-REQ-DEMO04", "contract_id": None, "vendor_id": "AT-VND-DEMO06", "owner_id": buyer_owner_str, "owner_user_id": buyer_user_id, "buyer_name": buyer_name, "contract_value_paise": 124000000, "currency": "INR", "progress": 100, "status": "completed", "start_date": _ts(-65), "target_date": _ts(-10), "metadata": {}, "created_at": _ts(-65), "updated_at": _ts(-10)},
        ]
        for p in project_specs:
            bump("projects", await _upsert(db.projects, "project_id", p))

        task_specs = [
            {"task_id": "AT-TSK-DEMO01", "project_id": "AT-PRJ-DEMO01", "owner_id": buyer_owner_str, "title": "First-article CMM dimensional report", "description": "Verify bore concentricity & spline profile.", "priority": "high", "status": "done", "progress": 100, "due_date": _ts(-5), "created_at": _ts(-20), "updated_at": _ts(-5)},
            {"task_id": "AT-TSK-DEMO02", "project_id": "AT-PRJ-DEMO01", "owner_id": buyer_owner_str, "title": "Induction hardening lot qualification", "description": "Verify 58–62 HRC case depth.", "priority": "high", "status": "in_progress", "progress": 70, "due_date": _ts(6), "created_at": _ts(-10), "updated_at": _ts(-1)},
            {"task_id": "AT-TSK-DEMO03", "project_id": "AT-PRJ-DEMO02", "owner_id": buyer_owner_str, "title": "Powder coating DFT inspection", "description": "Check 65 µm minimum coating thickness.", "priority": "normal", "status": "todo", "progress": 0, "due_date": _ts(12), "created_at": _ts(-7), "updated_at": _ts(-7)},
        ]
        for t in task_specs:
            bump("tasks", await _upsert(db.tasks, "task_id", t))

        delivery_specs = [
            {"delivery_id": "AT-DLV-DEMO01", "project_id": "AT-PRJ-DEMO01", "batch_number": "B2026-01", "quantity": 1500, "unit": "units", "carrier": "Blue Dart Freight", "tracking_ref": "BD-IND-884120", "notes": "Export pallets with VCI anti-rust wrap.", "recorded_by": "AT-USER-DEMO02", "status": "dispatched", "created_at": _ts(-6)},
            {"delivery_id": "AT-DLV-DEMO02", "project_id": "AT-PRJ-DEMO04", "batch_number": "B2026-FINAL", "quantity": 1200, "unit": "kits", "carrier": "VRL Logistics", "tracking_ref": "VRL-VIZ-551092", "notes": "Received and GRN cleared.", "recorded_by": "AT-USER-DEMO03", "status": "delivered", "created_at": _ts(-12)},
        ]
        for d in delivery_specs:
            bump("deliveries", await _upsert(db.deliveries, "delivery_id", d))

        # 10. Milestones & Separate Multi-Party Approvals
        milestone_specs = [
            {"milestone_id": "AT-MIL-DEMO01", "project_id": "AT-PRJ-DEMO01", "owner_id": buyer_owner_str, "vendor_id": "AT-VND-DEMO01", "title": "Prototype & FAI Approval", "description": "First 25 sample shafts with full CMM report.", "amount_paise": 90400000, "due_date": _ts(-8), "required_approver_roles": ["buyer", "quality_inspector"], "status": "technically_completed", "evidence": [{"evidence_id": "AT-EVD-D01", "file_name": "FAI-CMM-Report-Batch01.pdf", "description": "All critical dims within ±0.02 mm", "uploaded_by": "AT-USER-DEMO02", "uploaded_at": _ts(-10)}], "history": [{"event": "technically_completed", "actor_user_id": "AT-USER-DEMO06", "at": _ts(-8)}], "created_at": _ts(-28), "updated_at": _ts(-8)},
            {"milestone_id": "AT-MIL-DEMO02", "project_id": "AT-PRJ-DEMO01", "owner_id": buyer_owner_str, "vendor_id": "AT-VND-DEMO01", "title": "Batch 1 Dispatch (1,500 Units)", "description": "Packaged & dispatched with MTC and hardness certs.", "amount_paise": 180800000, "due_date": _ts(5), "required_approver_roles": ["buyer", "quality_inspector"], "status": "submitted", "evidence": [], "history": [{"event": "submitted", "actor_user_id": "AT-USER-DEMO02", "at": _ts(-2)}], "created_at": _ts(-28), "updated_at": _ts(-2)},
            {"milestone_id": "AT-MIL-DEMO03", "project_id": "AT-PRJ-DEMO02", "owner_id": buyer_owner_str, "vendor_id": "AT-VND-DEMO03", "title": "Laser Cutting & Welding Completion", "description": "1,250 enclosure shells welded and leak-tested.", "amount_paise": 114400000, "due_date": _ts(9), "required_approver_roles": ["buyer"], "status": "technically_completed", "evidence": [], "history": [{"event": "technically_completed", "actor_user_id": "AT-USER-DEMO06", "at": _ts(-3)}], "created_at": _ts(-20), "updated_at": _ts(-3)},
            {"milestone_id": "AT-MIL-DEMO04", "project_id": "AT-PRJ-DEMO04", "owner_id": buyer_owner_str, "vendor_id": "AT-VND-DEMO06", "title": "Final Delivery & GRN Sign-off", "description": "1,200 busbar kits accepted at buyer plant.", "amount_paise": 124000000, "due_date": _ts(-10), "required_approver_roles": ["buyer"], "status": "technically_completed", "evidence": [], "history": [{"event": "technically_completed", "actor_user_id": buyer_user_id, "at": _ts(-10)}], "created_at": _ts(-60), "updated_at": _ts(-10)},
        ]
        for m in milestone_specs:
            bump("milestones", await _upsert(db.milestones, "milestone_id", m))

        approval_specs = [
            {
                "approval_id": "AT-APR-DEMO01",
                "milestone_id": "AT-MIL-DEMO01",
                "project_id": "AT-PRJ-DEMO01",
                "owner_id": buyer_owner_str,
                "vendor_id": "AT-VND-DEMO01",
                "required_approvers": ["buyer", "quality_inspector"],
                "status": "approved",
                "notes": "Both buyer and inspector independently approved FAI.",
                "decisions": [
                    {"approver_user_id": "AT-USER-DEMO06", "role": "quality_inspector", "decision": "approved", "comments": "CMM report verified.", "decided_at": _ts(-7)},
                    {"approver_user_id": buyer_user_id, "role": "buyer", "decision": "approved", "comments": "Approved for production release.", "decided_at": _ts(-6)},
                ],
                "history": [{"event": "approved", "actor_user_id": buyer_user_id, "at": _ts(-6)}],
                "created_at": _ts(-8),
                "updated_at": _ts(-6),
            },
            {
                "approval_id": "AT-APR-DEMO02",
                "milestone_id": "AT-MIL-DEMO02",
                "project_id": "AT-PRJ-DEMO01",
                "owner_id": buyer_owner_str,
                "vendor_id": "AT-VND-DEMO01",
                "required_approvers": ["buyer", "quality_inspector"],
                "status": "partially_approved",
                "notes": "Inspector signed off; awaiting buyer commercial approval.",
                "decisions": [
                    {"approver_user_id": "AT-USER-DEMO06", "role": "quality_inspector", "decision": "approved", "comments": "Hardness certs look good.", "decided_at": _ts(-1)},
                ],
                "history": [{"event": "approved", "actor_user_id": "AT-USER-DEMO06", "at": _ts(-1)}],
                "created_at": _ts(-2),
                "updated_at": _ts(-1),
            },
            {
                "approval_id": "AT-APR-DEMO03",
                "milestone_id": "AT-MIL-DEMO03",
                "project_id": "AT-PRJ-DEMO02",
                "owner_id": buyer_owner_str,
                "vendor_id": "AT-VND-DEMO03",
                "required_approvers": ["buyer"],
                "status": "pending",
                "notes": "Pending IP65 witness test review.",
                "decisions": [],
                "history": [{"event": "created", "actor_user_id": buyer_user_id, "at": _ts(-2)}],
                "created_at": _ts(-2),
                "updated_at": _ts(-2),
            },
            {
                "approval_id": "AT-APR-DEMO04",
                "milestone_id": "AT-MIL-DEMO04",
                "project_id": "AT-PRJ-DEMO04",
                "owner_id": buyer_owner_str,
                "vendor_id": "AT-VND-DEMO06",
                "required_approvers": ["buyer"],
                "status": "approved",
                "notes": "Final delivery accepted.",
                "decisions": [{"approver_user_id": buyer_user_id, "role": "buyer", "decision": "approved", "comments": "GRN cleared.", "decided_at": _ts(-9)}],
                "history": [{"event": "approved", "actor_user_id": buyer_user_id, "at": _ts(-9)}],
                "created_at": _ts(-10),
                "updated_at": _ts(-9),
            },
        ]
        for ap in approval_specs:
            bump("milestone_approvals", await _upsert(db.milestone_approvals, "approval_id", ap))

        # 11. Quality Plans, Inspections & Non-Conformances
        for ip in [
            {"plan_id": "AT-IPL-DEMO01", "title": "Shaft Dimensional & Hardness Plan", "project_id": "AT-PRJ-DEMO01", "owner_id": buyer_owner_str, "standards": ["ISO 9001:2015", "IATF 16949"], "checklist_items": ["CMM Bore Check", "Rockwell Hardness HRC", "Surface Roughness Ra"], "created_at": _ts(-25), "updated_at": _ts(-25)},
            {"plan_id": "AT-IPL-DEMO02", "title": "IP65 Enclosure Quality Plan", "project_id": "AT-PRJ-DEMO02", "owner_id": buyer_owner_str, "standards": ["IEC 60529", "ISO 9001:2015"], "checklist_items": ["Weld Visual Check", "DFT Coating Thickness", "Water Jet Ingress Test"], "created_at": _ts(-18), "updated_at": _ts(-18)},
        ]:
            bump("inspection_plans", await _upsert(db.inspection_plans, "plan_id", ip))

        for insp in [
            {"inspection_id": "AT-INS-DEMO01", "project_id": "AT-PRJ-DEMO01", "vendor_id": "AT-VND-DEMO01", "plan_id": "AT-IPL-DEMO01", "title": "FAI Dimensional Inspection", "owner_id": buyer_owner_str, "inspector_user_id": "AT-USER-DEMO06", "status": "completed", "result": "passed", "summary": "All 25 samples passed GD&T and concentricity.", "certificate_id": "AT-QCR-DEMO01", "checklist": [], "measurements": [], "evidence": [], "scheduled_date": _ts(-10), "completed_at": _ts(-9), "created_at": _ts(-15), "updated_at": _ts(-9)},
            {"inspection_id": "AT-INS-DEMO02", "project_id": "AT-PRJ-DEMO02", "vendor_id": "AT-VND-DEMO03", "plan_id": "AT-IPL-DEMO02", "title": "Weld & Gasket Fitment Check", "owner_id": buyer_owner_str, "inspector_user_id": "AT-USER-DEMO06", "status": "in_progress", "result": None, "summary": "", "certificate_id": None, "checklist": [], "measurements": [], "evidence": [], "scheduled_date": _ts(2), "created_at": _ts(-6), "updated_at": _ts(-1)},
            {"inspection_id": "AT-INS-DEMO03", "project_id": "AT-PRJ-DEMO03", "vendor_id": "AT-VND-DEMO05", "plan_id": None, "title": "NDT Ultrasonic Crack Screening", "owner_id": buyer_owner_str, "inspector_user_id": "AT-USER-DEMO06", "status": "scheduled", "result": None, "summary": "", "certificate_id": None, "checklist": [], "measurements": [], "evidence": [], "scheduled_date": _ts(11), "created_at": _ts(-3), "updated_at": _ts(-3)},
            {"inspection_id": "AT-INS-DEMO04", "project_id": "AT-PRJ-DEMO04", "vendor_id": "AT-VND-DEMO06", "plan_id": None, "title": "Final Dispatch Acceptance Test", "owner_id": buyer_owner_str, "inspector_user_id": "AT-USER-DEMO06", "status": "completed", "result": "passed", "summary": "Torque and continuity checks passed 100%.", "certificate_id": "AT-QCR-DEMO02", "checklist": [], "measurements": [], "evidence": [], "scheduled_date": _ts(-14), "completed_at": _ts(-13), "created_at": _ts(-18), "updated_at": _ts(-13)},
        ]:
            bump("inspections", await _upsert(db.inspections, "inspection_id", insp))

        for nc in [
            {"nc_id": "AT-NCR-DEMO01", "inspection_id": "AT-INS-DEMO02", "project_id": "AT-PRJ-DEMO02", "owner_id": buyer_owner_str, "title": "Minor powder-coat thickness variance on corner", "severity": "low", "description": "Two units measured 58 µm vs 65 µm spec.", "corrective_action": "Booth nozzle pressure recalibrated; units re-coated.", "status": "open", "created_at": _ts(-2), "updated_at": _ts(-1)},
            {"nc_id": "AT-NCR-DEMO02", "inspection_id": "AT-INS-DEMO01", "project_id": "AT-PRJ-DEMO01", "owner_id": buyer_owner_str, "title": "Packaging label barcode smear", "severity": "low", "description": "Thermal ribbon faded on pallet #3.", "corrective_action": "Replaced labels and verified scan readability.", "status": "closed", "closed_by": "AT-USER-DEMO06", "closed_at": _ts(-7), "created_at": _ts(-9), "updated_at": _ts(-7)},
        ]:
            bump("non_conformances", await _upsert(db.non_conformances, "nc_id", nc))

        # 12. Consultants & Assignments
        for con in [
            {"consultant_id": "AT-CON-DEMO01", "name": "Apex Quality & NDT Services", "category": "quality", "description": "NABL-accredited ultrasonic, radiographic, and dimensional inspection engineers.", "specialisations": ["NDT Inspection (UT / MPI / DPT / RT)", "ISO 9001:2015", "PPAP Audits"], "service_regions": ["Maharashtra", "Karnataka", "Tamil Nadu"], "owner_id": str(user_obj_ids["AT-USER-DEMO06"]), "owner_user_id": "AT-USER-DEMO06", "verification_status": "verified", "qualifications": [], "experience": [], "created_at": _ts(-40), "updated_at": _ts(-10)},
            {"consultant_id": "AT-CON-DEMO02", "name": "Mechatronics Design Advisory", "category": "engineering", "description": "DFM/DFA reviews, GD&T stack-up studies and tooling validation for industrial OEMs.", "specialisations": ["CAD/CAM Programming", "GD&T & Metrology"], "service_regions": ["Pan-India"], "owner_id": str(user_obj_ids["AT-USER-DEMO07"]), "owner_user_id": "AT-USER-DEMO07", "verification_status": "verified", "qualifications": [], "experience": [], "created_at": _ts(-38), "updated_at": _ts(-8)},
            {"consultant_id": "AT-CON-DEMO03", "name": "Southern Infra PMC Partners", "category": "pmc", "description": "Program scheduling, supplier expediting and milestone risk tracking.", "specialisations": ["Lean Manufacturing & Six Sigma", "Project Controls"], "service_regions": ["Andhra Pradesh", "Telangana", "Tamil Nadu"], "owner_id": str(user_obj_ids["AT-USER-DEMO08"]), "owner_user_id": "AT-USER-DEMO08", "verification_status": "verified", "qualifications": [], "experience": [], "created_at": _ts(-32), "updated_at": _ts(-6)},
        ]:
            bump("consultants", await _upsert(db.consultants, "consultant_id", con))

        for ca in [
            {"assignment_id": "AT-CAS-DEMO01", "consultant_id": "AT-CON-DEMO01", "project_id": "AT-PRJ-DEMO01", "scope": "Third-party FAI & batch CMM witnessing", "fee_paise": 6500000, "owner_id": buyer_owner_str, "status": "approved", "reports": [{"report_id": "AT-CRP-D01", "title": "FAI Witness Report", "summary": "Compliant with drawings.", "submitted_by": "AT-USER-DEMO06", "submitted_at": _ts(-8)}], "invoice": None, "payment_status": "pending_authorization", "created_at": _ts(-22), "updated_at": _ts(-7)},
            {"assignment_id": "AT-CAS-DEMO02", "consultant_id": "AT-CON-DEMO03", "project_id": "AT-PRJ-DEMO02", "scope": "Weekly expediting and dispatch readiness audit", "fee_paise": 4800000, "owner_id": buyer_owner_str, "status": "accepted", "reports": [], "invoice": None, "payment_status": "unpaid", "created_at": _ts(-14), "updated_at": _ts(-10)},
        ]:
            bump("consultant_assignments", await _upsert(db.consultant_assignments, "assignment_id", ca))

        # 13. Finance: Beneficiaries, Commissions, Payment Orders, Settlements, Balanced Ledger, Refunds & Disputes
        for ben in [
            {"beneficiary_id": "AT-BEN-DEMO01", "vendor_id": "AT-VND-DEMO01", "account_holder_name": "Bharat Precision Engineering Pvt Ltd", "bank_name": "HDFC Bank", "account_last4": "4821", "ifsc": "HDFC0000421", "upi_vpa": "bharatprecision@hdfcbank", "owner_id": str(user_obj_ids["AT-USER-DEMO02"]), "verification_status": "verified", "active": True, "created_at": _ts(-40), "updated_at": _ts(-35)},
            {"beneficiary_id": "AT-BEN-DEMO02", "vendor_id": "AT-VND-DEMO03", "account_holder_name": "Kaveri Sheet Metal & Fabrication", "bank_name": "ICICI Bank", "account_last4": "9104", "ifsc": "ICIC0000085", "upi_vpa": "kaverifab@icici", "owner_id": str(user_obj_ids["AT-USER-DEMO04"]), "verification_status": "verified", "active": True, "created_at": _ts(-30), "updated_at": _ts(-26)},
            {"beneficiary_id": "AT-BEN-DEMO03", "vendor_id": "AT-VND-DEMO06", "account_holder_name": "Andhra Heavy Electricals & Assemblies", "bank_name": "Union Bank of India", "account_last4": "3317", "ifsc": "UBIN0532142", "upi_vpa": "andhraheavy@unionbank", "owner_id": str(user_obj_ids["AT-USER-DEMO03"]), "verification_status": "verified", "active": True, "created_at": _ts(-50), "updated_at": _ts(-45)},
        ]:
            bump("beneficiaries", await _upsert(db.beneficiaries, "beneficiary_id", ben))

        for rule in [
            {"rule_id": "AT-CMR-DEMO01", "name": "Standard Marketplace Fee (2.5%)", "rate_bps": 250, "flat_fee_paise": 0, "category": "default", "active": True, "created_by": "AT-USER-DEMO09", "created_at": _ts(-60), "updated_at": _ts(-60)},
            {"rule_id": "AT-CMR-DEMO02", "name": "Enterprise High-Value Fee (1.5%)", "rate_bps": 150, "flat_fee_paise": 0, "category": "enterprise", "active": True, "created_by": "AT-USER-DEMO09", "created_at": _ts(-60), "updated_at": _ts(-60)},
            {"rule_id": "AT-CMR-DEMO03", "name": "MSME Promotional Fee (1.0%)", "rate_bps": 100, "flat_fee_paise": 0, "category": "msme", "active": True, "created_by": "AT-USER-DEMO09", "created_at": _ts(-30), "updated_at": _ts(-30)},
        ]:
            bump("commission_rules", await _upsert(db.commission_rules, "rule_id", rule))

        for pay in [
            {"payment_order_id": "AT-PAY-DEMO01", "project_id": "AT-PRJ-DEMO01", "milestone_id": "AT-MIL-DEMO01", "beneficiary_id": "AT-BEN-DEMO01", "amount_paise": 90400000, "currency": "INR", "description": "Milestone 1 FAI payout (all independent approvals completed)", "owner_id": buyer_owner_str, "status": "authorized", "financially_authorized": True, "authorized_by": "AT-USER-DEMO09", "authorized_at": _ts(-5), "provider_status": "not_configured", "created_at": _ts(-6), "updated_at": _ts(-5)},
            {"payment_order_id": "AT-PAY-DEMO02", "project_id": "AT-PRJ-DEMO04", "milestone_id": "AT-MIL-DEMO04", "beneficiary_id": "AT-BEN-DEMO03", "amount_paise": 124000000, "currency": "INR", "description": "Final busbar program payout", "owner_id": buyer_owner_str, "status": "authorized", "financially_authorized": True, "authorized_by": "AT-USER-DEMO09", "authorized_at": _ts(-8), "provider_status": "not_configured", "created_at": _ts(-9), "updated_at": _ts(-8)},
            {"payment_order_id": "AT-PAY-DEMO03", "project_id": "AT-PRJ-DEMO02", "milestone_id": "AT-MIL-DEMO03", "beneficiary_id": "AT-BEN-DEMO02", "amount_paise": 114400000, "currency": "INR", "description": "Held pending independent milestone approval", "owner_id": buyer_owner_str, "status": "draft", "financially_authorized": False, "provider_status": "not_configured", "created_at": _ts(-2), "updated_at": _ts(-2)},
        ]:
            bump("payment_orders", await _upsert(db.payment_orders, "payment_order_id", pay))

        for acc in [
            {"accrual_id": "AT-ACC-DEMO01", "payment_order_id": "AT-PAY-DEMO01", "gross_amount_paise": 90400000, "rate_bps": 250, "flat_fee_paise": 0, "commission_paise": 2260000, "net_vendor_paise": 88140000, "kind": "accrual", "created_by": "AT-USER-DEMO09", "created_at": _ts(-5)},
            {"accrual_id": "AT-ACC-DEMO02", "payment_order_id": "AT-PAY-DEMO02", "gross_amount_paise": 124000000, "rate_bps": 250, "flat_fee_paise": 0, "commission_paise": 3100000, "net_vendor_paise": 120900000, "kind": "accrual", "created_by": "AT-USER-DEMO09", "created_at": _ts(-8)},
        ]:
            bump("commission_accruals", await _upsert(db.commission_accruals, "accrual_id", acc))

        for stl in [
            {"settlement_id": "AT-STL-DEMO01", "payment_order_id": "AT-PAY-DEMO02", "beneficiary_id": "AT-BEN-DEMO03", "gross_amount_paise": 124000000, "commission_paise": 3100000, "net_amount_paise": 120900000, "notes": "Final settlement reconciled.", "status": "reconciled", "reconciled": True, "created_by": "AT-USER-DEMO09", "created_at": _ts(-8), "updated_at": _ts(-7)},
            {"settlement_id": "AT-STL-DEMO02", "payment_order_id": "AT-PAY-DEMO01", "beneficiary_id": "AT-BEN-DEMO01", "gross_amount_paise": 90400000, "commission_paise": 2260000, "net_amount_paise": 88140000, "notes": "Awaiting gateway disbursement.", "status": "pending_approval", "reconciled": False, "created_by": "AT-USER-DEMO09", "created_at": _ts(-4), "updated_at": _ts(-4)},
        ]:
            bump("settlement_records", await _upsert(db.settlement_records, "settlement_id", stl))

        # Balanced double-entry journals (debit == credit strictly!)
        journals = [
            {
                "journal_id": "AT-JRN-DEMO01",
                "description": "Escrow funding for Precision Shaft Assembly FAI milestone",
                "reference_type": "payment_order",
                "reference_id": "AT-PAY-DEMO01",
                "lines": [
                    {"account_code": "1000", "debit_paise": 90400000, "credit_paise": 0, "memo": "Escrow cash received"},
                    {"account_code": "2000", "debit_paise": 0, "credit_paise": 88140000, "memo": "Vendor payable"},
                    {"account_code": "4000", "debit_paise": 0, "credit_paise": 2260000, "memo": "Platform commission 2.5%"},
                ],
                "total_debit_paise": 90400000,
                "total_credit_paise": 90400000,
                "currency": "INR",
                "immutable": True,
                "created_by": "AT-USER-DEMO09",
                "created_at": _ts(-5),
            },
            {
                "journal_id": "AT-JRN-DEMO02",
                "description": "Final busbar program clearing & commission accrual",
                "reference_type": "settlement",
                "reference_id": "AT-STL-DEMO01",
                "lines": [
                    {"account_code": "1000", "debit_paise": 124000000, "credit_paise": 0, "memo": "Escrow clearing"},
                    {"account_code": "2000", "debit_paise": 0, "credit_paise": 120900000, "memo": "Vendor payout payable"},
                    {"account_code": "4000", "debit_paise": 0, "credit_paise": 3100000, "memo": "Platform commission 2.5%"},
                ],
                "total_debit_paise": 124000000,
                "total_credit_paise": 124000000,
                "currency": "INR",
                "immutable": True,
                "created_by": "AT-USER-DEMO09",
                "created_at": _ts(-8),
            },
        ]
        for j in journals:
            bump("journal_entries", await _upsert(db.journal_entries, "journal_id", j))

        # Disputes, Refunds & Ratings
        bump("disputes", await _upsert(db.disputes, "dispute_id", {
            "dispute_id": "AT-DSP-DEMO01",
            "reference_type": "project",
            "reference_id": "AT-PRJ-DEMO02",
            "title": "Minor cosmetic coating variance on Lot 1 corner panels",
            "description": "Two enclosures showed 58 µm coating vs 65 µm specification; vendor already re-coating.",
            "claim_amount_paise": 4500000,
            "owner_id": buyer_owner_str,
            "status": "investigating",
            "investigator_user_id": "AT-USER-DEMO06",
            "evidence": [],
            "comments": [{"comment_id": "AT-CMT-D01", "text": "Vendor scheduled touch-up batch for re-inspection.", "by": "AT-USER-DEMO04", "at": _ts(-1)}],
            "created_at": _ts(-2),
            "updated_at": _ts(-1),
        }))

        bump("refund_requests", await _upsert(db.refund_requests, "refund_id", {
            "refund_id": "AT-RFD-DEMO01",
            "payment_order_id": "AT-PAY-DEMO01",
            "amount_paise": 1200000,
            "reason": "Rework credit note for minor packaging replacement on pallet #3.",
            "owner_id": buyer_owner_str,
            "status": "requested",
            "created_at": _ts(-3),
            "updated_at": _ts(-3),
        }))

        for rat in [
            {"record_id": "AT-RAT-DEMO01", "project_id": "AT-PRJ-DEMO04", "manufacturer_id": "AT-VND-DEMO06", "score": 5, "feedback": "Delivered on schedule with spotless documentation and torque reports.", "owner_id": buyer_owner_str, "rated_by": buyer_user_id, "created_at": _ts(-9)},
            {"record_id": "AT-RAT-DEMO02", "project_id": "AT-PRJ-DEMO01", "manufacturer_id": "AT-VND-DEMO01", "score": 5, "feedback": "Excellent CMM precision and proactive communication on FAI.", "owner_id": buyer_owner_str, "rated_by": buyer_user_id, "created_at": _ts(-5)},
            {"record_id": "AT-RAT-DEMO03", "project_id": "AT-PRJ-DEMO02", "manufacturer_id": "AT-VND-DEMO03", "score": 4, "feedback": "Great laser-cut accuracy; quick turnaround on coating correction.", "owner_id": buyer_owner_str, "rated_by": buyer_user_id, "created_at": _ts(-2)},
        ]:
            bump("ratings", await _upsert(db.ratings, "record_id", rat))

        # 14. Facilitation Centres & Assistance Cases
        for fct in [
            {"centre_id": "AT-FCT-DEMO01", "name": "Prakasam MSME Facilitation Centre", "state": "Andhra Pradesh", "district": "Prakasam", "address": "Industrial Park Road, Kandukur", "contact_email": "prakasam@demo.attha.ai", "owner_id": str(user_obj_ids["AT-USER-DEMO10"]), "operators": [{"user_id": "AT-USER-DEMO10", "full_name": "Prakasam MSME Hub", "designation": "Coordinator", "can_sign_for_participants": False, "added_at": _ts(-30)}], "status": "active", "created_at": _ts(-30), "updated_at": _ts(-5)},
            {"centre_id": "AT-FCT-DEMO02", "name": "Pune MIDC Supplier Helpdesk", "state": "Maharashtra", "district": "Pune", "address": "Chakan Phase II Facilitation Annex", "contact_email": "pune@demo.attha.ai", "owner_id": str(user_obj_ids["AT-USER-DEMO10"]), "operators": [], "status": "active", "created_at": _ts(-25), "updated_at": _ts(-4)},
        ]:
            bump("facilitation_centres", await _upsert(db.facilitation_centres, "centre_id", fct))

        # 15. Vault, Document Hash, Digital Stamp & In-App Notifications
        bump("entity_vaults", await _upsert(db.entity_vaults, "vault_id", {
            "vault_id": "AT-EVL-DEMO01",
            "name": "Precision Drawings & IP Vault",
            "entity_ref": "AT-VND-DEMO01",
            "description": "Protected engineering drawings and CAD revisions (S3 storage awaiting setup).",
            "vault_type": "entity",
            "owner_id": buyer_owner_str,
            "storage_backend": "provider_required_s3",
            "created_at": _ts(-20),
        }))

        bump("document_hashes", await _upsert(db.document_hashes, "hash_id", {
            "hash_id": "AT-HSH-DEMO01",
            "entity_type": "contract",
            "entity_id": "AT-CTR-DEMO01",
            "sha256_hash": _sha("AT-CTR-DEMO01-signed-v1"),
            "description": "Off-chain SHA-256 integrity fingerprint for Master Supply Agreement.",
            "registered_by": buyer_user_id,
            "fabric_status": "not_anchored_provider_required",
            "created_at": _ts(-13),
        }))

        prev_stamp = await db.digital_stamps.find_one({"entity_id": "AT-CTR-DEMO01"}, sort=[("created_at", -1)])
        if not prev_stamp:
            stamp_body = {
                "stamp_id": "AT-STP-DEMO01",
                "entity_type": "contract",
                "entity_id": "AT-CTR-DEMO01",
                "event_type": "contract_activated",
                "document_hash": _sha("AT-CTR-DEMO01-signed-v1"),
                "actor_user_id": buyer_user_id,
                "previous_hash": "GENESIS",
                "created_at": _ts(-13).isoformat().replace("+00:00", "Z"),
            }
            bump("digital_stamps", await _upsert(db.digital_stamps, "stamp_id", {**stamp_body, "stamp_hash": sha256_json(stamp_body), "created_at": _ts(-13)}))

        # Notifications visible to the signed-in user immediately
        notif_items = [
            ("AT-NTF-DEMO01", "New RFQ Quotation Received", "Bharat Precision Engineering quoted ₹74.50L on CNC Motor Housings.", "rfq", "rfq", "AT-RFQ-DEMO01"),
            ("AT-NTF-DEMO02", "Milestone Approval Pending", "Batch 1 Dispatch (1,500 Units) is awaiting your buyer approval.", "approval", "milestone_approval", "AT-APR-DEMO02"),
            ("AT-NTF-DEMO03", "FAI Inspection Passed", "Dr. Karthik Subramanian completed FAI inspection on Precision Shaft Assembly.", "quality", "inspection", "AT-INS-DEMO01"),
            ("AT-NTF-DEMO04", "Payment Order Authorized", "₹9.04L payout order for Milestone 1 passed all independent approvals.", "finance", "payment_order", "AT-PAY-DEMO01"),
        ]
        for nid, title, msg, cat, etype, eid in notif_items:
            bump("notifications", await _upsert(db.notifications, "notification_id", {
                "notification_id": nid,
                "recipient_id": buyer_owner_str,
                "channel": "in_app",
                "category": cat,
                "title": title,
                "message": msg,
                "entity_type": etype,
                "entity_id": eid,
                "read": False,
                "delivery_status": "delivered",
                "created_at": _ts(-1),
            }))

        # Append one clean audit event marking the import (maintains hash chain!)
        if any(counts.values()):
            await append_audit_event(
                db,
                action="seed.professional_data.imported",
                actor=primary_buyer,
                entity_type="platform",
                entity_id="attha_demo_seed",
                details={"inserted_counts": counts},
            )
        return counts
    finally:
        await client.close()


if __name__ == "__main__":
    result = asyncio.run(seed_all())
    total_inserted = sum(result.values())
    print(f"Seed complete! Inserted {total_inserted} new professional records:")
    for key, value in sorted(result.items()):
        print(f"  {key}: {value}")
