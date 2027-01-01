"""Role definitions and default permissions."""

ROLE_LABELS = {
    "admin":         "مدير عام",
    "manager":       "مشرف",
    "cashier":       "كاشير",
    "storekeeper":   "أمين مخازن",
    "accountant":    "محاسب",
    "doctor":        "طبيب",
    "nurse":         "ممرض/ممرضة",
    "receptionist":  "موظف استقبال",
    "lab_tech":      "فني مختبر",
    "pharmacist":    "صيدلي",
    "waiter":        "ويتر",
    "kitchen":       "المطبخ",
}

# The same roles in English (E1-06b): the top bar and Users › Roles in English mode.
ROLE_LABELS_EN = {
    "admin":         "General manager",
    "manager":       "Supervisor",
    "cashier":       "Cashier",
    "storekeeper":   "Storekeeper",
    "accountant":    "Accountant",
    "doctor":        "Doctor",
    "nurse":         "Nurse",
    "receptionist":  "Receptionist",
    "lab_tech":      "Lab technician",
    "pharmacist":    "Pharmacist",
    "waiter":        "Waiter",
    "kitchen":       "Kitchen",
}

# The general manager's role in somebody without «كل الفروع»: (Arabic, English).
BRANCH_MANAGER = ("مدير فرع", "Branch manager")

# What each does, in a sentence for whoever gives it.
ROLE_ABOUT = {
    "admin":         ("كل حاجة، ومنها الموظفين والإعدادات.", "Everything, including staff and settings."),
    "manager":       ("يبيع ويلغي فواتير، ويشوف الأرباح، ويغيّر الإعدادات. الموظفين لأ.",
                      "Sells, cancels invoices, sees profit, changes settings. Not staff."),
    "cashier":       ("يبيع ويفتح ورديته ويرجّع منها. الإلغاء وتغيير السعر لأ.",
                      "Sells, opens a shift, refunds from it. No cancelling or price changes."),
    "storekeeper":   ("الأصناف والجرد والتحويلات والمشتريات.", "Items, counts, transfers and purchases."),
    "accountant":    ("الخزن والمشتريات والمرتبات وتقارير الأرباح.", "Safes, purchases, payroll and profit reports."),
    "doctor":        ("يكشف ويكتب روشتات ويطلب تحاليل.", "Examines, prescribes and orders tests."),
    "nurse":         ("الدور والمتابعة وبيانات المرضى.", "The queue, the ward and patients' details."),
    "receptionist":  ("يستقبل الناس ويسجّل اللي جايين فيه ويتابعه معاهم. تحديد السعر لأ.",
                      "Welcomes people, takes in what they came for and follows it with them. No pricing."),
    "lab_tech":      ("التحاليل ونتايجها.", "Tests and their results."),
    "pharmacist":    ("يصرف الأدوية ويبيع، ويشوف المخزون.", "Dispenses medicine, sells and sees the stock."),
    "waiter":        ("ياخد الطلبات من الترابيزات والتيك أواي ويبعتها للمطبخ. إلغاء اللي اتبعت لأ.",
                      "Takes orders at the tables and for takeaway, and sends them. No cancelling once sent."),
    "kitchen":       ("شاشة المطبخ: اللي مطلوب، واللي جهز، واللي خلص.", "The kitchen's screen: what is wanted, what is ready, what ran out."),
}


def brought(manifest: dict) -> list[str]:
    """The codes of the roles a module brings (`brings_roles`)."""
    return [r["code"] if isinstance(r, dict) else r for r in manifest.get("brings_roles", [])]


def _add_module_roles() -> None:
    """The roles modules make themselves: a whole role in `brings_roles`, where a code is one of those above."""
    from app.framework.loader import manifest_index

    for manifest in manifest_index().values():
        for role in manifest.get("brings_roles", []):
            if isinstance(role, dict):
                code = role["code"]
                ROLE_LABELS[code], ROLE_LABELS_EN[code] = role["name"], role["name_en"]
                ROLE_ABOUT[code] = (role["about"], role["about_en"])
                ROLE_DEFAULT_PERMISSIONS[code] = role["permissions"]


def role_name_en(role) -> str | None:
    """A role's English name, or None when it has none (screens then show its Arabic name). A
    standard role's is the platform's. A workspace role's is the one stored with it, unless that is
    only its Arabic name or its code again, as roles made before E1-06b stored."""
    standard = role.get("standard", role.get("tenant_id") is None)
    if standard and role["code"] in ROLE_LABELS_EN:
        return ROLE_LABELS_EN[role["code"]]
    stored = (role.get("name_en") or "").strip()
    return stored if stored and stored not in (role["code"], (role.get("name") or "").strip()) else None

