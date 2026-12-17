from django.core.files.base import ContentFile
from django.template.loader import render_to_string

from .models import PolicyVersion


def _no_external_fetch(url, *args, **kwargs):
    """The schedule is self contained; refusing fetches closes SSRF and local file reads."""
    raise ValueError(f"External resources are disabled: {url}")


def render_pdf(html: str) -> bytes:
    from weasyprint import HTML  # heavy native import, only needed in workers

    return HTML(string=html, url_fetcher=_no_external_fetch).write_pdf()


def build_schedule(version: PolicyVersion) -> None:
    policy = version.policy
    html = render_to_string(
        "policies/schedule.html",
        {
            "policy": policy,
            "version": version,
            "lines": version.breakdown["lines"],
            "tax": version.breakdown["tax_amount"],
        },
    )
    name = f"{policy.number}-v{version.version}.pdf"
    version.document.save(name, ContentFile(render_pdf(html)), save=False)
    version.save(update_fields=["document", "updated_at"])
