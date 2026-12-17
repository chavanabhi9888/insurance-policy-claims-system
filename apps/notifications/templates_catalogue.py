TEMPLATES = {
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
