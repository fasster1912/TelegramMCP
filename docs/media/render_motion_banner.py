
from pathlib import Path
import math
from PIL import Image, ImageDraw, ImageFont
W,H,S=1280,420,2
D=Path(__file__).resolve().parent
FONT=Path(r'C:\Windows\Fonts')
def font(name,size): return ImageFont.truetype(str(FONT/name), round(size*S))
f_title=font('segoeuib.ttf',66)
f_sub=font('segoeui.ttf',24)
f_mono=font('CascadiaMono.ttf',16)
f_mono_s=font('CascadiaMono.ttf',13)
f_label=font('seguisb.ttf',17)
f_small=font('segoeui.ttf',15)
f_tag=font('seguisb.ttf',14)
def box(b):return tuple(round(x*S) for x in b)
def line(d,pts,fill,width=1):d.line([(round(x*S),round(y*S)) for x,y in pts],fill=fill,width=max(1,round(width*S)),joint='curve')
def rr(d,b,r,fill,outline=None,width=1):d.rounded_rectangle(box(b),radius=round(r*S),fill=fill,outline=outline,width=max(1,round(width*S)))
def ell(d,b,c):d.ellipse(box(b),fill=c)
def txt(d,p,s,f,c,anchor=None):d.text((round(p[0]*S),round(p[1]*S)),s,font=f,fill=c,anchor=anchor)
def bez(a,b,c,e,t):
 u=1-t;return tuple(u*u*u*a[i]+3*u*u*t*b[i]+3*u*t*t*c[i]+t*t*t*e[i] for i in range(2))
def curve(d,p,color,width=1):
 line(d,[bez(*p,i/60) for i in range(61)],color,width)
def typographic_tag(d,x,y,s):
 width=d.textlength(s,font=f_tag)/S+22
 rr(d,(x,y,x+width,y+30),15,'#142d35','#2e565f')
 txt(d,(x+11,y+5),s,f_tag,'#a8ddd9')
 return x+width+9
# Static composition. Colors intentionally discrete to keep GIF small and stable.
base=Image.new('RGB',(W*S,H*S),'#101924'); d=ImageDraw.Draw(base)
rr(d,(1,1,W-2,H-2),24,'#101924','#334858',1)
# Technical plate grid only on the diagram side, no flashy effects.
for i in range(612,1260,28):
 for j in range(28,397,28):
  ell(d,(i,j,i+1.6,j+1.6),'#253745')
line(d,[(594,43),(594,376)],'#293d4b',1)
# Left column
txt(d,(45,40),'UNOFFICIAL  /  LOCAL MCP',f_mono,'#85cac2')
txt(d,(43,87),'Telegram MCP',f_title,'#f1f5f4')
txt(d,(47,171),'Your Telegram account.',f_sub,'#ccd8df')
txt(d,(47,206),'Your local MCP client.',f_sub,'#ccd8df')
line(d,[(47,262),(535,262)],'#354954',1)
x=47
for t in ('QR login','Existing .session','Read-only default'): x=typographic_tag(d,x,285,t)
txt(d,(48,365),'v0.2   /   PYTHON + TELETHON   /   OPEN SOURCE',f_mono_s,'#8aabae')
# Right: 3-stage relay architecture. Player-facing labels, not a fake screenshot.
txt(d,(630,47),'LOCAL CONNECTION',f_mono,'#85cac2')
txt(d,(1235,49),'01 — 03',f_mono_s,'#8aabae',anchor='ra')
rr(d,(630,119,839,302),15,'#152330','#3b5363',1)
rr(d,(650,139,819,232),10,'#0e1923','#2e4657')
fori=[(664,'#8bcfca'),(676,'#56717d'),(688,'#56717d')]
for x,c in fori:ell(d,(x,151,x+6,157),c)
line(d,[(651,166),(817,166)],'#314453')
txt(d,(663,181),'> search',f_mono,'#b8e3dd')
txt(d,(663,206),'  messages',f_mono_s,'#92a7b4')
txt(d,(649,245),'MCP client',f_label,'#f0f4f4')
txt(d,(649,270),'Codex / OpenCode',f_small,'#9cb2be')
# middle bridge
rr(d,(881,166,1030,256),14,'#173540','#547e82',1.5)
# custom abstract icon: three perpendicular links, no official brand
line(d,[(905,187),(905,211),(928,211)],'#9be1d8',2.2)
line(d,[(928,187),(928,199),(952,199)],'#9be1d8',2.2)
for x,y in [(905,187),(928,211),(928,187),(952,199)]:ell(d,(x-3,y-3,x+3,y+3),'#9be1d8')
txt(d,(955,220),'stdio',f_mono_s,'#9be1d8',anchor='mm')
txt(d,(955,282),'Local bridge',f_label,'#e3eeed',anchor='mm')
# right account bubble card
rr(d,(1070,119,1236,302),15,'#152330','#3b5363')
rr(d,(1087,143,1219,177),11,'#294554')
rr(d,(1100,188,1219,223),11,'#245049')
line(d,[(1100,159),(1199,159)],'#9cb5bd',2)
line(d,[(1114,205),(1199,205)],'#a5c9c4',2)
txt(d,(1087,245),'Your account',f_label,'#edf5f5')
txt(d,(1087,270),'MTProto',f_small,'#9cb2be')
# route tracks
p1=((839,207),(857,207),(865,207),(881,207))
p2=((1030,207),(1047,207),(1051,207),(1070,207))
p3=((1070,224),(1051,224),(1047,224),(1030,224))
p4=((881,224),(865,224),(857,224),(839,224))
for p in (p1,p2,p3,p4): curve(d,p,'#4d6c77',1.4)
for x,y in [(839,207),(881,207),(1030,207),(1070,207),(839,224),(881,224),(1030,224),(1070,224)]:
 ell(d,(x-2,y-2,x+2,y+2),'#567b82')
