# Five-minute demo

1. Start the stack with `docker compose up --build -d --wait`. Open
   [the war room](http://localhost:5173).
2. Leave CSK selected and run the pre-filled Indian death-overs seamer brief.
   Watch the activity feed, open a phase statistic and inspect a synthetic scouting source.
3. Approve the shortlist. At the bid gate, click **Simulate top target sale**.
   The feed records the sale, the purse and squad update, and the replay panel
   shows the new ranks and ceilings. The revised bid plan requires fresh approval.
4. While paused, run `docker compose restart api`. Wait for
   `curl --fail http://localhost:8000/health` to succeed. Refresh the browser,
   keeping the run ID in its URL, then approve the bid ceilings.
5. Review and approve the drafts to generate mock outreach receipts. Export
   the board and player dossiers using **Export PDF** or **Export Markdown**.
   Reopen the run from **Run history**.
