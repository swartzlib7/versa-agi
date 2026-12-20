# Git in a project: reach the repository, commit on your own branch, bring members' branches together

> **Load this when:** you commit, push or merge in a project; a clone or a push is refused; a repository needs a key or a token; a project made on this machine needs a remote.
> **Not here:** issues, pull requests, build results and releases on GitHub (`github_cli.md`). A project's own branch names, commit style, ignore rules and build steps are in its project skill, and they win over this skill.

Run `git` through `agictl_execute`. For an `agictl` command, pass the part after `agictl` to the matching tool.

## 1. Three kinds of project

| Kind | COA makes it with | What a member has | Git |
|---|---|---|---|
| Local | `agictl project add "<name>"` | One folder in COA's workspace, linked into each member's `workspace/` | None |
| Git with a remote | `agictl project add "<name>" --remote <url>` | Its own clone, on branch `agent/<its name>`. COA's clone is on the default branch | Sections 2 to 5 |
| Git made here | `agictl project add "<name>" --git-init` | Nothing yet: it cannot be given to a subagent until it has a remote (section 6) | COA commits; there is nothing to push to |

- COA registers projects. A subagent asks COA: `agictl message internal coa "<what you need>"`.
- Never clone by hand. `project add --remote` and `project assign` clone and record where the clone is.
- **Local project:** every member writes the same files and there is no branch to keep work apart. Before you change a file, read the state document of that work to see who holds it. Agree with that member first.

## 2. Access comes before the clone

`project add --remote` clones at once as COA. `project assign` clones at once as the member. Each stops with `git clone failed` when the host does not know that agent. So the key or the token is in place first.

| Address | What the host must know | How |
|---|---|---|
| `git@…` (SSH) | The public key of each agent that clones | The steps below, once for each agent |
| `https://…` | One access token for the project | COA, with the project tool: `agictl project update <project_id> --access-token <token>`, before `project assign` (the tool hands the token over on standard input; from a shell use `--access-token-stdin`). A member assigned after that has it in its own `~/.git-credentials`. A member assigned earlier does not, and COA's own clone never gets it |

**The key, in this order:**

1. **The agent that will clone prints its own key:** `agictl project git-setup`, field `public_key`. No other agent can read it. A subagent sends that line to COA with `message internal`. A public key is not a secret.
2. **COA sends it to the owner** as a Markdown attachment (`--markdown <file>`, never in the message text), and says where it goes:
   - One repository on GitHub: that repository's Settings, Deploy keys, Add deploy key, with "Allow write access" ticked.
   - More than one repository on GitHub: a deploy key cannot be used in a second repository. The key goes into the SSH keys of an account instead: one the owner makes for the agents and adds to each repository, or the owner's own.
   - Any other host: read its own page first (`agictl search read "<url>"`) and give the steps from there.
3. **Wait for the owner's word.** Add a task, set it to `waiting` and snooze it. Their reply wakes you: do not check every few minutes.
4. **Then clone:** `project add … --remote …` for COA, `agictl project assign <project_id> --agent <name>` for a member.

**The token:** how it reaches you, and where copies of it stay, is in `security_protocol.md`, section "Taking a secret from the owner". Ask for one limited to this repository: every agent on this machine can read a project's token.

## 3. Everyday work

```bash
cd workspace/<project folder>
git status
git branch --show-current
git add <the files you changed>
git commit -m "<what changed and why>"
git push -u origin "$(git branch --show-current)"
```

- A subagent commits and pushes on `agent/<its name>`, never on the default branch. The branch exists only in your clone until the first push.
- Name the files you add. Scratch and build output stay out of a commit: list them in `.gitignore`, or in `.git/info/exclude` when the repository is not yours to change.
- Never force a push, rewrite a branch that was pushed, or delete another member's branch.

## 4. Project documents in a repository that is public or not the owner's

The state documents, the project's index, `_project.yml` and the project skill live in the repository. Before the first commit that holds any of them into a repository that is public, or that belongs to someone else (a client, an open-source project, a product you only pull from), ask the Primary User. A subagent asks through COA.

- Say which files, who could read them there, and which name and address your commits carry (`git config user.name`, `git config user.email`). The address can be the owner's.
- The lead writes the answer into the project skill, so it is asked once. Until there is a yes, leave these files out of every commit.
- **No:** list the document folder in `.git/info/exclude` and tell COA. Members then do not get these documents through git.
- When you cannot tell whose repository it is, ask.

## 5. Bringing members' branches together

The **lead** is the member with the `owner` role (`agictl project members <project_id>`), usually COA. The lead keeps the index and merges. A member writes the state document of the work it holds, on its own branch.

**Member**

1. Before you start a piece of work, and before you hand it over: `git fetch origin`, then `git merge origin/<default branch>`.
2. Do not edit the index, `_project.yml` or the project skill. Say in your hand-over what should change there.
3. Push. Tell the lead: the branch, what is ready, which state document changed, how you checked it.

**Lead**

1. `git fetch origin`
2. Read what comes in: `git log --oneline <default branch>..origin/agent/<name>` and `git diff <default branch>...origin/agent/<name>`.
3. Check it the way the project skill says, and the state document against the work.
4. On the default branch: `git merge --no-ff origin/agent/<name>`. Update the index row. `git push origin <default branch>`.
5. Tell the member it is in.

- **A conflict:** in a member's state document, that member's text of its own work stands. In the index, `_project.yml` and the project skill, the lead's stands. In anything else, ask the member who holds that work before you choose. Say what you resolved in the state document.
- **Whose word:** the lead merges. The Primary User is asked first where the project skill says so. A release is a separate step and needs their word.
- **The default branch** is the one COA's clone is on.
- On GitHub a pull request can carry the hand-over: `github_cli.md`.

## 6. A project made here gets a remote

`project assign` answers "Push to a remote first" for a `--git-init` project.

1. The owner makes an empty repository on the host. That is theirs to decide and to do.
2. Access for COA, as in section 2.
3. COA, in the project folder: `git remote add origin <url>`, then `git push -u origin main`.
4. `agictl project update <project_id> --remote <url>`. This records the address; it does not touch the folder.

## 7. When it fails

| You see | Do |
|---|---|
| `git clone failed`, `Permission denied (publickey)` | The host does not know that agent's key: section 2 |
| A push asks for a user name | You were assigned before the token was set. Tell COA |
| A push is rejected because the remote has newer commits | Fetch and merge (section 5, member step 1), then push. Never force |
| The work needs a merge request or a pipeline on GitLab | Git itself works there with a key or a token. No tool for the rest is installed (`gh` is for GitHub only). Push your branch and tell the lead |
