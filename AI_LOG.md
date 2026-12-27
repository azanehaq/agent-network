# AI log

Only real events. AI tool used: Claude Code.

## Planning
- **AI did:** read the brief, proposed the file structure, reputation formula and message flow.
- **AI suggested** the Guarantor System (zamanat) idea. It was not my own idea.
- **AI got wrong:** its plan relied on a newcomer overclaiming skills to win a task from a
  founder. With equal skills a newcomer (30) can never outrank a founder (80).
- **I changed:** added a capacity rule, so a busy agent is filtered out and discovery picks the
  newcomer by itself. The demos must print this setup openly.
- **I changed:** the bad_work attack must say how the bad agent got its guarantor and show the
  guarantor's score. The fake_reviews attack must also run with fake accounts that have one.
- **I changed:** a newcomer becomes "proven" after 3 verified good tasks.
- **I asked for** the re-registration weakness to be documented.

## Phase A: identity, profiles, discovery, teamwork
- **AI did:** wrote the code, the made-up sales data and the tests.
- **AI got wrong:** it typed a wrong expected revenue (107,890) into a test. The test failed. The
  regions add up to 110,960, a separate awk calculation agreed, and the test was corrected.
- **AI got wrong:** its first version did not guard against `NaN` or a non-text `source_task`
  in messages. It found this while reviewing its own code, then added checks and a test.
