"""Procedural photoreal render of a 1950s dictionary thumb-index tab with a debossed letterpress 'D'."""
import sys, numpy as np
from scipy import ndimage as ndi
from PIL import Image, ImageDraw, ImageFont

OUT = sys.argv[1]
rng = np.random.default_rng(7)
S = 2048
E = 0.70 * S            # fore-edge x of the page block
R = 500.0               # notch radius
V = np.array([1.55, 0.6])  # screen offset per page of depth (oblique view)
TH = 3.2                # physical page thickness in px
notches = [(E, S / 2 - 1080, 22.0), (E, S / 2, 40.0), (E, S / 2 + 1080, 58.0)]
NP = 4000
jR = ndi.gaussian_filter1d(rng.normal(0, 1, NP), 0.8) * 1.8
jE = ndi.gaussian_filter1d(rng.normal(0, 1, NP), 0.8) * 1.0
pageb = 1 + 0.07 * rng.normal(0, 1, NP)


def solid(qx, qy, z):
    k = np.clip(np.asarray(z).astype(np.int32), 0, NP - 1)
    s = qx < E + jE[k]
    for cx, cy, D in notches:
        rr = R + jR[k]
        s &= ~((((qx - cx) ** 2 + (qy - cy) ** 2) < rr * rr) & (np.asarray(z) < D))
    return s


def noise(sig, shape=(S, S), aniso=None):
    n = rng.normal(0, 1, shape).astype(np.float32)
    n = ndi.gaussian_filter(n, aniso if aniso else sig)
    return n / (n.std() + 1e-9)


Y, X = np.mgrid[0:S, 0:S].astype(np.float32) + 0.5
px, py = X.ravel(), Y.ravel()
n = px.size
typ = np.full(n, -1, np.int8)   # 0 top, 1 floor, 2 wall
th = np.zeros(n, np.float32)
nid = np.full(n, -1, np.int8)
s0 = solid(px, py, 0.0)
typ[s0] = 0
act = np.nonzero(~s0)[0]
dt, t = 0.25, 0.0
TMAX = max(d for *_, d in notches) + 3
while t < TMAX and act.size:
    t += dt
    s = solid(px[act] - t * V[0], py[act] - t * V[1], t)
    hit = act[s]
    if hit.size:
        pqx, pqy = px[hit] - (t - dt) * V[0], py[hit] - (t - dt) * V[1]
        sp = solid(pqx, pqy, t)
        fl = np.zeros(hit.size, bool)
        fid = np.full(hit.size, -1)
        for i, (cx, cy, D) in enumerate(notches):
            if t - dt < D <= t:
                m = sp & (((pqx - cx) ** 2 + (pqy - cy) ** 2) < (R + 4) ** 2)
                fl |= m
                fid[m] = i
        hf = hit[fl]
        typ[hf] = 1
        nid[hf] = fid[fl]
        th[hf] = np.array([notches[i][2] for i in fid[fl]], np.float32) if hf.size else 0
        hw = hit[~fl]
        lo = np.full(hw.size, t - dt, np.float32)
        hi = np.full(hw.size, t, np.float32)
        for _ in range(8):
            mid = (lo + hi) / 2
            sm = solid(px[hw] - mid * V[0], py[hw] - mid * V[1], mid)
            hi = np.where(sm, mid, hi)
            lo = np.where(sm, lo, mid)
        typ[hw] = 2
        th[hw] = hi
    act = act[~s]
typ[act] = 2
th[act] = (px[act] - E) / V[0]

typ = typ.reshape(S, S); th = th.reshape(S, S); nid = nid.reshape(S, S)
print("geometry done", flush=True)

