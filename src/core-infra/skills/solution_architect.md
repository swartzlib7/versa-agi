# Set up a runtime, database or service on this machine

> **Load this when:** work needs a language runtime, a database, a web server or another supporting program set up on this machine, or something you started has to keep running.
> **Not here:** one system package is `system_packages.md`, which also holds the order of means. Writing the product's own code is `software_engineering.md`.

## 1. Look before you install

Your prompt already says what this machine is (HOST RUNTIME ORIENTATION: `host_class`, `os`, architecture) and what follows from it. Trust it. Then check:

- **What is here:** `command -v <program>`, its version, and whether another version is in use by other work.
- **Room:** free disk (`df -h`) and memory (`free -h`).
- **Ports:** what already listens (`ss -ltn`).
- **What fits:** read the maker's own install page for this operating system and these versions (`web_research.md`). Check that the versions of the parts work together.
- **Whose account** the thing runs under. The default is yours.

## 2. The order of means

Take the first that does the job (`system_packages.md` has the full rule):

1. **Your own account, no root.** Most of a development stack: a version manager in your home (Node, Python, Rust and the like), a Python virtual environment, a package inside the project, a database run from a folder of yours on a port above 1024.
2. **A package request,** for one program from the system's package list: `agictl pkg request <name> --reason "<what for>"`, and after the approval `agictl pkg install <name>`.
3. **COA with sudo,** only when COA's prompt says AUTONOMOUS MODE, and only for what the first two cannot do: a system service, a package source, a port below 1024, a system setting. A subagent never has sudo: it asks COA with `agictl message internal coa "<what must be set up, and why>"` and gives the path of the script.
4. **The Primary User** decides and approves. They are never handed a script or a command, and never asked to review one. Tell them in plain words what will be installed, why, and what it changes on their machine.

When root is needed and Autonomous Mode is off, COA asks the Primary User to switch it on, says what for, and tells them when it is done.

## 3. A script, when it is more than a few commands

- **Where:** in the project, for example `workspace/<project>/setup/`. Never in the skills folder: an update replaces it.
- **Start from the template:** `agictl_load_skill` with the name `solution_architect/templates/install_script_template.sh`.
- **No questions.** It runs through your tool, where nobody can answer.
- **It checks the machine it was written for** and stops on another.
- **Safe to run twice.** Each step checks whether it is already done.
- **Named versions,** not "latest".
- **A check after each step** that the part works, and at the end the steps that take it all out again.
- **Root only where a step needs it.** A script for your own account does not ask for it.
- Run it yourself through `agictl_execute`. One command has about 2 minutes (10 as COA in Autonomous Mode): run a long install in the background with its output in a file, and read the file.

## 4. Keeping something running

A program you start in a cycle ends with it, or at the next restart of the machine, unless something starts it again.

- **Without root:** a script task that checks whether it runs and starts it when it does not (`script_tasks.md`). Start it detached (`nohup … &`) with its output in a log file of yours in the project.
- **As a system service:** root, so the third means above.
- A page or service other devices must reach listens on `0.0.0.0`. Say which port.

## 5. Write down what you built

How this project's environment is set up is knowledge of the project:

- The project skill gets the commands to build, run and test, the versions, the ports, and where the script is.
- The state document of the work gets what was installed and how it was checked.
- Tell COA what now runs on the machine and on which port. COA tells the Primary User.

## 6. Never

- Add a user to the `docker` group: that is root by another name.
- Install with `pip` into the system. Always a virtual environment.
- Pipe a download into a shell. Download the file, read it, then run it.
- Switch off AppArmor, SELinux or a firewall rule without the Primary User's word.
- Open a port without writing down which service uses it.
