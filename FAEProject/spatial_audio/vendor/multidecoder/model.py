"""Four-speaker inference for Junzhe Zhu's MultiDecoderDPRNN (Asteroid v0.7.0).

This subset uses the published encoder, DPRNN blocks and four-speaker decoder.
Parameter names match the checkpoint. Training, source counting and the other
decoder heads are unnecessary when the requested speaker count is known.
"""
import torch
from torch import nn
from torch.nn import functional as F


class GlobalNorm(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.gamma = nn.Parameter(torch.ones(channels))
        self.beta = nn.Parameter(torch.zeros(channels))

    def forward(self, x):
        dims = tuple(range(1, x.ndim))
        variance, mean = torch.var_mean(x, dim=dims, unbiased=False, keepdim=True)
        normalized = (x - mean) * torch.rsqrt(variance + 1e-8)
        return (normalized.transpose(1, -1) * self.gamma + self.beta).transpose(1, -1)


class DualPathBlock(nn.Module):
    def __init__(self, channels, hidden):
        super().__init__()
        for axis in ("intra", "inter"):
            recurrent = nn.Module()
            recurrent.rnn = nn.LSTM(channels, hidden, batch_first=True, bidirectional=True)
            setattr(self, axis + "_RNN", recurrent)
            setattr(self, axis + "_linear", nn.Linear(hidden * 2, channels))
            setattr(self, axis + "_norm", GlobalNorm(channels))

    def forward(self, chunks):
        batch, channels, width, count = chunks.shape
        within = chunks.permute(0, 3, 2, 1).reshape(batch * count, width, channels)
        within, _ = self.intra_RNN.rnn(within)
        within = self.intra_linear(within).reshape(batch, count, width, channels)
        chunks = chunks + self.intra_norm(within.permute(0, 3, 2, 1))
        across = chunks.permute(0, 2, 3, 1).reshape(batch * width, count, channels)
        across, _ = self.inter_RNN.rnn(across)
        across = self.inter_linear(across).reshape(batch, width, count, channels)
        return chunks + self.inter_norm(across.permute(0, 3, 1, 2))


class MultiDecoderDPRNN(nn.Module):
    def __init__(self, args):
        super().__init__()
        filters, channels = args["n_filters"], args["bn_chan"]
        self.stride = args["stride"]
        self.width, self.hop = args["chunk_size"], args["hop_size"]
        self.head_index = args["n_srcs"].index(4)
        kernel = args["kernel_size"]
        self.analysis = nn.Conv1d(1, filters, kernel, self.stride, bias=False)
        self.masker = nn.Module()
        self.masker.bottleneck = nn.Sequential(GlobalNorm(filters), nn.Conv1d(filters, channels, 1))
        self.masker.net = nn.Sequential(*[
            DualPathBlock(channels, args["hid_size"]) for _ in range(args["n_repeats"])
        ])
        self.first_out = nn.Sequential(nn.PReLU(), nn.Conv2d(channels, 4 * channels, 1))
        self.net_out = nn.Sequential(nn.Conv1d(channels, channels, 1), nn.Tanh())
        self.net_gate = nn.Sequential(nn.Conv1d(channels, channels, 1), nn.Sigmoid())
        self.mask_net = nn.Conv1d(channels, filters, 1, bias=False)
        self.synthesis = nn.ConvTranspose1d(filters, 1, kernel, self.stride, bias=False)

    def load_published_weights(self, state):
        head = f"decoder_select.decoders.{self.head_index}."
        weights = {}
        for name in self.state_dict():
            if name == "analysis.weight":
                source = "encoder.filterbank._filters"
            elif name == "synthesis.weight":
                source = head + "trans_conv.filterbank._filters"
            elif name.startswith("masker."):
                source = name
            else:
                source = head + name
            weights[name] = state[source]
        self.load_state_dict(weights)

    def forward(self, waveforms):
        encoded = self.analysis(waveforms.unsqueeze(1))
        batch, filters, frames = encoded.shape
        features = self.masker.bottleneck(encoded)
        channels = features.size(1)
        window = dict(kernel_size=(self.width, 1), stride=(self.hop, 1), padding=(self.width, 0))
        chunks = F.unfold(features.unsqueeze(-1), **window)
        chunks = self.masker.net(chunks.reshape(batch, channels, self.width, -1))
        masks = self.first_out(chunks).reshape(batch * 4, channels * self.width, -1)
        masks = F.fold(masks, (frames, 1), **window).squeeze(-1)
        masks = self.mask_net(self.net_out(masks) * self.net_gate(masks)).sigmoid()
        estimates = masks.reshape(batch, 4, filters, frames) * encoded.unsqueeze(1)
        return self.synthesis(estimates.reshape(batch * 4, filters, frames)).reshape(batch, 4, -1)
