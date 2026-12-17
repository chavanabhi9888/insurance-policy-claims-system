TEMPLATES = {
    "commission_paid": (
        "Commission paid for {period}",
        "Dear {name}, INR {amount} has been paid towards your commission for {period}.",
    ),
    "endorsement_applied": (
        "Endorsement {number} applied to policy {policy}",
        "Dear {name}, endorsement {number} on policy {policy} is effective from {effective}.",
    ),
    "renewal_reminder": (
        "Policy {number} expires in {days} day(s)",
        "Dear {name}, policy {number} expires on {end}. Renew before then to stay covered.",
    ),
    "policy_lapsed": (
        "Policy {number} has lapsed",
        "Dear {name}, policy {number} has lapsed and any accrued no-claim benefit is lost.",
    ),
    "claim_status": (
        "Claim {number}: {status}",
        "Dear {name}, your claim {number} is now: {status}.",
    ),
    "claim_sla_breach": (
        "SLA breach on claim {number}",
        "Claim {number} has breached its SLA in status {status}.",
    ),
    "policy_issued": (
        "Your policy {number} is issued",
        "Dear {name}, policy {number} is active from {start} to {end}. Premium paid: INR {total}.",
    ),
    "refund_initiated": (
        "Refund of INR {amount} initiated",
        "Dear {name}, a refund of INR {amount} has been initiated. Reason: {reason}.",
    ),
}
