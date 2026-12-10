"""ReportLab canvas that adds a consistent current/total page marker to each PDF page."""

from __future__ import annotations

from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas


class NumberedCanvas(Canvas):
    """Retain page states until the total is known, then stamp ``current/total``."""

    def __init__(self, *args, page_numbering: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        self._page_numbering = page_numbering
        self._saved_page_states: list[dict] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        # Direct one-page canvases (or the last page after an intermediate showPage)
        # still have their drawing commands in the current page state.
        if self._code:
            self._saved_page_states.append(dict(self.__dict__))

        page_count = len(self._saved_page_states)
        for page_number, state in enumerate(self._saved_page_states, start=1):
            self.__dict__.update(state)
            if self._page_numbering:
                self.saveState()
                self.setFont("Helvetica", 7)
                self.setFillColor(HexColor("#536676"))
                page_width, _ = self._pagesize
                self.drawRightString(page_width - 10 * mm, 4 * mm, f"{page_number}/{page_count}")
                self.restoreState()
            super().showPage()
        super().save()
