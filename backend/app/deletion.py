"""Auto-drafted data deletion requests. Templates only - not legal advice."""
from datetime import date

LAWS = {
    "in": {"name": "India - Digital Personal Data Protection Act, 2023",
           "cite": "Section 12 of the Digital Personal Data Protection Act, 2023 (right to correction and erasure of personal data)"},
}


def draft(company: str, identity_value: str, jurisdiction: str = "in",
          context: str = "", full_name: str = "") -> dict:
    law = LAWS["in"]
    who = full_name.strip() or "[Your full name]"
    basis = (f"I am making this request under {law['cite']}." if law["cite"]
             else "I am asking you to do this as a matter of good data-protection practice.")
    ctx = f"\n\nContext: {context.strip()}" if context.strip() else ""
    body = f"""Subject: Request to delete my personal data

To the Data Protection / Privacy team at {company},

I am writing to ask you to delete all personal data you hold about me. You can identify my records using: {identity_value}.{ctx}

{basis}

Please:
1. Delete all personal data you hold about me, including data shared with partners or processors.
2. Stop any sale, sharing or further processing of my data.
3. Confirm in writing once this is done, or tell me the specific legal reason if any data must be kept.

If you need to verify my identity, please tell me the minimum information you need.

Thank you,
{who}
{date.today().strftime('%d %B %Y')}"""
    return {"company": company, "law": law["name"], "text": body,
            "disclaimer": "This is a template, not legal advice. Check the company's privacy page for their official request form or email."}