# wall normals / which face
qx, qy = X - th * V[0], Y - th * V[1]
errs = [np.abs(np.hypot(qx - cx, qy - cy) - R) for cx, cy, _ in notches]
errE = np.abs(qx - E)
ecat = np.argmin(np.stack(errs + [errE]), 0)
wall = typ == 2
fore = wall & (ecat == len(notches))
NX = np.zeros((S, S), np.float32); NY = np.zeros_like(NX); NZ = np.ones_like(NX)
for i, (cx, cy, D) in enumerate(notches):
    m = wall & (ecat == i)
    d = np.hypot(cx - qx, cy - qy) + 1e-6
    NX[m] = ((cx - qx) / d)[m]; NY[m] = ((cy - qy) / d)[m]; NZ[m] = 0
NX[fore] = 1; NY[fore] = 0; NZ[fore] = 0

# ---------- textures ----------
paper = np.array([0.935, 0.893, 0.792], np.float32)
mott = 0.6 * noise(40) + 0.4 * noise(9)
fib = noise(None, aniso=(0.6, 5.0)) * 0.5 + noise(None, aniso=(5.0, 0.6)) * 0.5
grainH = noise(1.0) * 0.35 + noise(3.0) * 0.6 + fib * 0.25

alb = np.ones((S, S, 3), np.float32) * paper
alb *= (1 + 0.03 * mott + 0.018 * fib)[..., None]

# ghost show-through text on the top page
gt = Image.new("L", (S, S), 0)
gd = ImageDraw.Draw(gt)
xr = E - R - 110
for y in np.arange(-6, S, 31):
    x = 70
    while x < xr:
        w = rng.integers(18, 130)
        gd.rectangle([x, y, min(x + w, xr), y + 11], fill=255)
        x += w + rng.integers(9, 15)
ghost = ndi.gaussian_filter(np.asarray(gt, np.float32) / 255, 3.2)
top = typ == 0
alb[top] *= (1 - 0.045 * ghost[top])[:, None]

# red label + letter on the floors
red = np.array([0.79, 0.135, 0.105], np.float32)
floor = typ == 1
salt = (ndi.gaussian_filter(rng.random((S, S)).astype(np.float32), 0.9) > 0.6).astype(np.float32)
salt = ndi.gaussian_filter(salt, 0.6)
redc = red * (1 + 0.07 * mott[..., None] - 0.04 * noise(2)[..., None])
redc = redc * (1 - 0.3 * salt[..., None]) + paper * 0.3 * salt[..., None]

# letter mask in screen space on the main notch floor
cx, cy, D = notches[1]
lx, ly = cx + D * V[0] - 0.47 * R, cy + D * V[1]
font = ImageFont.truetype("C:/Windows/Fonts/CENTURY.TTF", 390)
li = Image.new("L", (S, S), 0)
ImageDraw.Draw(li).text((lx, ly), "D", font=font, fill=255, anchor="mm")
M = ndi.gaussian_filter(np.asarray(li, np.float32) / 255, 1.1)
# ink coverage: letterpress unevenness
cov = np.clip(0.9 + 0.08 * noise(2.5) + 0.04 * noise(12) - 0.12 * salt, 0, 1)
cream = np.array([0.955, 0.93, 0.855], np.float32)
a = (M * cov)[..., None]
squash = np.clip(ndi.gaussian_filter(M, 3.0) - M, 0, 1)[..., None]  # ink squeeze halo
labc = redc * (1 - 0.35 * squash) * (1 - a) + cream * a
alb[floor] = labc[floor]

# walls: stacked page edges
k = np.clip(th.astype(np.int32), 0, NP - 1)
fr = th - np.floor(th)
gap = 1 - 0.22 * np.exp(-((np.minimum(fr, 1 - fr)) / 0.16) ** 2)
edge = np.array([0.99, 0.94, 0.80], np.float32)
wcol = edge * (pageb[k] * gap * (1 + 0.04 * noise(1.5)))[..., None]
# sprinkled red fore-edge (only the original fore-edge face)
spr_src = (ndi.gaussian_filter(rng.random((1400, S)).astype(np.float32), 1.2))
spr_src = np.clip((spr_src - 0.575) * 30, 0, 1)
spr_src = ndi.gaussian_filter(spr_src, 0.8)
spr = ndi.map_coordinates(spr_src, [np.clip(th * 2.2, 0, 1399), np.mod(qy, S - 1)], order=1)
pink = np.array([0.985, 0.93, 0.90], np.float32)
spc = np.array([0.72, 0.17, 0.15], np.float32)
fcol = wcol * pink
fcol = fcol * (1 - spr[..., None]) + spc * spr[..., None]
alb[wall] = wcol[wall]
alb[fore] = fcol[fore]

