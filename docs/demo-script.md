# Operator walkthrough

1. Configure verified auction inputs, model credentials and SMTP in the
   [README](../README.md). Start the stack with `docker compose up --build -d --wait`.
2. Run a scouting brief. Review the stats citations and any supplied scouting
   sources, approve the shortlist and review bid ceilings.
3. At outreach approval, review the subject and body. To verify email
   delivery, enter an inbox you control on a single draft and click
   **Approve and send email**. Check both the app's SMTP acceptance receipt
   and your inbox.
4. Export the PDF or Markdown dossier. To verify checkpoint durability,
   restart the API during a separate paused run and resume from Run history.
