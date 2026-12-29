
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
D=Path(__file__).resolve().parent
S=2
W,H=1280,640
F=Path(r'C:\Windows\Fonts')
def font(n,s):return ImageFont.truetype(str(F/n),int(s*S))
def b(t):return tuple(round(x*S) for x in t)
def rr(t,r,fill,outline=None,w=1):d.rounded_rectangle(b(t),r*S,fill=fill,outline=outline,width=w*S)
def line(a,fill,w=1):d.line([(int(x*S),int(y*S)) for x,y in a],fill=fill,width=w*S,joint='curve')
def e(t,fill):d.ellipse(b(t),fill=fill)
def text(p,t,f,c,anchor=None):d.text((round(p[0]*S),round(p[1]*S)),t,font=f,fill=c,anchor=anchor)
im=Image.new('RGB',(W*S,H*S),'#101924')
d=ImageDraw.Draw(im)
rr((2,2,W-3,H-3),25,'#101924','#334858',1)
for x in range(735,1250,30):
 for y in range(40,610,30): e((x,y,x+1.5,y+1.5),'#283a47')
text((55,47),'UNOFFICIAL   /   OPEN SOURCE   /   v0.2',font('CascadiaMono.ttf',19),'#85cac2')
text((50,132),'Telegram',font('segoeuib.ttf',115),'#f1f5f4')
text((50,250),'MCP.',font('segoeuib.ttf',115),'#9be1d8')
text((57,405),'Your account. Your tools.',font('seguisb.ttf',31),'#e2edec')
text((58,452),'Local stdio bridge for Codex and OpenCode.',font('segoeui.ttf',24),'#b2c5cf')
line([(55,527),(1227,527)],'#3e525f')
for j,(head,sub) in enumerate([('01  INSTALL','GitHub package'),('02  SIGN IN','QR or .session'),('03  CONNECT','MCP client')]):
 x=57+j*400
 text((x,550),head,font('CascadiaMono.ttf',18),'#9be1d8')
 text((x,581),sub,font('segoeui.ttf',20),'#cddadf')
# Abstract native diagram; explicit labels, no official marks.
rr((740,118,980,240),16,'#162b38','#527583',2)
text((765,142),'> search',font('CascadiaMono.ttf',25),'#a3ded9')
text((765,186),'MCP client',font('seguisb.ttf',21),'#e9f4f3')
rr((980,272,1197,377),16,'#173540','#648f90',2)
text((1003,297),'Local bridge',font('seguisb.ttf',24),'#f1f5f4')
text((1006,338),'stdio / MTProto',font('CascadiaMono.ttf',15),'#9be1d8')
rr((766,410,965,478),14,'#203d49','#527583')
text((788,431),'Your account',font('seguisb.ttf',23),'#f1f5f4')
line([(860,240),(860,316),(980,316)],'#82c9c4',3)
line([(1087,377),(1087,444),(965,444)],'#82c9c4',3)
for x,y in [(860,240),(980,316),(1087,377),(965,444)]:e((x-5,y-5,x+5,y+5),'#b2efe7')
e((854,292,866,304),'#e8ffff')
e((1020,438,1032,450),'#e8ffff')
im=im.resize((W,H),Image.Resampling.LANCZOS)
im.save(D/'telegram-mcp-social.png',optimize=True)
print('social', (D/'telegram-mcp-social.png').stat().st_size)
