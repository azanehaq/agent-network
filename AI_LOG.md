# AI log

Only real events. AI tools used:
- **Claude Code:** plan, code, tests and documents.
- **Claude chat:** project advice, wrote most of the prompts I gave Claude Code, and reviewed the plan
  and results.
- **Gemini** is used inside the app, for the Writer.

## Planning
- **AI did:** read the brief, proposed the file structure, reputation formula and message flow.
- **Claude chat suggested** the Guarantor System (zamanat), and I chose it.
- **AI got wrong:** the first plan's ranking meant a newcomer (30) could never outrank a founder (80)
  with equal skill, so discovery would never have picked the newcomer in the demos that need it.
- **Claude chat suggested** the 6 plan changes below, including spotting
  the mistake above. I reviewed and approved them; they were not my own ideas.
  1. A capacity rule: a busy agent is filtered out, so discovery picks the newcomer by itself. The
     demos print this setup openly.
  2. bad_work says how the bad agent got its guarantor and shows the guarantor's score.
  3. fake_reviews also runs with fake accounts that did get a guarantor.
  4. A newcomer becomes "proven" after 3 verified good tasks, and vouching uses the usable score.
  5. A replayed message brings no penalty to the original signer.
  6. The re-registration weakness must be documented.

## Phase A: identity, profiles, discovery, teamwork
- **AI did:** wrote the code, the made-up sales data and the tests.
- **AI got wrong:** it typed a wrong expected revenue (107,890) into a test. The test failed. The
  regions add up to 110,960, a separate awk calculation agreed, and the test was corrected.
- **AI got wrong:** its first version did not guard against `NaN` or a non-text `source_task`
  in messages. It found this while reviewing its own code, then added checks and a test.

## Phase B: trust, Guarantor System, attacks
- **AI did:** wrote the scoring, vouching, the guarantor demo, the three attacks and the tests.
- **AI got wrong:** in its Phase A demo only one agent had each skill, so discovery never compared
  anyone. The Phase B instructions asked for a second honest candidate; `generalist` was added.
- **AI got wrong:** the first fake_reviews verdict text said a high score alone lets an agent
  vouch. It does not, a proven record is also needed. AI noticed this and corrected the text.
- **AI got wrong:** the first impersonation script would have crashed, not reported GOT THROUGH, if
  the forgery had worked. A test that switches signature checks off exposed this; it was fixed.
- **AI decided:** only normal-risk work for a founder or proven agent counts towards "proven".
  Otherwise low-risk tasks or friendly accounts could skip the need for a guarantor.
- **Reported as is:** fake_reviews with a fooled guarantor is PARTIAL. The attack was not weakened.

## Phase C: trust fixes, dashboard, Gemini, documents
- **The Phase C instructions asked for** two trust fixes: no more rewards after 5 per pair, and loss
  of trusted standing below 35. AI wrote them and re-ran every attack. Results did not change:
  fake_reviews with a guarantor is still PARTIAL (30 -> 37.31), but extra rounds now earn nothing.
- **AI did:** wrote the dashboard, the `--slow` option, the two-terminal stop test, the Gemini
  option, the README and PROPOSAL.docx. It clicked the dashboard buttons in a real browser.
- **AI got wrong:** the first dashboard never showed "No report yet", could show an old check result,
  and showed the Writer's mode only after a report existed. It found and fixed these in that review.
- **AI checked the current Gemini docs** instead of relying on memory. They now use the Interactions
  API and say newer models ignore `temperature`, so the code does not set it.
- **Real Gemini runs** (`gemini-3.5-flash-lite`): several real runs of the normal demo passed the
  verifier.
- **Setup mistake:** my `.env` was missing the `LLM_MODE` line, so the first runs silently used mock
  mode. The demo printed "mock LLM" as its mode, but gave no warning about the missing line.

## Browser controls
- **I asked for** run buttons, a result panel, a network map and hiding the token from the address bar.
- **AI did:** built them on the same functions as the terminal commands, and tested all five buttons,
  a second click, and Stop during a run, both with tests and in a real browser.
- **AI got wrong:** while comparing outputs it ran the normal demo without forcing mock mode. My `.env`
  was set to real, so this made one unplanned Gemini call. It passed the verifier.
  AI used mock mode for all later checks.
- **AI got wrong:** it then wrote an exact number of real runs in the documents. The number was wrong,
  because I had also run `demo --slow` in real mode. I had it replaced with "several".
- **AI noticed:** an attack interrupted by a human Stop could have been given a false verdict, for
  example GOT THROUGH. Such a run now ends without a verdict.
- **AI got wrong:** the first map drew a guarantor link behind the coordinator, as if it were linked,
  and the new result panel first dropped reports from terminal demos. Both were fixed.
