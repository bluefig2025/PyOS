"""Exercise real Qt WebEngine from the X desktop on a disposable PyOS guest."""

import os
import shutil
import subprocess
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from guest import DesktopGuest, wait
from browser import title

# A title is published only after receiving decoded pixels and distinct frames.
PAGE = """<!doctype html><meta charset=utf-8><title>Loading</title>
<style>
body {margin:36px;background:#122435;color:white;font:18px sans-serif}
h1 {font-size:30px;margin-bottom:6px}
p {color:#a8e1ed}
video {display:block;width:364px;border:1px solid #638492}
img {width:20px;height:20px;vertical-align:middle}
</style>
<h1>PyBrowser &nbsp; / &nbsp; Qt WebEngine</h1>
<p><img id=photo src=sample.png> &nbsp; <span id=result>Checking JavaScript…</span></p>
<video src=video.webm id=film autoplay loop muted playsinline></video>
<script>
async function check() {
 await photo.decode();
 const canvas=document.createElement("canvas").getContext("2d");
 canvas.drawImage(photo,0,0);
 if(canvas.getImageData(1,1,1,1).data[1]<180) throw Error("PNG");
 // A trivial expression alone misses failures during JIT tier-up.
 let total=0;
 for(let i=1;i<=100000;i++) total+=i;
 if(total!==5000050000) throw Error("JavaScript loop");
 const answer=6*7;
 await film.play();
 let frames=0,first=-1;
 function frame(now,meta){
   if(first<0) first=meta.mediaTime;
   if(++frames>=4 && meta.mediaTime>first+.15){
     result.textContent="JavaScript "+answer+"    /    PNG decoded    /    WebM playing";
     document.title="JS"+answer+" PNG"+photo.naturalWidth+" WEBM-PASS";
   } else film.requestVideoFrameCallback(frame);
 }
 film.requestVideoFrameCallback(frame);
}
check().catch(e=>document.title="Failure "+e.message);
</script>"""


def fixtures(folder):
    (folder / "index.html").write_text(PAGE)
    (folder / "two.html").write_text("<script>document.title='Second tab '+Math.sqrt(81)</script>")
    for source, options, name in [
        ("color=0x38dac5:size=48x48", ["-frames:v", "1"], "sample.png"),
        (
            "testsrc2=size=320x180:rate=12:duration=2",
            ["-an", "-c:v", "libvpx", "-b:v", "160k"],
            "video.webm",
        ),
    ]:
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                source,
                *options,
                "-threads",
                "1",
                folder / name,
            ],
            check=True,
        )


def run(url, medium, disks):
    with DesktopGuest(medium, label="webengine", disks=disks) as g:
        g.cmd("pybrowser " + url)
        title(g, "JS42 PNG48 WEBM-PASS", 85)
        g.check("a and a.app=='pybrowser' and d.clients[a.pid][0].uid==d.server.uid")
        check = g.cmd(
            'kpython -c "from kernel import elf;print([(p.renderer and p.uid==1000,p.netns!=None,p.ipcns!=None,all(t.no_new_privs and t.filters for t in p.threads)) for p in elf.running.values() if p.renderer])"'
        )
        assert "(True, True, True, True)" in check, check
        print(
            "PASS JavaScript, decoded PNG, advancing WebM frames, seccomp and renderer namespaces"
        )
        g.shot("browser-webengine")
        g.key("ctrl", "t")
        title(g, "New Tab", 30)
        g.key("ctrl", "l")
        g.type(url + "/two.html\n")
        title(g, "Second tab 9", 60)
        g.key("ctrl", "w")
        title(g, "JS42 PNG48 WEBM-PASS", 30)
        print("PASS simultaneous WebEngine tabs")
        g.healthy()
        g.close()
        wait(g, "not d.windows", 45)
        g.power("shutdown")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, NETWORK="1"):
        folder = Path(tmp) / "web"
        folder.mkdir()
        fixtures(folder)
        handler = partial(SimpleHTTPRequestHandler, directory=str(folder))
        medium, disks = "iso", []
        if os.getenv("BROWSER_INSTALLED"):
            disk = Path(tmp) / "scratch.img"
            shutil.copyfile("build/test-images/PyOS-26.0-installed.img", disk)
            medium, disks = "installed", [("virtio", disk, False)]
        if os.getenv("BROWSER_ROOT"):
            from reboot import command, test_boot

            root_mode = patch.object(test_boot, "command", command)
        else:
            from contextlib import nullcontext

            root_mode = nullcontext()
        with root_mode, ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                run(f"http://10.0.2.2:{server.server_port}", medium, disks)
            finally:
                server.shutdown()
