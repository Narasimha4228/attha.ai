"""Core platform constants, roles, and 25-module domain catalogue."""

ALL_ROLES = (
    "buyer",
    "vendor",
    "manufacturer",
    "facilitation_centre",
    "engineering_consultant",
    "quality_inspector",
    "project_management_consultant",
    "financial_consultant",
    "consultant",
    "administrator",
    "finance_officer",
    "finance_partner",
    "auditor",
    "security_officer",
)

PUBLIC_REGISTRATION_ROLES = (
    "buyer",
    "vendor",
    "manufacturer",
    "facilitation_centre",
    "engineering_consultant",
    "quality_inspector",
    "project_management_consultant",
    "financial_consultant",
    "consultant",
    "finance_partner",
)

PRIVILEGED_ROLES = frozenset({"administrator", "finance_officer", "auditor", "security_officer"})
VENDOR_ROLES = ("vendor", "manufacturer")
CONSULTANT_ROLES = (
    "consultant",
    "engineering_consultant",
    "quality_inspector",
    "project_management_consultant",
    "financial_consultant",
)
ADMIN_ROLES = ("administrator",)
FINANCE_ROLES = ("finance_officer", "finance_partner", "administrator")
INSPECTOR_ROLES = ("quality_inspector", "engineering_consultant", "consultant", "administrator")
APPROVER_ROLES = (
    "buyer",
    "vendor",
    "manufacturer",
    "quality_inspector",
    "engineering_consultant",
    "project_management_consultant",
    "financial_consultant",
    "consultant",
    "finance_officer",
    "administrator",
)

PLATFORM_DOMAINS = [
    {"id": "identity", "number": "01", "name": "Identity & Authentication", "phase": "Foundation", "basePath": "/api/v1/auth", "state": "implemented"},
    {"id": "users", "number": "02", "name": "User & Role Management", "phase": "Foundation", "basePath": "/api/v1/users", "state": "implemented"},
    {"id": "registry", "number": "03", "name": "Manufacturer Registry", "phase": "Foundation", "basePath": "/api/v1/vendors", "state": "implemented"},
    {"id": "classification", "number": "04", "name": "Industry Classification", "phase": "Foundation", "basePath": "/api/v1/classifications", "state": "implemented"},
    {"id": "indents", "number": "05a", "name": "Principal Indent Management", "phase": "Marketplace", "basePath": "/api/v1/indents", "state": "implemented"},
    {"id": "requirements", "number": "05", "name": "Requirements Management", "phase": "Marketplace", "basePath": "/api/v1/requirements", "state": "implemented"},
    {"id": "matchmaking", "number": "06", "name": "AI Matchmaking", "phase": "Marketplace", "basePath": "/api/v1/matching", "state": "implemented"},
    {"id": "rfq", "number": "07", "name": "RFQ Management", "phase": "Marketplace", "basePath": "/api/v1/rfqs", "state": "implemented"},
    {"id": "auction", "number": "08", "name": "Reverse Auction", "phase": "Procurement", "basePath": "/api/v1/auctions", "state": "implemented"},
    {"id": "selection", "number": "09", "name": "Vendor Evaluation & Selection", "phase": "Procurement", "basePath": "/api/v1/evaluations", "state": "implemented"},
    {"id": "contracts", "number": "10", "name": "Contracts & Purchase Orders", "phase": "Procurement", "basePath": "/api/v1/contracts", "state": "implemented"},
    {"id": "projects", "number": "11", "name": "Project Management", "phase": "Execution", "basePath": "/api/v1/projects", "state": "implemented"},
    {"id": "milestones", "number": "12", "name": "Milestone Management", "phase": "Execution", "basePath": "/api/v1/milestones", "state": "implemented"},
    {"id": "approvals", "number": "13", "name": "Approval Management", "phase": "Execution", "basePath": "/api/v1/milestone-approvals", "state": "implemented"},
    {"id": "quality", "number": "14", "name": "Quality & Inspection", "phase": "Execution", "basePath": "/api/v1/quality", "state": "implemented"},
    {"id": "consultants", "number": "15", "name": "Consultant Management", "phase": "Execution", "basePath": "/api/v1/consultants", "state": "implemented"},
    {"id": "vault", "number": "16", "name": "Document & Knowledge Vault / KMS", "phase": "Execution", "basePath": "/api/v1/vaults", "state": "provider-required"},
    {"id": "payments", "number": "17", "name": "UPI & Payment Gateway", "phase": "Finance", "basePath": "/api/v1/payments", "state": "provider-required"},
    {"id": "commission", "number": "18", "name": "Commission & Revenue", "phase": "Finance", "basePath": "/api/v1/commissions", "state": "implemented"},
    {"id": "settlement", "number": "19", "name": "Settlement & Ledger", "phase": "Finance", "basePath": "/api/v1/ledger", "state": "implemented"},
    {"id": "disputes", "number": "20", "name": "Refunds & Disputes", "phase": "Finance", "basePath": "/api/v1/refunds", "state": "implemented"},
    {"id": "signatures", "number": "21", "name": "Digital Signature & Stamping", "phase": "Enterprise", "basePath": "/api/v1/digital-identity", "state": "provider-required"},
    {"id": "notifications", "number": "22", "name": "Notifications", "phase": "Enterprise", "basePath": "/api/v1/notifications", "state": "implemented"},
    {"id": "analytics", "number": "23", "name": "Analytics & Performance", "phase": "Enterprise", "basePath": "/api/v1/analytics", "state": "implemented"},
    {"id": "audit", "number": "24", "name": "Security & Audit", "phase": "Foundation", "basePath": "/api/v1/security", "state": "implemented"},
    {"id": "admin", "number": "25", "name": "Administration, Centres & Integrations", "phase": "Enterprise", "basePath": "/api/v1/admin", "state": "implemented"},
    {"id": "facilitation", "number": "22b", "name": "Facilitation Centres", "phase": "Enterprise", "basePath": "/api/v1/facilitation-centres", "state": "implemented"},
    {"id": "integrations", "number": "23b", "name": "External Integrations", "phase": "Enterprise", "basePath": "/api/v1/integrations", "state": "provider-required"},
    {"id": "ai", "number": "24b", "name": "AI & Amazon Bedrock", "phase": "Enterprise", "basePath": "/api/v1/ai", "state": "provider-required"},
    {"id": "blockchain", "number": "25b", "name": "Blockchain (Hyperledger Fabric)", "phase": "Enterprise", "basePath": "/api/v1/blockchain", "state": "provider-required"},
]

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "buyer": ["requirements:*", "rfqs:*", "matching:*", "auctions:manage", "evaluations:*", "contracts:manage", "orders:manage", "projects:*", "milestones:read", "milestone_approvals:decide", "payments:order", "disputes:open", "notifications:read"],
    "vendor": ["vendors:self", "rfqs:respond", "auctions:bid", "orders:confirm", "projects:participate", "milestones:submit", "quality:respond", "vaults:access", "notifications:read"],
    "manufacturer": ["vendors:self", "rfqs:respond", "auctions:bid", "orders:confirm", "projects:participate", "milestones:submit", "quality:respond", "vaults:access", "notifications:read"],
    "facilitation_centre": ["facilitation:*", "vendors:assist", "requirements:assist", "rfqs:assist", "notifications:read"],
    "engineering_consultant": ["consultants:self", "consultant_assignments:respond", "quality:inspect", "milestone_approvals:decide", "notifications:read"],
    "quality_inspector": ["consultants:self", "quality:*", "milestone_approvals:decide", "notifications:read"],
    "project_management_consultant": ["consultants:self", "projects:participate", "milestones:review", "milestone_approvals:decide", "notifications:read"],
    "financial_consultant": ["consultants:self", "evaluations:financial", "commissions:read", "notifications:read"],
    "consultant": ["consultants:self", "consultant_assignments:respond", "quality:inspect", "milestone_approvals:decide", "notifications:read"],
    "finance_officer": ["payments:*", "beneficiaries:*", "commissions:*", "settlements:*", "ledger:*", "refunds:*", "analytics:financial", "notifications:read"],
    "finance_partner": ["payments:read", "beneficiaries:read", "commissions:read", "settlements:read", "ledger:read", "notifications:read"],
    "auditor": ["security:audit_read", "analytics:read", "ledger:read", "contracts:read", "auctions:audit", "notifications:read"],
    "security_officer": ["security:*", "admin:health", "users:read", "notifications:read"],
    "administrator": ["*"],
}

