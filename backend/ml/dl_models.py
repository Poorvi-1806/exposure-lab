"""The neural network architectures (PyTorch). Each returns (logit, attention_weights)."""
from __future__ import annotations

import torch
from torch import nn


class AttentionPool(nn.Module):
    """Learns one score per position, softmaxes over real (non-padding) positions and returns the
    weighted average. The weights are what the app shows as 'words the model focused on'."""

    def __init__(self, dim):
        super().__init__()
        self.score = nn.Sequential(nn.Linear(dim, dim), nn.Tanh(), nn.Linear(dim, 1))

    def forward(self, h, mask):
        s = self.score(h).squeeze(-1).masked_fill(~mask, -1e9)
        a = torch.softmax(s, dim=-1)
        return (h * a.unsqueeze(-1)).sum(1), a


class TransformerBlock(nn.Module):
    def __init__(self, d, heads, ff, drop):
        super().__init__()
        self.att = nn.MultiheadAttention(d, heads, dropout=drop, batch_first=True)
        self.ff = nn.Sequential(nn.Linear(d, ff), nn.GELU(), nn.Dropout(drop), nn.Linear(ff, d))
        self.n1, self.n2, self.drop = nn.LayerNorm(d), nn.LayerNorm(d), nn.Dropout(drop)

    def forward(self, x, pad):
        a, _ = self.att(x, x, x, key_padding_mask=pad, need_weights=False)
        x = self.n1(x + self.drop(a))
        return self.n2(x + self.drop(self.ff(x)))


class SmsTransformer(nn.Module):
    """Small Transformer encoder (self-attention) over word tokens, trained from scratch."""

    def __init__(self, vocab_size, max_len, d=64, heads=4, layers=2, ff=128, drop=0.15):
        super().__init__()
        self.emb = nn.Embedding(vocab_size, d, padding_idx=0)
        self.pos = nn.Embedding(max_len, d)
        self.blocks = nn.ModuleList([TransformerBlock(d, heads, ff, drop) for _ in range(layers)])
        self.pool = AttentionPool(d)
        self.out = nn.Sequential(nn.Dropout(drop), nn.Linear(d, 1))

    def forward(self, x):
        mask = x != 0
        pos = torch.arange(x.shape[1], device=x.device).unsqueeze(0)
        h = self.emb(x) + self.pos(pos)
        for b in self.blocks:
            h = b(h, ~mask)
        v, a = self.pool(h, mask)
        return self.out(v).squeeze(-1), a


class SmsBiLSTM(nn.Module):
    """Bidirectional LSTM (reads the message forwards and backwards) with attention pooling."""

    def __init__(self, vocab_size, d=64, hidden=64, drop=0.3):
        super().__init__()
        self.emb = nn.Embedding(vocab_size, d, padding_idx=0)
        self.lstm = nn.LSTM(d, hidden, batch_first=True, bidirectional=True)
        self.pool = AttentionPool(2 * hidden)
        self.out = nn.Sequential(nn.Dropout(drop), nn.Linear(2 * hidden, 1))

    def forward(self, x):
        mask = x != 0
        h, _ = self.lstm(self.emb(x))
        v, a = self.pool(h, mask)
        return self.out(v).squeeze(-1), a


class CharCNN(nn.Module):
    """Character-level CNN over the website name: parallel convolutions of width 2-5 learn letter
    patterns (look-alike spellings, random strings, suspicious words) wherever they appear."""

    def __init__(self, vocab_size, d=32, filters=96, widths=(2, 3, 4, 5), drop=0.3):
        super().__init__()
        self.emb = nn.Embedding(vocab_size, d, padding_idx=0)
        self.convs = nn.ModuleList([nn.Conv1d(d, filters, w, padding="same") for w in widths])
        dim = filters * len(widths)
        self.pool = AttentionPool(dim)
        self.out = nn.Sequential(nn.Dropout(drop), nn.Linear(2 * dim, 64), nn.ReLU(), nn.Dropout(drop), nn.Linear(64, 1))

    def forward(self, x):
        mask = x != 0
        e = self.emb(x).transpose(1, 2)
        h = torch.cat([torch.relu(c(e)) for c in self.convs], dim=1).transpose(1, 2)
        att_vec, a = self.pool(h, mask)
        max_vec = h.masked_fill(~mask.unsqueeze(-1), 0).max(dim=1).values
        return self.out(torch.cat([att_vec, max_vec], dim=1)).squeeze(-1), a


class BreachMLP(nn.Module):
    """Feed-forward neural network over the 58 breach features (standardisation built in)."""

    def __init__(self, n_in, mean, std, hidden=(64, 32), drop=0.3):
        super().__init__()
        self.register_buffer("mean", torch.as_tensor(mean, dtype=torch.float32))
        self.register_buffer("std", torch.as_tensor(std, dtype=torch.float32))
        layers, prev = [], n_in
        for h in hidden:
            layers += [nn.Linear(prev, h), nn.ReLU(), nn.Dropout(drop)]
            prev = h
        self.net = nn.Sequential(*layers, nn.Linear(prev, 1))

    def forward(self, x):
        z = (x - self.mean) / self.std
        logit = self.net(z).squeeze(-1)
        return logit, torch.zeros_like(x[:, :1])   # no attention for tabular data


class SeedEnsemble(nn.Module):
    """Deep ensemble: the same network trained from several random starting points. Probabilities and
    attention weights are averaged, which makes predictions steadier than any single run."""

    def __init__(self, members):
        super().__init__()
        self.members = nn.ModuleList(members)

    def forward(self, x):
        outs = [m(x) for m in self.members]
        p = torch.stack([torch.sigmoid(o[0]) for o in outs]).mean(0).clamp(1e-6, 1 - 1e-6)
        att = torch.stack([o[1] for o in outs]).mean(0)
        return torch.log(p / (1 - p)), att