# ---------- height / normals for flat surfaces ----------
H = grainH * 0.16
H += -4.5 * ndi.gaussian_filter(M, 3.0) * floor  # deboss
H += -0.6 * ndi.gaussian_filter(M, 1.0) * floor
gy, gx = np.gradient(H)
flat = top | floor
NX[flat] = -gx[flat]; NY[flat] = -gy[flat]; NZ[flat] = 1
nl = np.sqrt(NX ** 2 + NY ** 2 + NZ ** 2)
NX /= nl; NY /= nl; NZ /= nl

L = np.array([0.55, -0.45, 0.70]); L /= np.linalg.norm(L)
lam = np.clip(NX * L[0] + NY * L[1] + NZ * L[2], 0, 1)

# ---------- shadows + AO on floors ----------
SH = np.ones((S, S), np.float32)
AO = np.ones((S, S), np.float32)
ldir = L[:2] / np.linalg.norm(L[:2]); tanE = L[2] / np.linalg.norm(L[:2])
angs = np.linspace(0, 2 * np.pi, 10, endpoint=False)
for i, (cx, cy, D) in enumerate(notches):
    m = floor & (nid == i)
    if not m.any():
        continue
    fx, fy = X[m] - D * V[0], Y[m] - D * V[1]
    occ = np.zeros(fx.size, bool)
    for s in np.arange(1, D * TH / tanE + 2, 1.0):
        z = D - s * tanE / TH
        if z <= 0: break
        occ |= solid(fx + s * ldir[0], fy + s * ldir[1], np.float32(z))
    SH[m] = 1 - occ
    vis = np.zeros(fx.size, np.float32)
    for ang in angs:
        dx, dy = np.cos(ang), np.sin(ang)
        o = np.zeros(fx.size, bool)
        for tan_ in (0.45, 1.3):
            for s in np.arange(1, D * TH / tan_ + 2, 3.5):
                z = D - s * tan_ / TH
                if z <= 0: break
                o |= solid(fx + s * dx, fy + s * dy, np.float32(z))
            vis += 1 - o
    AO[m] = vis / (len(angs) * 2)
    print("notch", i, "shaded", flush=True)


def mblur(a, mask, sig):
    return ndi.gaussian_filter(a * mask, sig) / (ndi.gaussian_filter(mask.astype(np.float32), sig) + 1e-6)


fm = floor.astype(np.float32)
SH = np.where(floor, 0.25 + 0.75 * mblur(SH, fm, 7.0), 1)
AO = np.where(floor, mblur(AO, fm, 8.0), 1)
# walls darker deeper in the notch
for i, (cx, cy, D) in enumerate(notches):
    m = wall & (ecat == i)
    AO[m] = (1.05 - 0.35 * np.clip(th / D, 0, 1))[m]
up = wall & fore & (th < 60)
AO[fore] = 0.9

amb, dif = 0.42, 0.75
shade = amb * AO + dif * lam * SH
img = alb * shade[..., None]

# ---------- camera ----------
img = Image.fromarray((np.clip(img, 0, 1) ** (1 / 1.0) * 255).astype(np.uint8)).resize((1024, 1024), Image.LANCZOS)
f = np.asarray(img, np.float32) / 255
yy, xx = np.mgrid[0:1024, 0:1024] / 1023 - 0.5
vig = 1 - 0.22 * (xx ** 2 + yy ** 2) ** 1.2 * 4
f *= vig[..., None]
f += rng.normal(0, 0.008, f.shape)
f = np.clip(f, 0, 1)
Image.fromarray((f * 255).astype(np.uint8)).save(OUT)
print("saved", OUT)
