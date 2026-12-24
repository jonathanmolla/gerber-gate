# How we improve PCB Verify from here

Written December 23, 2026. "Training" means: run the app on boards with known faults, find out why it missed one, fix that, and run it again. No AI model is trained yet.

## What I read

- Databricks, Generative AI Fundamentals: only the public course page. The lessons need a sign-up form with a name, work email and phone number.
- [Databricks agent docs](https://learn.microsoft.com/en-us/azure/databricks/agents/concepts/): the evaluate-and-iterate step.
- Anthropic: [evals for agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents), [multi-agent systems](https://www.anthropic.com/engineering/multi-agent-research-system), [long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), [course list](https://github.com/anthropics/courses).
- OpenAI: [evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices), [receipt inspection example](https://developers.openai.com/cookbook/examples/partners/eval_driven_system_design/receipt_inspection) (the last part only as a summary).

They are written for AI models. PCB Verify is a rule-based checker, so only the testing advice carries over. It gives the same answer every time, so repeated trials are not needed.

## The loop

1. Score the app.
2. Take the worst miss and find the stage that failed.
3. Fix that one thing, test first.
4. Score again. Keep the fix only if it catches more and adds no false alarm.
5. Move every case it now catches into the must-stay-caught set.

A practice scoring run of 21 boards took about a minute, so scoring after every change is cheap.

## Quality rules

| Rule | Where it comes from |
|---|---|
| 20 to 50 cases are enough to start. We have 15 and expect about 36, so no more board searching before the first score. | Anthropic |
| Always score harmless changes and untouched boards too, or the app learns to raise alarms on everything. | Anthropic |
| A case nothing can pass is probably a broken case. Check the case before blaming the app (the 3 motor driver cases were ours). | Anthropic |
| Read each miss by hand before trusting the total. | Anthropic |
| Record the stage of each miss: read the board, recognise the supply, connect the copper, work out the heat, report the right place. | OpenAI |
| Weigh a missed fault and a false alarm separately. Proposed: one missed harmful fault counts as 10 false alarms. The owner decides. | OpenAI for the idea, the 10 is ours |
| One app change at a time, so the report can say what each was worth. The 3 hidden boards are used once, at the end. | Ours |

With this few cases, one extra catch is a hint and not proof. Reports give counts, never only a percentage.

## Efficiency rules

- At most two agents, on separate files. Anthropic reports agents using about 4 times the tokens of a chat and multi-agent systems about 15 times, and calls most coding a poor fit for many agents.
- Small app fixes are done directly, without a new agent.
- One list of known problems with a pass or fail each, one problem at a time, saved to Git after each.
- An independent tester only for labels and scores.
- Ranking model: not before the simple fixes stop helping. About 36 cases are too few to train a model and test it fairly.

## Order

1. Dropped-track bug, then re-score the practice cases.
2. Starting score, on the old version saved in Git (`7a8183c`).
3. "0.0 °C" passes on a supply it couldn't check.
4. Supplies it doesn't recognise by itself. Probably the biggest gain, because in a normal run such a fault is never looked at.
5. Remaining fault types, as the tester approves them.
6. Hidden-board exam and the report.
