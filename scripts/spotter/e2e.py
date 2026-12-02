"""Step 7, the frame model (in the manner of E2E-Spot, Hong et al. 2022): a 2D CNN on each picture of a 60 fps
clip, a bidirectional GRU over the pictures, and a "contact" score for each picture.

    python e2e.py <train film> <test film> [epochs=30]      (clips from clips.py; data in SPOT_WORK)

Input: each picture of a candidate clip as two 256 x 256 crops (far server at real 4K pixels, near server shrunk 4x).
The backbone is torchvision's RegNetY-400MF (BSD-3) with ImageNet weights, shared by both crops; the two feature
vectors of a picture are joined, then a 2-layer bidirectional GRU gives a score per picture.
Training clips: candidates with a label (stage 2 rules in verify.label): a serve gives its contact picture (and its
two neighbours at half weight) as the target; a checked non-serve has no target picture. Unchecked clips are left
out. A random run of LEN pictures of each clip is used each time (the clip holds about 71).
Test: every clip; the candidate's score is its best picture's score and the contact is that picture's time.
The weights stay in SPOT_WORK (never in the repository)."""
import json, os, sys, time
import numpy as np
import torch, torch.nn as nn, torch.nn.functional as Fn
import stage1 as S
import verify as V

LEN, BATCH = 48, 4
DEV = 'mps' if torch.backends.mps.is_available() else 'cpu'
MEAN = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1) * 255
STD = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1) * 255


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        import torchvision
        b = torchvision.models.regnet_y_400mf(weights='IMAGENET1K_V2')
        self.cnn = nn.Sequential(b.stem, b.trunk_output, nn.AdaptiveAvgPool2d(1), nn.Flatten())   # 440
        self.gru = nn.GRU(880, 192, num_layers=2, batch_first=True, bidirectional=True, dropout=0.1)
        self.out = nn.Linear(384, 1)

    def forward(self, x):                      # x: B, T, 256, 512, 3 uint8
        B, T = x.shape[:2]
        x = x.reshape(B * T, 256, 2, 256, 3).permute(0, 2, 4, 1, 3).reshape(B * T * 2, 3, 256, 256).float()
        x = (x - MEAN.to(x.device)) / STD.to(x.device)
        f = self.cnn(x).reshape(B, T, 880)
        h, _ = self.gru(f)
        return self.out(h).squeeze(-1)         # B, T logits


def load(film):
    """[(clip path, times, ('serve', contact) | ('no', None) | (None, None))] in candidate order."""
    d = f'{S.WORK}/spotter/clips-{film}'; idx = json.load(open(f'{d}/index.json'))
    Y = V.label([r['cand'] for r in idx], S.labels(film))
    return [(f"{d}/{r['n']}.npy", np.array(r['times']), y) for r, y in zip(idx, Y)]


def target(times, y):
    w = np.zeros(len(times), np.float32)
    if y[0] == 'serve':
        j = int(np.argmin(abs(times - y[1])))
        if abs(times[j] - y[1]) < 0.03:
            w[j] = 1.0
            if j > 0: w[j - 1] = 0.5
            if j + 1 < len(w): w[j + 1] = 0.5
    return w


def batch(items, rng, train=True):
    X, Yt = [], []
    for path, times, y in items:
        a = np.load(path, mmap_mode='r'); n = len(a)
        s = rng.integers(0, max(1, n - LEN + 1)) if train else 0
        x = np.array(a[s:s + LEN]); t = target(times, y)[s:s + LEN]
        if len(x) < LEN: x = np.concatenate([x, np.zeros((LEN - len(x),) + x.shape[1:], np.uint8)]); t = np.pad(t, (0, LEN - len(t)))
        if train and rng.random() < 0.5: x = x[:, :, ::-1].copy()
        X.append(x); Yt.append(t)
    return torch.from_numpy(np.stack(X)), torch.from_numpy(np.stack(Yt))


def main():
    tr, te = sys.argv[1], sys.argv[2]; epochs = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    rng = np.random.default_rng(0); torch.manual_seed(0)
    D = [z for f in tr.split('+') for z in load(f) if z[2][0] is not None and os.path.exists(z[0])]
    D = [z for z in D if z[2][0] == 'no' or target(z[1], z[2]).max() > 0]
    print(len(D), 'training clips:', sum(z[2][0] == 'serve' for z in D), 'serves', flush=True)
    net = Net().to(DEV); opt = torch.optim.AdamW(net.parameters(), lr=3e-4, weight_decay=1e-4)
    steps = epochs * (len(D) // BATCH); sch = torch.optim.lr_scheduler.OneCycleLR(opt, 3e-4, total_steps=steps)
    t0 = time.time(); k = 0
    for ep in range(epochs):
        net.train(); order = rng.permutation(len(D)); tot = 0.0
        for b in range(len(D) // BATCH):
            x, y = batch([D[i] for i in order[b * BATCH:(b + 1) * BATCH]], rng)
            x, y = x.to(DEV), y.to(DEV)
            lg = net(x); wt = 1 + 40 * y
            loss = (Fn.binary_cross_entropy_with_logits(lg, (y > 0.75).float() * 1.0 + (y == 0.5).float() * 0.5, reduction='none') * wt).mean()
            opt.zero_grad(); loss.backward(); opt.step(); sch.step(); tot += float(loss); k += 1
        print(f'epoch {ep} loss {tot / max(1, len(D) // BATCH):.4f}  {time.time() - t0:.0f} s', flush=True)
    torch.save(net.state_dict(), f'{S.WORK}/spotter/e2e-{tr}.pt')
    test(net, tr, te)


@torch.no_grad()
def test(net, tr, te):
    net.eval(); T = load(te); res, Y = [], []
    for path, times, y in T:
        if not os.path.exists(path): continue
        a = torch.from_numpy(np.array(np.load(path, mmap_mode='r')))[None].to(DEV)
        p = torch.sigmoid(net(a))[0].cpu().numpy(); j = int(np.argmax(p))
        res.append((float(np.mean(times)), float(p[j]), float(times[j]))); Y.append(y)
    json.dump([dict(cand=c, score=s, t=t, truth=v, contact=cc) for (c, s, t), (v, cc) in zip(res, Y)],
              open(f'{S.WORK}/spotter/e2e-{tr}-to-{te}.json', 'w'))
    V.report(res, Y, S.labels(te), tr, te)


if __name__ == '__main__':
    main()
