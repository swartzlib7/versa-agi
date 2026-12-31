"""Radio button with distinct on/off marks: (●) chosen, ( ) not chosen.

Textual's stock RadioButton draws the same dot in both states and only
changes its color (green vs dim), so the chosen one cannot be told apart
without knowing the colors.
"""

from __future__ import annotations

from textual.content import Content
from textual.style import Style
from textual.widgets import RadioButton


class ClearRadioButton(RadioButton):
    """RadioButton that shows (●) when chosen and ( ) when not."""

    BUTTON_LEFT = "("
    BUTTON_RIGHT = ")"
    BUTTON_INNER_ON = "●"
    BUTTON_INNER_OFF = " "

    @property
    def _button(self) -> Content:
        # The brackets and the dot are drawn in the label's color on the row's own
        # background: the mark is told by its shape, not by a color.
        mark_style = Style(foreground=self.get_visual_style("toggle--label").foreground)
        inner = self.BUTTON_INNER_ON if self.value else self.BUTTON_INNER_OFF
        return Content.assemble(
            (self.BUTTON_LEFT, mark_style),
            (inner, mark_style),
            (self.BUTTON_RIGHT, mark_style),
        )
