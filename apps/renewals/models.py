from django.db import models


class RenewalNotice(models.Model):
    """One row per reminder sent; the unique constraint makes the beat task idempotent."""

    policy = models.ForeignKey("policies.Policy", on_delete=models.CASCADE, related_name="renewal_notices")
    days_before = models.PositiveSmallIntegerField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sent_at"]
        constraints = [models.UniqueConstraint(fields=["policy", "days_before"], name="renewal_notice_once")]

    def __str__(self):
        return f"{self.policy_id}@{self.days_before}"
