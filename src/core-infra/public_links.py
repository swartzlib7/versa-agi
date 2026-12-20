"""The public links of Versa AGi. This file is the one place that holds them.

To change a link, change its line here. Agents read the links with
`agictl system links`; the code that needs one imports this file; a shell
script runs it: `python3 public_links.py website`. No skill, prompt file or
other code keeps a copy (design: state_coa_operations_guide.md §1.2).
"""

WEBSITE = "https://versa-agi.com"
VISION = "https://versa-agi.com/p/vision"
PRESENTATION = "https://versa-agi.com/architecture"


def as_dict() -> dict:
    """The links by the names an agent asks for."""
    return {"website": WEBSITE, "vision": VISION, "presentation": PRESENTATION}


if __name__ == "__main__":
    import sys
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    if wanted not in as_dict():
        sys.stderr.write("usage: public_links.py website|vision|presentation\n")
        sys.exit(2)
    print(as_dict()[wanted])
