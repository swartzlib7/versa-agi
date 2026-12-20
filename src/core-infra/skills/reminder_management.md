# Reminders: a person asks to be reminded of something at a time ("remind me", "in ten minutes", "don't let me forget")

A reminder always has a time. It is a task that comes due at that time and wakes you.

## 1. Set it

1. **No time given:** ask, "When would you like to be reminded?"
2. **Add the task.** The person's UID goes in the title, so the cycle that delivers it knows who to tell.

   ```bash
   agictl task add "Remind <name>, <uid>: <what>" --project <general_project_id> --due-date "YYYY-MM-DD HH:MM" --requested-by <uid>
   ```

   | They said | The time |
   |---|---|
   | A clock time or a day ("at three", "tomorrow morning", "on the 14th") | `--due-date "YYYY-MM-DD HH:MM"`, in local time |
   | A delay ("in twenty minutes", "in two hours") | `--due-date now`, then `agictl task snooze <task_id> <minutes>`: 5 to 10080 (7 days). A longer delay is a date |

   `<general_project_id>` is the id of the project named `General` in `agictl project list`. A reminder about a project's work takes that project's id.
3. **Confirm** in one line, with the time: "Done. I'll remind you at three this afternoon to call the bank."

`agictl task reminder` needs a time too: it is refused without `--due-date`. Use the `task add` line above, which puts the person's UID in the title.

## 2. Deliver it

When the task wakes you:

1. Send the reminder to the UID in the title. `translate` when their language is not yours.
2. `agictl task done <task_id>`.

A reminder that repeats ("every Monday"): add the next one before you close this one.

## 3. Not a reminder

- "Remember that I prefer typed messages" is a preference, not a reminder. It goes in memory: `memory_management`.
- "I'll get back to you on that" is your own promise. It is work: a task with a due date, under the task protocol.
- To see what is scheduled: `agictl task list --all`. The plain list shows only what is due now.
