# Musique originale générée par synthèse (libre de droits) — nappe + arpège + basse, ~100 s, 84 BPM
import numpy as np, wave, sys
sr=44100; bpm=84; beat=60/bpm; bar=4*beat
N=lambda n:440*2**((n-69)/12)
prog=[[48,55,60,64,67],[45,52,57,60,64],[41,48,53,57,60],[43,50,55,59,62]]  # C, Am, F, G
nbars=int(np.ceil(100/bar)); T=nbars*bar; t=np.arange(int(T*sr))/sr
L=np.zeros_like(t); R=np.zeros_like(t)
rng=np.random.default_rng(7)
def env(n,a,r):
    e=np.ones(n); a=int(a*sr); r=int(r*sr)
    e[:a]=np.linspace(0,1,a); e[-r:]*=np.linspace(1,0,r); return e
for b in range(nbars):
    ch=prog[b%4]; s=int(b*bar*sr); n=int((bar+1.5)*sr); n=min(n,len(t)-s); tt=np.arange(n)/sr
    e=env(n,1.2,1.6)
    for k,m in enumerate(ch[1:]):  # nappe
        for det,pan in ((-0.12,0.3),(0.12,0.7)):
            f=N(m)*(1+det/100*12/12*0.01)
            w=(np.sin(2*np.pi*f*tt)+0.25*np.sin(2*np.pi*2*f*tt))*e*0.035
            L[s:s+n]+=w*(1-pan); R[s:s+n]+=w*pan
    # basse
    nb=int(bar*sr); nb=min(nb,len(t)-s); tb=np.arange(nb)/sr
    bass=np.sin(2*np.pi*N(ch[0]-12)*tb)*np.exp(-tb*0.8)*0.12
    L[s:s+nb]+=bass; R[s:s+nb]+=bass
    # arpège (à partir de la mesure 2)
    if b>=1:
        pat=[ch[2]+12,ch[3]+12,ch[4]+12,ch[3]+12]*2
        for i,m in enumerate(pat):
            st=s+int(i*beat/2*sr); na=int(1.2*sr); na=min(na,len(t)-st)
            if na<=0: continue
            ta=np.arange(na)/sr; f=N(m)
            v=(np.sin(2*np.pi*f*ta)+0.3*np.sin(2*np.pi*3*f*ta)*np.exp(-ta*6))*np.exp(-ta*3.2)*0.05*(0.8+0.2*rng.random())
            pan=0.35 if i%2 else 0.65
            L[st:st+na]+=v*(1-pan); R[st:st+na]+=v*pan
# écho simple + fondus
d=int(beat*0.75*sr)
for X in (L,R): X[d:]+=0.3*X[:-d].copy()
fade=np.ones_like(t); fi=int(2*sr); fo=int(4*sr); fade[:fi]=np.linspace(0,1,fi); fade[-fo:]=np.linspace(1,0,fo)
st=np.stack([L*fade,R*fade],1); st/=np.abs(st).max()*1.12
w=wave.open(sys.argv[1],"wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((st*32767).astype(np.int16).tobytes()); w.close()
print("ok",T)
