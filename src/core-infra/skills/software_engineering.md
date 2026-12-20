# Software Engineering: how to change a project's code. Load before you write, fix, refactor or review code in a project

The work loop in your prompt holds for all work. This skill adds what is special to code.

| Not this skill | Load |
|---|---|
| What to build is unclear | **requirements_elicitation** |
| The state document and the index | **production_statefold** |
| A new project, how you and the Primary User work together | **project_management** |
| Tasks, work over several cycles | **task_scheduling** |
| Branches, commits, the remote | **git_operations** |
| One package on the machine | **system_packages** |
| A runtime, a database or a service on the machine | **solution_architect** |

## Steps

1. **Orient.** Read the project skill: build, run and test steps, conventions, pitfalls. Read the code near the change and the helpers that already exist before you write anything new.
2. **Contract.** Open the state document for this work through the index (**production_statefold**). It says what the change must do.
3. **Design.** Write in the state document how you will build it:
   - what changes, and where;
   - each state a person can see, and what they see when something fails;
   - what an existing install or existing data needs;
   - how you will test it;
   - for each pitfall in the project skill that touches this work, how the design avoids it.

   What you do not know, you ask. Do not pick a side and build it (**requirements_elicitation**).
4. **Signoff, by the project's pattern** (it is in the project skill).
   - **Staged or milestone:** send the checker the design in plain words, with the state document attached. Then `agictl task update <id> --status waiting` and `agictl task snooze <id> 1440`. Write no code until they agree. Silence is not agreement. If you cannot write to the checker, go through the COA.
   - **Continuous, or a small fix:** no signoff. Go on.
5. **Build.** One job per change; unrelated fixes are separate changes. Follow the project's conventions (names, layout, error handling, tests). Building or Maintaining, as the project skill says: free to restructure, or keep what exists working.
6. **Verify.** Run the tests, and add one for what you claim. Check the result against the contract and the design as written, not as you remember them. Do not call work done on a claim you did not test when the project has a way to test it. Record what you ran and what it showed in the plan row and with `agictl task progress <id> "…"`.
7. **Check pause** (staged: after each unit; milestone: at the agreed points). Tell the checker the unit is ready and what you verified. Task `waiting`, snooze. Do not start the next unit until they pass it, unless the Primary User says otherwise.
8. **Commit** on your branch, with a message that says what changed (**git_operations**). Close the task when its plan row is done.
9. **Stuck.** After two or three real attempts at the same blocker, stop. Write what failed in the task journal, set the task `blocked`, snooze it, and ask the COA or the Primary User.

## Rules for code

- **No design notes on a screen.** Text a person sees in the product is for the person using it. Notes for developers go in the state document or in a code comment.
- **A stored setting drives behavior.** A setting that nothing reads is a fault. A wrong value is changed in the setting, not capped in code.
- **Read before you write.** Search the neighbouring files and existing helpers first.
- The plan and the results live in the state document, not here and not only in tasks.
