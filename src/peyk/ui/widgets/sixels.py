"""Sharp pictures on top of the blocks that a widget draws: Sixel, or iTerm2 images in WezTerm.

Text is always drawn first, with blocks of colour where the picture goes. Once the
view is still, the picture is written over them, past Textual. Any text drawn there
later erases it, so nothing is ever left behind.

Only pictures that were written over are written again, when the widget says which parts it
repaints (`dirty`): an animation would start over, and they are large.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from textual import messages
from textual.geometry import Region
from textual.timer import Timer
from textual.widget import Widget

STILL = 0.08  # seconds without movement
ITERM = "\x1b]1337;"


@dataclass(frozen=True, slots=True)
class Spot:
    key: object  # what is drawn, so that the same spot twice is equal
    x: int  # on the screen
    y: int
    encode: Callable[[], Awaitable[str | None]] = field(compare=False)
    cols: int = 0  # its size; 0: written again whenever the widget is drawn
    rows: int = 0

    def under(self, regions: list[Region]) -> bool:
        if not self.cols or not self.rows:
            return True
        return any(Region(self.x, self.y, self.cols, self.rows).overlaps(r) for r in regions)


class SixelLayer:
    def __init__(self, widget: Widget, find: Callable[[], list[Spot]]) -> None:
        """`find` says what is in view right now."""
        self._widget = widget
        self._find = find
        self._timer: Timer | None = None
        self._drawn: list[Spot] = []
        self._erased: list[Region] = []  # on the screen, since pictures were last written
        self._everything = False

    def dirty(self, regions: tuple[Region, ...]) -> None:
        """From the widget's `_set_dirty`: these parts of its content will be drawn again."""
        if not regions:
            self._everything = True
            return
        offset = self._widget.content_region.offset
        # Textual writes a changed line across the whole widget, other pictures on it too.
        whole = self._widget.region
        for region in regions:
            moved = region.translate(offset)
            self._erased.append(Region(whole.x, moved.y, whole.width, moved.height))

    def drawn_over(self, regions: tuple[Region, ...]) -> None:
        """These parts of the screen are drawn again, whatever is in them."""
        self._erased.extend(regions)

    @property
    def moved(self) -> bool:
        """What is on the screen is not what belongs there."""
        return self._drawn != self._find()

    def painted(self) -> None:
        """The widget's text was just drawn, which may have erased pictures."""
        if self._timer:
            self._timer.stop()
        spots = self._find()
        if not spots:
            self._drawn = []
            return
        delay = 0.001 if spots == self._drawn else STILL
        self._timer = self._widget.set_timer(delay, self._start)

    def _start(self) -> None:
        self._widget.run_worker(self._draw(), group="sixels", exclusive=True)

    @property
    def _showing(self) -> bool:
        widget = self._widget
        return widget.is_attached and widget.screen is widget.app.screen and widget.size.width > 0

    def _waiting(self) -> bool:
        """Parts of the widget are still to be written, and would go over the pictures.

        A repaint of the whole screen leaves them waiting, as it covers them, but `Covering`
        cuts it down to the parts around the panel. Then the widget's text is rendered, but
        its own parts are written only with its next update.
        """
        widget = self._widget
        if not widget._repaint_regions:
            return False
        # That update, which then calls `painted` again.
        widget.screen.post_message(messages.Update(widget))
        return True

    async def _draw(self) -> None:
        if not self._showing or self._waiting():
            return
        erased, everything = self._erased, self._everything
        self._erased, self._everything = [], False
        # Drawn without being told what changed: something else wrote over all of it.
        everything = everything or not erased
        spots = self._find()
        fresh = [s for s in spots if everything or s not in self._drawn or s.under(erased)]
        done = False
        try:
            pictures = [(spot, await spot.encode()) for spot in fresh]
            # Encoding takes time; if things moved meanwhile, `painted` starts over.
            done = self._showing and spots == self._find() and not self._waiting()
        finally:
            # Not written, or cancelled by the next draw: what was erased still is.
            if not done:
                self._erased = erased + self._erased
                self._everything = self._everything or everything
        if not done:
            return
        self._drawn = spots
        out = "".join(placed(spot, data) for spot, data in pictures if data)
        if out:
            write(self._widget, f"\x1b7{out}\x1b8")


def placed(spot: Spot, data: str) -> str:
    if data.startswith(ITERM):
        # The console between Peyk and WezTerm (ConPTY) passes the cursor on only while it is
        # visible. Textual hides it, so the picture would land where text was last written.
        data = f"\x1b[?25h{data}\x1b[?25l"
    return f"\x1b[{spot.y + 1};{spot.x + 1}H{data}"


def write(widget: Widget, data: str) -> None:
    driver = widget.app._driver
    if driver is not None and not driver.is_headless:
        driver.write(data)


class Covering:
    """For a popup whose panel holds pictures, before `ModalScreen` in its bases.

    When the screen behind a popup changes, Textual has the popup's whole screen drawn again,
    panel too: that erases its pictures, which are then written again. On a busy account the
    pictures would blink every time a few updates come in. The panel hides what is behind it,
    so only the parts around it are drawn, and its pictures are told so.
    """

    PANEL = ".finder"  # the panel's selector

    def refresh(self, *regions: Region, **options):  # type: ignore[no-untyped-def]
        screen: Widget = self  # type: ignore[assignment]
        if regions and not options.get("layout") and not options.get("recompose"):
            found = screen.query(self.PANEL)
            if found:
                regions = tuple(around(regions, found.first().region))
                if not regions:
                    return screen
                # Everything in view is rendered for that, but only these parts are written.
                for widget in screen.query("*"):
                    if isinstance(layer := getattr(widget, "_layer", None), SixelLayer):
                        layer.drawn_over(regions)
        return super().refresh(*regions, **options)  # type: ignore[misc]


def around(regions: tuple[Region, ...], panel: Region) -> list[Region]:
    """What of `regions` lies outside `panel`."""
    found = []
    for region in regions:
        inside = region.intersection(panel)
        if not inside:
            found.append(region)
            continue
        found.extend(
            part
            for part in (
                Region(region.x, region.y, region.width, inside.y - region.y),  # above
                Region(region.x, inside.bottom, region.width, region.bottom - inside.bottom),
                Region(region.x, inside.y, inside.x - region.x, inside.height),  # left
                Region(inside.right, inside.y, region.right - inside.right, inside.height),
            )
            if part
        )
    return found
