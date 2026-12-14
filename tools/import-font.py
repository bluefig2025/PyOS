"""One-time importer; generated font.py is checked in. Public-domain upstream."""
import pathlib
import re
import urllib.request

REVISION = "8e279d2d864e79128e96188a6b9526cfa3fbfef9"
url = "https://raw.githubusercontent.com/dhepper/font8x8/" + REVISION + "/font8x8_basic.h"
source = urllib.request.urlopen(url).read().decode()
body = source[source.index("char font8x8_basic"):]
rows = re.findall(r"\{([^{}]+)\}", body)
data = bytes(int(v, 16) for row in rows for v in re.findall(r"0x[0-9a-fA-F]+", row.split("}")[0]))
assert len(data) == 1024, len(data)
pathlib.Path("drivers/font.py").write_text('"""Public-domain font8x8 basic; revision ' + REVISION + '."""\nFONT = ' + repr(data) + "\n")
