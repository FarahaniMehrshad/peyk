"""With the cursor hidden (as in Textual), does the old ConPTY put a picture where it was asked?

Top: cursor hidden throughout. Bottom: cursor shown just around the picture.
"""

import sys
import time

from peyk import images
from peyk.backend import sample_files
from peyk.models import Media

media = Media("photo", "", 1, picture=True, width=800, height=600)
photo = images.decode(sample_files.picture(media), 320)
data = images.iterm(photo, images.Box(16, 5), (0, 0, 0), 0, 5)
out = sys.stdout
out.write("\x1b[?25l\x1b[2J\x1b[H")
out.write("\x1b[1;1Hhidden: picture at row 2, column 20?")
out.write("\x1b[8;1Hshown around it: picture at row 9, column 20?")
out.write("\x1b[16;1Hthe end")
out.flush()
time.sleep(0.5)
out.write(f"\x1b7\x1b[2;20H{data}\x1b8")
out.flush()
time.sleep(0.5)
out.write(f"\x1b7\x1b[9;20H\x1b[?25h{data}\x1b[?25l\x1b8")
out.flush()
time.sleep(30)