# Default permissions per role (used when creating new users)
ROLE_DEFAULT_PERMISSIONS = {
    "admin": [
        "pos", "sales", "quotations", "inventory", "operations",
        "customers", "reports", "archive", "payroll", "users",
        "settings", "admin", "audit", "shifts", "finance", "clinic", "clinic:view", "clinic:manage",
        "clinic:doctor", "clinic:nurse", "clinic:dispense", "clinic:lab", "clinic:billing",
    ],
    "manager": [
        "pos", "sales", "quotations", "inventory", "inventory:opening", "inventory:count", "inventory:approve_count", "operations", "purchases",
        "customers", "reports", "reports:finance", "archive", "audit", "shifts", "finance", "settings", "attendance", "payroll",
        "payroll:approve", "payroll:pay", "accounting:view",
        "sales:cancel", "sales:return", "sales:override_price", "sales:negative_stock",
        "operations:cancel", "operations:approve",
        "clinic", "clinic:view", "clinic:manage", "clinic:billing", "clinic:all_patients", "clinic:privacy",
        "repairs:view", "repairs:manage", "repairs:price",
    ],
    "cashier": [
        # Returns at the counter, refunded from the cashier's own open shift; cancelling a sale,
        # other prices and selling below stock are the manager's (SAL-1, SAL-7).
        "pos", "sales", "quotations", "customers", "shifts", "sales:return", "operations:receive",
    ],
    "storekeeper": [
        "inventory", "inventory:count", "operations", "purchases", "archive",
    ],
    "accountant": [
        "reports", "reports:finance", "finance", "archive", "customers", "inventory", "purchases", "attendance", "payroll",
        "payroll:pay",
        "accounting:view", "accounting:journal", "accounting:close", "accounting:settings",
        "clinic:billing",
    ],
    "doctor": [
        "clinic:view", "clinic:doctor",
        "patients", "reports",
    ],
    "nurse": [
        "clinic:view", "clinic:nurse",
        "patients",
    ],
    "receptionist": [
        "clinic:view", "clinic:manage", "clinic:billing",
        "patients", "customers",
        "repairs:view", "repairs:manage",  # the desk that takes the device in
        "shifts:own",  # and the money, which goes into a shift of his
    ],
    "lab_tech": [
        "clinic:view", "clinic:lab",
    ],
    "pharmacist": [
        "clinic:view", "clinic:dispense",
        "inventory", "pos",
    ],
}




# What a role name used to grant on its own, besides the list above (before ADR-006 phase 3 the
# clinic and the shift/branch checks looked at role names). Standard roles now hold these as
# permissions, so access stays the same while "permissions decide".
# The clinical roles hold only their own clinic permissions (#131): the umbrella "clinic" (every
# clinic action) stays with admin and manager. doctor: examine, prescribe, order tests (and book
# follow-ups); nurse: ward and queue; receptionist: front desk and billing; lab_tech: results;
# pharmacist: dispensing.
ROLE_IMPLIED_PERMISSIONS = {
    "manager": ["clinic", "supervise"],
    "doctor": ["clinic:view", "clinic:doctor"],
    "nurse": ["clinic:view", "clinic:nurse"],
    "receptionist": ["clinic:view", "clinic:manage", "clinic:billing"],
    "lab_tech": ["clinic:view", "clinic:lab"],
    "pharmacist": ["clinic:view", "clinic:dispense"],
    "accountant": ["clinic:view", "clinic:billing"],
}
FULL_ACCESS_ROLES = ("admin", "owner", "superadmin")  # held everything through a role-name bypass

# Website permissions by area (ERP-GAPS G6): the one `site.manage` was split in five, and whoever
# held it holds all five (migration v159_site_permissions does the same to stored roles).
SITE_AREAS = ("site.design", "site.orders", "site.customers", "site.messages", "site.settings")
SPLIT_PERMISSIONS = {"site.manage": SITE_AREAS}


def standard_permissions(role: str) -> list[str]:
    """A standard role's permissions: the lists above and what modules give it (`roles` of a declared
    permission). admin: every declared permission (no "*")."""
    from app.platform.permissions.access import all_permissions, declared_permissions

    if role in FULL_ACCESS_ROLES:
        return all_permissions()
    from_modules = {p["id"] for p in declared_permissions() if role in p.get("roles", ())}
    return sorted(set(ROLE_DEFAULT_PERMISSIONS.get(role, [])) | set(ROLE_IMPLIED_PERMISSIONS.get(role, [])) | from_modules)


_add_module_roles()
