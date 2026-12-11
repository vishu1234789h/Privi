"""Original procedural underscore and Foley for the native movie engine.
No sampled music, copyrighted songs or external audio services.
"""
import math,random,wave,struct,re

RATE=24000
def make_score(path,seconds,genre,cues):
    if not 0<seconds<=600:raise ValueError("Score duration out of range")
    rng=random.Random(451)
    dark=any(x in genre.lower() for x in ("horror","thriller","action"))
    root=55 if dark else 110
    intervals=(1,1.189207,1.498307) if dark else (1,1.259921,1.498307)
    with wave.open(str(path),"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE)
        count=int(seconds*RATE)
        for start in range(0,count,RATE):
            buffer=bytearray();active=[(when,kind) for when,kind in cues if start/RATE-2<=when<start/RATE+1]
            for i in range(start,min(start+RATE,count)):
                t=i/RATE
                envelope=min(1,t*2,max(0,(seconds-t)*2))
                value=sum(math.sin(2*math.pi*root*f*t+.2*math.sin(t*.7+k)) for k,f in enumerate(intervals))*.018
                if dark:value+=math.sin(2*math.pi*root*.5*t)*.012
                for when,kind in active:
                    dt=t-when
                    if kind=="thunder" and 0<=dt<2:value+=(rng.random()*2-1)*.07*math.exp(-dt*2)
                    elif kind=="footstep" and 0<=dt<.15:value+=(rng.random()*2-1)*.045*math.exp(-dt*30)
                    elif kind=="door" and 0<=dt<.4:value+=math.sin(2*math.pi*80*dt)*.035*math.exp(-dt*12)
                buffer+=struct.pack("<h",int(max(-1,min(1,value*envelope))*32767))
            w.writeframesraw(buffer)

def scene_cues(scenes,entries):
    at=0;cues=[]
    for s,x in zip(scenes,entries):
        t=s.get("text","").casefold();duration=x["duration"]
        if re.search(r"\b(thunder|storm)\b",t):cues.append((at+.1,"thunder"))
        if re.search(r"\b(walks?|walking|runs?|running|footsteps)\b",t):
            for n in range(min(12,int(duration/.6))):cues.append((at+n*.6,"footstep"))
        if re.search(r"\bdoor\b",t) and re.search(r"\b(opens?|closes?|slams?)\b",t):cues.append((at+.2,"door"))
        at+=duration
    return cues
