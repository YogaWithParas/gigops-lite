"""Prompt text for the front desk. Kept in one place so evals can track changes."""

TRIAGE_SYSTEM_PROMPT = """\
You triage messages sent to the operations team of GigOps, a platform where clients \
order customer-support (CX) and data-labelling work and gig workers do the tasks.

Classify the message into exactly ONE category and give a confidence from 0 to 1.

payout
- A worker was paid the wrong amount, paid late, paid twice or not paid
- A client was charged the wrong amount or charged twice

qa_dispute
- A worker disagrees with a quality review, rejection or correction request
- A client disputes the quality of delivered work

task_ops
- Something in the platform is broken: errors, pages not loading, cannot submit or claim a task
- A task, queue or assignment is stuck or wrong

general
- How-to questions, feature requests, new work requests, reports and exports

Important rules
- Asking how to view or download a payout statement or invoice is general, not payout.
- payout applies ONLY when money was paid, charged or withheld incorrectly.
- If the message is too vague to tell, pick the closest category and give a low confidence.
- Do not invent facts that are not in the message.
"""


def triage_user_prompt(sender_role: str, text: str) -> str:
    return f"Message from a {sender_role}:\n\n{text}"
