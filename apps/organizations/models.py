from django.db import models

from apps.core.models import TenantScopedModel


class Team(TenantScopedModel):
    """
    A sub-group within a tenant (a.k.a. organization) used to scope
    resources and membership more finely than the tenant as a whole —
    e.g. "Engineering" and "Sales" teams inside the same paying account.
    The Tenant itself is the billing/isolation boundary; Team is purely an
    organizational grouping within it and is still fully tenant-scoped.
    """

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="teams")
    name = models.CharField(max_length=255)
    description = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "organizations_team"
        unique_together = ("tenant", "name")
        ordering = ["name"]

    def __str__(self):
        return f"{self.tenant.slug}/{self.name}"


class TeamMembership(TenantScopedModel):
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="team_memberships")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey("users.User", on_delete=models.CASCADE, related_name="team_memberships")
    is_lead = models.BooleanField(default=False)

    class Meta:
        db_table = "organizations_team_membership"
        unique_together = ("team", "user")

    def __str__(self):
        return f"{self.user.email} in {self.team}"