DEFAULT_CLASSIFICATIONS: dict[str, list[dict[str, str]]] = {
    "sectors": [
        {"code": "SEC-AUTO", "name": "Automotive & Mobility", "description": "OEM, Tier-1 and Tier-2 automotive supply chain"},
        {"code": "SEC-ENG", "name": "Heavy & Precision Engineering", "description": "Industrial machinery, tooling and precision parts"},
        {"code": "SEC-ENER", "name": "Energy & Power", "description": "Power generation, transmission and renewables"},
        {"code": "SEC-RAIL", "name": "Railways & Infrastructure", "description": "Rolling stock, structural steel and rail systems"},
        {"code": "SEC-AERO", "name": "Aerospace & Defence", "description": "High-tolerance flight and defence hardware"},
        {"code": "SEC-ELEC", "name": "Electrical & Electronics", "description": "Enclosures, switchgear, PCB assemblies and wiring"},
    ],
    "industries": [
        {"code": "IND-AUTO", "name": "Automobile", "sector": "Automotive & Mobility"},
        {"code": "IND-PUMP", "name": "Pumps, Valves & Hydraulics", "sector": "Heavy & Precision Engineering"},
        {"code": "IND-FAB", "name": "Industrial Fabrication", "sector": "Heavy & Precision Engineering"},
        {"code": "IND-SOLAR", "name": "Solar & Wind Equipment", "sector": "Energy & Power"},
        {"code": "IND-RAIL", "name": "Railway Components", "sector": "Railways & Infrastructure"},
        {"code": "IND-MED", "name": "Medical & Scientific Devices", "sector": "Electrical & Electronics"},
    ],
    "processes": [
        {"code": "PRC-CNC", "name": "CNC Machining", "category": "Subtractive"},
        {"code": "PRC-TURN", "name": "CNC Turning", "category": "Subtractive"},
        {"code": "PRC-MILL", "name": "5-Axis Milling", "category": "Subtractive"},
        {"code": "PRC-LASER", "name": "Laser Cutting", "category": "Sheet Metal"},
        {"code": "PRC-WELD", "name": "MIG/TIG Welding", "category": "Fabrication"},
        {"code": "PRC-CAST", "name": "Sand & Die Casting", "category": "Forming"},
        {"code": "PRC-FORGE", "name": "Forging", "category": "Forming"},
        {"code": "PRC-INJ", "name": "Injection Moulding", "category": "Polymers"},
        {"code": "PRC-HEAT", "name": "Heat Treatment & Surface Finishing", "category": "Finishing"},
        {"code": "PRC-ASSY", "name": "Electromechanical Assembly", "category": "Assembly"},
    ],
    "materials": [
        {"code": "MAT-MS", "name": "Mild Steel / Carbon Steel", "grade": "IS 2062 / EN8"},
        {"code": "MAT-SS304", "name": "Stainless Steel 304/316", "grade": "ASTM A240"},
        {"code": "MAT-AL6061", "name": "Aluminium 6061/7075", "grade": "AMS / IS"},
        {"code": "MAT-CI", "name": "Cast Iron / SG Iron", "grade": "FG260 / SG400"},
        {"code": "MAT-CU", "name": "Copper & Brass Alloys", "grade": "C110 / C360"},
        {"code": "MAT-ENGPL", "name": "Engineering Polymers (ABS/PA66/PEEK)", "grade": "Industrial"},
    ],
    "products": [
        {"code": "PRD-HSG", "name": "Motor & Pump Housings", "sector": "Heavy & Precision Engineering"},
        {"code": "PRD-SHFT", "name": "Precision Shafts & Gears", "sector": "Automotive & Mobility"},
        {"code": "PRD-BRK", "name": "Sheet Metal Brackets & Enclosures", "sector": "Electrical & Electronics"},
        {"code": "PRD-STR", "name": "Structural Assemblies & Frames", "sector": "Railways & Infrastructure"},
        {"code": "PRD-TOOL", "name": "Jigs, Fixtures & Press Tools", "sector": "Heavy & Precision Engineering"},
    ],
    "machinery": [
        {"code": "MCH-VMC", "name": "Vertical Machining Centre (VMC)", "category": "Machining"},
        {"code": "MCH-HMC", "name": "Horizontal Machining Centre (HMC)", "category": "Machining"},
        {"code": "MCH-LATHE", "name": "CNC Turning Centre / Lathe", "category": "Machining"},
        {"code": "MCH-LASER", "name": "Fiber Laser Cutting Machine", "category": "Sheet Metal"},
        {"code": "MCH-PRESS", "name": "Hydraulic / Mechanical Press Brake", "category": "Sheet Metal"},
        {"code": "MCH-CMM", "name": "Coordinate Measuring Machine (CMM)", "category": "Inspection"},
    ],
    "skills": [
        {"code": "SKL-CAM", "name": "CAD/CAM Programming", "domain": "Engineering"},
        {"code": "SKL-WELD", "name": "Certified Welding (AWS / ASME)", "domain": "Fabrication"},
        {"code": "SKL-NDT", "name": "NDT Inspection (UT / MPI / DPT / RT)", "domain": "Quality"},
        {"code": "SKL-GDT", "name": "GD&T & Metrology", "domain": "Quality"},
        {"code": "SKL-LEAN", "name": "Lean Manufacturing & Six Sigma", "domain": "Operations"},
    ],
    "certifications": [
        {"code": "CRT-ISO9001", "name": "ISO 9001:2015", "body": "ISO"},
        {"code": "CRT-IATF", "name": "IATF 16949", "body": "IATF"},
        {"code": "CRT-ISO14001", "name": "ISO 14001:2015", "body": "ISO"},
        {"code": "CRT-AS9100", "name": "AS9100D", "body": "IAQG"},
        {"code": "CRT-ISO45001", "name": "ISO 45001", "body": "ISO"},
        {"code": "CRT-NABL", "name": "NABL Accredited Lab", "body": "QCI / NABL"},
    ],
}

DEFAULT_LEDGER_ACCOUNTS = [
    {"account_code": "1000", "name": "Escrow & Clearing Cash", "account_type": "asset"},
    {"account_code": "1100", "name": "Accounts Receivable — Buyers", "account_type": "asset"},
    {"account_code": "2000", "name": "Accounts Payable — Vendors", "account_type": "liability"},
    {"account_code": "2100", "name": "Accounts Payable — Consultants", "account_type": "liability"},
    {"account_code": "2200", "name": "Tax / GST Payable", "account_type": "liability"},
    {"account_code": "2300", "name": "Refunds Payable", "account_type": "liability"},
    {"account_code": "4000", "name": "Platform Commission Revenue", "account_type": "revenue"},
    {"account_code": "5000", "name": "Payment Gateway Charges", "account_type": "expense"},
]
