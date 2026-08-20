"""
Static catalogue of permission codenames and the default role -> permission
mapping. Kept as plain Python (not a fixture) so it's trivially diffable in
code review and importable from migrations, services, and tests alike.
"""

PERMISSIONS = {
    "members.invite": "Invite new members to the tenant",
    "members.remove": "Remove members from the tenant",
    "members.manage_roles": "Change another member's role",
    "teams.manage": "Create, rename, and delete teams",
    "billing.view": "View subscription and invoices",
    "billing.manage": "Change subscription plan and payment details",
    "apikeys.manage": "Create and revoke API keys",
    "audit.view": "View the tenant audit log",
    "tenant.manage_settings": "Edit tenant-level settings",
}

OWNER = "owner"
ADMIN = "admin"
MEMBER = "member"
READ_ONLY = "read_only"

DEFAULT_ROLES = {
    OWNER: {
        "name": "Owner",
        "permissions": list(PERMISSIONS.keys()),
    },
    ADMIN: {
        "name": "Admin",
        "permissions": [
            "members.invite",
            "members.remove",
            "members.manage_roles",
            "teams.manage",
            "billing.view",
            "apikeys.manage",
            "audit.view",
            "tenant.manage_settings",
        ],
    },
    MEMBER: {
        "name": "Member",
        "permissions": ["billing.view"],
    },
    READ_ONLY: {
        "name": "Read Only",
        "permissions": [],
    },
}
