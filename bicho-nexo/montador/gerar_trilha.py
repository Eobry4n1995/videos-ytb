import numpy as np, wave, sys
SR=44100
def save(path, x):
    x=np.clip(x,-1,1); y=(x*32767).astype(np.int16)
    if y.ndim==1: y=np.stack([y,y],1)
    with wave.open(path,'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(y.tobytes())
rng=np.random.default_rng(7)
dur=48; n=dur*SR; t=np.arange(n)/SR
bpm=104; beat=60/bpm
out=np.zeros((n,2))
def note(f): return 440*2**((f-69)/12)
# progressão: Am - F - C - G (curiosidade leve)
prog=[[57,60,64],[53,57,60],[48,52,55],[55,59,62]]
bar=4*beat
# pad suave
for i in range(int(dur/bar)+1):
    ch=prog[i%4]; s=int(i*bar*SR); e=min(n,int((i+1)*bar*SR)+int(0.3*SR))
    tt=np.arange(e-s)/SR; env=np.minimum(1,tt/0.6)*np.minimum(1,(tt[-1]-tt+1e-3)/0.6)
    for m in ch:
        for det in (-0.08,0.08):
            ph=2*np.pi*note(m-12)*(1+det/100)*tt
            sig=(np.sin(ph)+0.3*np.sin(2*ph))*env*0.035
            out[s:e,0 if det<0 else 1]+=sig
# arpejo tipo marimba
arp=[0,1,2,1,2,0,1,2]
for k in range(int(dur/(beat/2))):
    i=int(k*(beat/2)/bar); ch=prog[i%4]; m=ch[arp[k%8]]+12+(12 if k%16 in (6,14) else 0)
    s=int(k*beat/2*SR); L=int(0.5*SR); e=min(n,s+L); tt=np.arange(e-s)/SR
    f=note(m); env=np.exp(-tt*9)
    sig=(np.sin(2*np.pi*f*tt)+0.25*np.sin(2*np.pi*4*f*tt)*np.exp(-tt*30))*env*(0.10 if k%2==0 else 0.07)
    pan=0.5+0.25*np.sin(k*0.7)
    out[s:e,0]+=sig*(1-pan); out[s:e,1]+=sig*pan
# baixo
for k in range(int(dur/beat)):
    i=int(k*beat/bar); m=prog[i%4][0]-12
    s=int(k*beat*SR); e=min(n,s+int(beat*0.9*SR)); tt=np.arange(e-s)/SR
    sig=np.sin(2*np.pi*note(m)*tt)*np.exp(-tt*4)*0.12
    out[s:e]+=sig[:,None]
# shaker leve
for k in range(int(dur/(beat/2))):
    s=int(k*beat/2*SR); e=min(n,s+int(0.06*SR)); tt=np.arange(e-s)/SR
    nz=rng.standard_normal(e-s); nz=np.diff(nz,prepend=0)
    out[s:e]+=(nz*np.exp(-tt*70)*(0.03 if k%2 else 0.018))[:,None]
fade=np.minimum(1,t/1.0)*np.minimum(1,(dur-t)/2.5)
out*=fade[:,None]; out/=np.abs(out).max()*1.12
save(sys.argv[1]+'/trilha.wav',out)
# whoosh
L=int(0.45*SR); tt=np.arange(L)/SR; nz=rng.standard_normal(L)
env=np.sin(np.pi*tt/tt[-1])**2
# filtro passa-banda móvel simples (one-pole) com cutoff subindo
y=np.zeros(L); lp=0; hp=0
for i in range(L):
    a=0.02+0.25*(i/L)
    lp+=a*(nz[i]-lp); y[i]=lp
y=y-np.convolve(y,np.ones(30)/30,'same')
y*=env; y/=np.abs(y).max(); save(sys.argv[1]+'/whoosh.wav',y*0.7)
# pop (destaque)
L=int(0.12*SR); tt=np.arange(L)/SR
f=900*np.exp(-tt*12)+500
y=np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-tt*35)
save(sys.argv[1]+'/pop.wav',y*0.6)
