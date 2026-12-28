# What good work looks like

The critic compares every result with the standard for that kind of work. Each file has:

- **words**: which tasks it is for
- **Must**: true-or-false rules. Workers see these too.
- **Good** and **Weak**: examples that show the level. Only the critic sees them, so workers don't copy them.

Edit anything. Work you admire is better than what is here: paste it in as another `## Good` section.
Add a line starting "Why it is good:". The reason teaches the critic more than the example does.

The weak examples are near misses on purpose. Obviously bad work teaches a critic nothing.

The examples were written by Claude, with made-up businesses. They are only for judging. Never put this folder in training data.
`cases.json` holds 16 separate pairs of good and weak work, half of them hard, for testing the critic itself (Settings, Test the critic).
