"""Optional generator. The checked-in bitmap atlas needs no host font at boot."""
from PIL import ImageFont
from pathlib import Path

with open("graphics/atlas.py","w") as out:
    print('# DejaVu Sans ASCII coverage masks. See licenses/DEJAVU.txt.',file=out)
    for name,variant,size in [('regular','',14),('bold','-Bold',14),('mono','Mono',14),('heading','-Bold',21)]:
        font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans'+variant+'.ttf',size)
        print(name+' = (',file=out)
        for i in range(32,127):
            m,(x,y)=font.getmask2(chr(i),mode='L')
            print(repr((round(font.getlength(chr(i))),x,y,m.size[0],m.size[1],bytes(m)))+',',file=out)
        print(')',file=out)