txt(d,(630,346),'No hosted relay. No bot token.',f_small,'#acbfc7')
txt(d,(1235,346),'ILLUSTRATION',f_mono_s,'#839ba5',anchor='ra')
def frame(t):
 im=base.copy();d=ImageDraw.Draw(im)
 # A slow request and response, no blinking or strobing.
 # The rest of the design stays still, including text.
 for p,phase,c in [(p1,0.,'#b1f1e7'),(p2,.27,'#b1f1e7'),(p3,.55,'#8ebddb'),(p4,.82,'#8ebddb')]:
  u=(t-phase)%1
  if u<.24:
   q=u/.24; x,y=bez(*p,q)
   ell(d,(x-4,y-4,x+4,y+4),'#385b67')
   ell(d,(x-2.7,y-2.7,x+2.7,y+2.7),c)
 # The active payload highlights a synthetic chat row then returns.
 # Ease the visibility over a broad part of the loop, avoiding flashing.
 q = max(0.0, 1.0-abs(t-.57)/.25)
 q = q*q*(3-2*q)
 if q>0:
  shade=tuple(round(a+(b-a)*q) for a,b in zip((36,80,73),(53,123,111)))
  rr(d,(1100,188,1219,223),11,shade)
  line(d,[(1114,205),(1199,205)],'#b6e4dc',2)
  ell(d,(1206-3,197-3,1206+3,197+3),'#9be1d8')
 # Bridge response condition is expressed as a softly lit inner border.
 pulse=max(0.0,1.0-abs(t-.34)/.17)
 pulse=pulse*pulse*(3-2*pulse)
 border=tuple(round(a+(b-a)*pulse) for a,b in zip((84,126,130),(145,221,210)))
 d.rounded_rectangle(box((884,169,1027,253)),radius=12*S,outline=border,width=2*S)
 # light activity tick as the packet traverses bridge
 u=(t+.25)%1
 glow=math.sin(math.pi*u)**2
 bright=tuple(round(a+(b-a)*glow) for a,b in zip((50,91,92),(148,228,215)))
 ell(d,(1005-3,183-3,1005+3,183+3),bright)
 return im.resize((W,H),Image.Resampling.LANCZOS)
D.mkdir(parents=True,exist_ok=True)
poster=frame(.10)
poster.save(D/'telegram-mcp-motion.png',optimize=True)
frames=[frame(i/72) for i in range(72)]
# Use a single shared palette to keep edges and dark background stable.
palette=poster.quantize(colors=256,method=Image.Quantize.MEDIANCUT)
f=[im.quantize(palette=palette,dither=Image.Dither.NONE) for im in frames]
f[0].save(D/'telegram-mcp-motion.gif',save_all=True,append_images=f[1:],duration=70,loop=0,optimize=True,disposal=1)
print('PNG/GIF',[(p.name,p.stat().st_size) for p in (D/'telegram-mcp-motion.png',D/'telegram-mcp-motion.gif')])
