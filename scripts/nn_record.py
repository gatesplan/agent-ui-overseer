"""PyTorch 모델을 샘플 입력으로 한 번 실행해, 신경망 패널이 그릴 도면을 프로젝트의 nnview/ 에 남긴다.

이 파일 하나만 있으면 된다. 모델이 도는 파이썬(torch 가 있는 환경)에서 쓴다.

    import sys
    sys.path.insert(0, r"<이 파일이 있는 폴더>")
    from nn_record import record

    record(model, x, mask, name="판단 망", note="한 줄 설명", root=r"<프로젝트 폴더>")

- 도면 하나가 파일 하나다: <root>/nnview/<name>.json. 같은 이름으로 다시 부르면 덮어쓴다. git 으로 추적한다
- 입력은 모양만 맞으면 아무 값이나 된다. 첫 축은 배치로 보고 도면에서 뺀다
- 모델 구조를 바꾸면 다시 부른다. 패널은 파일이 바뀌면 다시 그린다
- 파일은 손으로 고치지 않는다

기록 방식
- torch 의 층(Linear, Conv1d, LSTM 등)은 블록 하나, 자식이 있거나 직접 짠 모듈은 묶음이 된다. 직접 짠 forward 안의 연산도 블록이 된다
- 유닛은 채널(특징) 축이다. 보통 마지막 축이고 convolution 에서는 배치 다음 축이다. 축만 바꾸는 연산은 블록으로 남기지 않는다
- 유닛을 자르거나 이어 붙이는 연산은 블록으로 남기지 않고, 어느 유닛이 어디로 가는지만 선에 남긴다
- 앞에만 padding 을 두는 convolution 은 CausalConv 로 적는다
- 가중치와 상수는 블록으로 남기지 않고, 그것을 쓰는 연산의 이름에 적는다
"""
from __future__ import annotations

import inspect
import json
import os
import re
from pathlib import Path

import torch
from torch import nn
from torch.overrides import TorchFunctionMode

VERSION = 1
FOLDER = "nnview"

# 분류표 ----------------------------------------------------------------------

# torch.nn 에 있지만 속을 펴서 묶음으로 두는 것
CONTAINERS = {"Sequential", "ModuleList", "ModuleDict", "Transformer", "TransformerEncoder", "TransformerDecoder",
              "TransformerEncoderLayer", "TransformerDecoderLayer"}
ACT_FUNCS = {
    "relu": "ReLU", "leaky_relu": "LeakyReLU", "tanh": "tanh", "sigmoid": "sigmoid", "gelu": "GELU", "silu": "SiLU",
    "elu": "ELU", "selu": "SELU", "softplus": "softplus", "softmax": "softmax", "log_softmax": "log_softmax", "mish": "Mish",
    "hardtanh": "hardtanh", "relu6": "ReLU6", "prelu": "PReLU", "softsign": "softsign", "hardswish": "Hardswish",
}
ACT_MODULES = {
    "Tanh": "tanh", "Sigmoid": "sigmoid", "Softmax": "softmax", "LogSoftmax": "log_softmax", "Softplus": "softplus",
    "Hardtanh": "hardtanh", "Softsign": "softsign",
}
ACT_PLAIN = {"ReLU", "LeakyReLU", "GELU", "SiLU", "ELU", "SELU", "Mish", "ReLU6", "PReLU", "Hardswish", "CELU", "GLU"}
NORM_FUNCS = {"layer_norm": "LayerNorm", "rms_norm": "RMSNorm", "batch_norm": "BatchNorm", "group_norm": "GroupNorm",
              "instance_norm": "InstanceNorm", "normalize": "L2 normalize"}
CALC = {
    "add": "+", "sub": "−", "subtract": "−", "mul": "×", "multiply": "×", "div": "÷", "divide": "÷", "true_divide": "÷", "truediv": "÷",
    "iadd": "+", "isub": "−", "imul": "×", "itruediv": "÷", "idiv": "÷",
    "radd": "+", "rmul": "×", "rsub": "−", "rtruediv": "÷", "rdiv": "÷",
}
REVERSED = {"rsub", "rtruediv", "rdiv"}
IDENTITY = {"contiguous", "clone", "detach", "float", "double", "half", "bfloat16", "to", "type", "cpu", "cuda", "requires_grad",
            "data", "nan_to_num", "alias", "type_as"}
AXIS_MOVES = {"permute", "transpose", "movedim", "moveaxis", "swapaxes", "swapdims", "t", "T", "mT"}
RESHAPES = {"reshape", "view", "flatten", "squeeze", "unsqueeze", "unflatten", "view_as", "reshape_as"}
EXPANDS = {"expand", "expand_as", "repeat", "broadcast_to", "tile", "repeat_interleave"}
REDUCES = {"sum", "mean", "max", "min", "amax", "amin", "prod", "std", "var", "median", "logsumexp", "norm", "any", "all", "argmax", "argmin"}
CONVS = {"conv1d": (1, False), "conv2d": (2, False), "conv3d": (3, False),
         "conv_transpose1d": (1, True), "conv_transpose2d": (2, True), "conv_transpose3d": (3, True)}
POOLS = re.compile(r"^(Adaptive|Fractional)?(Max|Avg|LP)Pool")


# 작은 도구 --------------------------------------------------------------------

def _dims(sizes) -> str:
    sizes = list(sizes)
    return "×".join(str(d) for d in sizes) if sizes else "1"


def _num(v) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


# 3 → "3", (3, 3) 이 한 축이면 "3", 여러 축이면 "3×3"
def _axes(v, nd: int) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, (tuple, list)):
        v = list(v)
        return str(v[0]) if nd == 1 else "×".join(str(q) for q in (v if len(v) == nd else v * nd))
    return "×".join([str(v)] * nd)


def _name_of(func) -> str:
    name = getattr(func, "__name__", str(func))
    if name == "__get__":
        return getattr(getattr(func, "__self__", None), "__name__", name)
    if name in ("__getitem__", "__setitem__"):
        return name
    return name.strip("_")


# 인자 속의 텐서를 (이름, 텐서) 로 꺼낸다. 묶음 안까지 편다
def _tensors(obj, prefix="") -> list:
    if isinstance(obj, torch.Tensor):
        return [(prefix, obj)]
    if isinstance(obj, dict):
        items = obj.items()
    elif isinstance(obj, (list, tuple)):
        items = enumerate(obj)
    else:
        return []
    out = []
    for k, v in items:
        key = f"{prefix}[{k}]" if isinstance(obj, (list, tuple)) else (f"{prefix}.{k}" if prefix else str(k))
        out.extend(_tensors(v, key))
    return out


# 마지막 축 앞의 축들은 그대로 두고 유닛 축을 맨 뒤로 옮긴 모양. 배치 축은 뺀다
def _shape(t: torch.Tensor, axis) -> str:
    dims = list(t.shape)
    if axis is not None and 0 < axis < len(dims) - 1:
        dims.append(dims.pop(axis))
    return _dims(dims[1:])


def _width(t: torch.Tensor, axis) -> int:
    return int(t.shape[axis]) if axis is not None and t.dim() >= 2 else 1


# 텐서의 유닛이 어디서 왔는지. segs: [(노드, 포트, 시작, 끝)], axis: 유닛 축(None 이면 값 하나), sure: 축을 아는지 짐작인지
class _Info:
    __slots__ = ("segs", "axis", "sure")

    def __init__(self, segs, axis, sure=True):
        self.segs, self.axis, self.sure = list(segs), axis, sure


# 기록기 ------------------------------------------------------------------------

class _Mode(TorchFunctionMode):
    def __init__(self, tracer):
        super().__init__()
        self.tracer = tracer

    def __torch_function__(self, func, types, args=(), kwargs=None):
        kwargs = kwargs or {}
        out = func(*args, **kwargs)
        tr = self.tracer
        if tr.scopes and tr.leaf_depth == 0 and not tr.busy:
            tr.busy = True
            try:
                tr.func(func, args, kwargs, out)
            except Exception as e:   # 기록 실패가 모델 실행을 막지 않게 한다
                tr.warnings.append(f"{_name_of(func)}: {type(e).__name__}: {e}")
            finally:
                tr.busy = False
        return out


class _Tracer:
    def __init__(self, model: nn.Module):
        self.model = model
        self.nodes: list[dict] = []
        self.edges: list[dict] = []
        self.groups: dict[str, dict] = {}
        self.info: dict[int, _Info] = {}
        self.stacks: dict[int, dict] = {}       # 아직 블록으로 남기지 않은 stack: 바로 펴면 이어 붙인 것과 같다
        self.const: dict[int, str] = {}         # 입력과 무관한 텐서(가중치에서 나온 값 포함)의 이름
        self.const_nodes: dict[tuple, int] = {}
        self.keep: list = []                     # 텐서를 살려 둬 id 가 재사용되지 않게 한다
        self.scopes: list[dict] = []             # 실행 중인 묶음: {path, override}
        self.frames: list[str] = []
        self.leaf_inputs: list = []
        self.leaf_depth = 0
        self.busy = False
        self.warnings: list[str] = []
        self.mod_names = {id(m): n for n, m in model.named_modules()}
        for n, p in list(model.named_parameters()) + list(model.named_buffers()):
            self.const[id(p)] = n.split(".")[-1]
        self.calls: dict[str, int] = {}

    # 그래프 쓰기 ---------------------------------------------------------------

    @property
    def scope(self) -> str:
        return self.scopes[-1]["path"] if self.scopes else ""

    def node(self, type_, title, scope=None, **extra) -> dict:
        n = {"id": len(self.nodes), "scope": self.scope if scope is None else scope, "type": type_, "title": title, "ins": [], "outs": []}
        n.update({k: v for k, v in extra.items() if v not in (None, "", [], {})})
        self.nodes.append(n)
        return n

    def feed(self, n: dict, name: str, t: torch.Tensor, info: _Info | None = None):
        info = info or self.find(t)
        k, off = len(n["ins"]), 0
        for s, sg, a, b in info.segs:
            self.edges.append({"s": s, "sg": sg, "s0": a, "s1": b, "d": n["id"], "dg": k, "d0": off, "d1": off + b - a})
            off += b - a
        n["ins"].append({"name": name, "w": off, "shape": _shape(t, info.axis)})

    def emit(self, n: dict, name: str, t: torch.Tensor, axis, sure=True):
        w = _width(t, axis)
        n["outs"].append({"name": name, "w": w, "shape": _shape(t, axis)})
        self.put(t, _Info([(n["id"], len(n["outs"]) - 1, 0, w)], axis, sure))

    def put(self, t: torch.Tensor, info: _Info):
        self.info[id(t)] = info
        # 묶음 안에서 입력 텐서를 제자리에서 바꾸면 묶음 입력이 아니라 바뀐 값을 가리켜야 한다
        for sc in self.scopes:
            if id(t) in sc["override"] and sc is self.scopes[-1]:
                sc["override"][id(t)] = info
        self.const.pop(id(t), None)
        self.stacks.pop(id(t), None)
        self.keep.append(t)

    def known(self, t: torch.Tensor) -> bool:
        key = id(t)
        return key in self.info or key in self.stacks or any(key in sc["override"] for sc in self.scopes)

    def find(self, t: torch.Tensor) -> _Info:
        key = id(t)
        for sc in reversed(self.scopes):
            if key in sc["override"]:
                return sc["override"][key]
        if key in self.info:
            return self.info[key]
        if key in self.stacks:
            return self.settle_stack(t)
        # 입력과 무관한 텐서가 층의 입력으로 들어온다(학습하는 query 같은 것). 이때만 출발점 블록을 둔다
        ck = (key, self.scope)
        axis = t.dim() - 1 if t.dim() >= 2 else None
        if ck not in self.const_nodes:
            n = self.node("const", self.const.get(key) or "상수")
            n["outs"].append({"name": "", "w": _width(t, axis), "shape": _shape(t, axis)})
            self.const_nodes[ck] = n["id"]
            self.keep.append(t)
        return _Info([(self.const_nodes[ck], 0, 0, _width(t, axis))], axis)

    # 층이 바라는 유닛 축(want)에 맞춘다. 축을 짐작만 하던 입력이면 그 입력의 유닛을 고쳐 적고, 아는 축과 다르면 transpose 블록을 둔다
    def need(self, t: torch.Tensor, want) -> _Info:
        info = self.find(t)
        want = None if want is None else want % t.dim()
        if t.dim() < 2 or info.axis == want:
            return info
        if not info.sure:
            self.retag(t, want)
            return self.find(t)
        if info.axis is None and t.shape[want] == 1:
            return _Info(info.segs, want)
        n = self.node("shape", "transpose")
        self.feed(n, "", t, info)
        before = n["ins"][0]["shape"]
        w = _width(t, want)
        n["outs"].append({"name": "", "w": w, "shape": _shape(t, want)})
        n["a"], n["b"] = before, n["outs"][0]["shape"]
        fixed = _Info([(n["id"], 0, 0, w)], want)
        self.put(t, fixed)
        return fixed

    def retag(self, t: torch.Tensor, want):
        w, shape = _width(t, want), _shape(t, want)
        tables = [self.info] + [sc["override"] for sc in self.scopes]
        for table in tables:
            info = table.get(id(t))
            if info is None:
                continue
            info.axis, info.sure = want, True
            if len(info.segs) != 1:
                continue
            s, sg, _, _ = info.segs[0]
            info.segs = [(s, sg, 0, w)]
            port = self.nodes[s]["outs"][sg]
            port["w"], port["shape"] = w, shape
            if self.nodes[s]["type"] == "gin":
                self.nodes[s]["ins"][sg].update(w=w, shape=shape)
            for e in self.edges:
                if e["s"] == s and e["sg"] == sg:
                    e["s0"], e["s1"], e["d1"] = 0, w, e["d0"] + w

    def settle_stack(self, t) -> _Info:
        st = self.stacks.pop(id(t))
        n = self.node("op", "stack", scope=st["scope"])
        for x in st["items"]:
            self.feed(n, "", x)
        n["sub"] = f"{n['ins'][0]['shape']} → {_shape(t, t.dim() - 1)}"
        self.emit(n, "", t, t.dim() - 1)
        return self.info[id(t)]

    # 모듈 hook ------------------------------------------------------------------

    @staticmethod
    def is_leaf(m: nn.Module) -> bool:
        return type(m).__module__.startswith("torch.nn") and type(m).__name__ not in CONTAINERS and not isinstance(m, _Wrap)

    def bind(self, module, args, kwargs) -> list:
        target = getattr(module, "_nn_inner", module)
        try:
            pairs = list(inspect.signature(target.forward).bind(*args, **kwargs).arguments.items())
        except Exception:
            pairs = [(f"x{i}", a) for i, a in enumerate(args)] + list(kwargs.items())
        out, seen = [], set()
        for name, val in pairs:
            for nm, t in _tensors(val, name):
                if id(t) not in seen:      # self-attention 처럼 같은 텐서를 여러 번 넣으면 선 하나로 둔다
                    seen.add(id(t))
                    out.append((nm, t))
        return out

    def before(self, module, args, kwargs):
        if self.busy:
            return
        self.busy = True
        try:
            if self.leaf_depth > 0 or (not self.scopes and module is not self.model):
                self.frames.append("skip")
                return
            ins = self.bind(module, args, kwargs)
            if self.is_leaf(module):
                self.frames.append("leaf")
                self.leaf_inputs.append(ins)
                self.leaf_depth += 1
                return
            path = self.mod_names.get(id(module), "?")
            n = self.calls.get(path, 0) + 1
            self.calls[path] = n
            gpath = path if n == 1 else f"{path}#{n}"
            root = not self.scopes
            infos = []
            for _, t in ins:
                if root:
                    infos.append(_Info([], t.dim() - 1 if t.dim() >= 2 else None, False))
                else:
                    infos.append(self.find(t))
            gin = self.node("gin", "", scope=gpath)
            override = {}
            for k, ((name, t), info) in enumerate(zip(ins, infos)):
                w = _width(t, info.axis)
                if root:
                    gin["ins"].append({"name": name, "w": w, "shape": _shape(t, info.axis)})
                else:
                    self.feed(gin, name, t, info)
                    w = gin["ins"][-1]["w"]
                gin["outs"].append({"name": name, "w": w, "shape": gin["ins"][-1]["shape"]})
                override[id(t)] = _Info([(gin["id"], k, 0, w)], info.axis, info.sure)
                self.keep.append(t)
            cls = type(getattr(module, "_nn_inner", module))
            own = not any(True for _ in module.children())
            self.groups[gpath] = {
                "cls": cls.__name__, "name": path.split(".")[-1] if path else cls.__name__, "parent": None if root else self.scope,
                "params": sum(p.numel() for p in module.parameters()), "gin": gin["id"], "gout": None,
                "container": cls.__module__.startswith("torch.nn") and cls.__name__ in ("Sequential", "ModuleList", "ModuleDict"),
                "own": own and not root, "desc": _describe(module) if own else "",
            }
            self.scopes.append({"path": gpath, "override": override})
            self.frames.append("group")
        finally:
            self.busy = False

    def after(self, module, args, kwargs, output):
        if self.busy:
            return
        self.busy = True
        try:
            frame = self.frames.pop()
            if frame == "skip":
                return
            outs = _tensors(output)
            if frame == "leaf":
                self.leaf_depth -= 1
                self.layer(module, self.leaf_inputs.pop(), [t for _, t in outs])
                return
            sc = self.scopes[-1]
            gout = self.node("gout", "", scope=sc["path"])
            infos = []
            for nm, t in outs:
                info = self.find(t)
                self.feed(gout, nm if len(outs) > 1 else "", t, info)
                gout["outs"].append(dict(gout["ins"][-1]))
                infos.append((info.axis, info.sure))
            self.groups[sc["path"]]["gout"] = gout["id"]
            self.scopes.pop()
            for k, ((_, t), (axis, sure)) in enumerate(zip(outs, infos)):
                self.put(t, _Info([(gout["id"], k, 0, gout["outs"][k]["w"])], axis, sure))
        finally:
            self.busy = False

    # torch 의 층 하나 ------------------------------------------------------------

    def layer(self, m: nn.Module, ins: list, outs: list):
        cls = type(m).__name__.replace("Parametrized", "")
        x, o = (ins[0][1], outs[0]) if ins and outs else (None, None)
        if x is None:
            return
        common = {"path": self.mod_names.get(id(m), ""), "params": sum(p.numel() for p in m.parameters())}
        if cls == "Identity":
            self.put(o, self.find(x))
        elif cls in ("Flatten", "Unflatten"):
            self.reshape(cls.lower(), x, o)
        elif isinstance(m, nn.Linear):
            self.linear(x, o, m.in_features, m.out_features, m.bias is not None, **common)
        elif isinstance(m, nn.modules.conv._ConvNd):
            self.conv(x, o, m.kernel_size, m.stride, m.padding, m.dilation, m.groups, m.in_channels, m.out_channels, m.bias is not None,
                      len(m.kernel_size), m.transposed, **common)
        elif isinstance(m, nn.Embedding):
            self.embedding(x, o, m.num_embeddings, m.embedding_dim, **common)
        elif isinstance(m, nn.RNNBase):
            both = 2 if m.bidirectional else 1
            n = self.node("rnn", cls, din=m.input_size, dout=m.hidden_size * both, bias=bool(m.bias), hidden=m.hidden_size,
                          cells=[["layers", str(m.num_layers), 0], ["bidirectional", str(m.bidirectional), 0 if m.bidirectional else 1]], **common)
            for i, (_, t) in enumerate(ins):
                self.feed(n, "" if i == 0 else ("h", "c")[min(i - 1, 1)], t, self.need(t, -1))
            for name, t in zip(("", "h", "c"), outs):
                self.emit(n, name, t, t.dim() - 1)
        elif isinstance(m, nn.MultiheadAttention):
            n = self.node("attn", cls, din=m.embed_dim, dout=m.embed_dim, bias=m.in_proj_bias is not None,
                          cells=[["heads", str(m.num_heads), 0], ["head dim", str(m.head_dim), 0]], **common)
            for i, (nm, t) in enumerate(ins):
                self.feed(n, nm if len(ins) > 1 else "", t, self.need(t, -1))
            self.emit(n, "", o, o.dim() - 1)
            for t in outs[1:]:
                self.emit(n, "weights", t, t.dim() - 1)
        elif "Norm" in cls:
            title = re.sub(r"\d+d$", "", cls)
            if title == "GroupNorm":
                title += f"({m.num_groups})"
            self.norm(title, x, o, any(True for _ in m.parameters()), getattr(m, "bias", None) is not None, **common)
        elif "Dropout" in cls:
            self.plain("drop", f"Dropout({m.p:g})", x, o, **common)
        elif cls in ACT_MODULES or cls in ACT_PLAIN:
            title = ACT_MODULES.get(cls, cls)
            if cls == "LeakyReLU" and m.negative_slope != 0.01:
                title += f"({m.negative_slope:g})"
            self.plain("act", title, x, o, **common)
        elif re.match(r"^(Zero|Constant)Pad\dd$", cls):
            self.pad(x, o, m.padding)
        elif POOLS.match(cls) or cls in ("Upsample", "PixelShuffle", "PixelUnshuffle"):
            size = getattr(m, "kernel_size", None)
            info = self.need(x, 1)
            self.shaped(cls + (f" {_axes(size, 1 if not isinstance(size, tuple) else len(size))}" if size else ""), x, info, o, 1, True, **common)
        else:
            n = self.node("mod", cls, info=_describe(m), **common)
            infos = [(nm, t, self.find(t)) for nm, t in ins]
            for nm, t, info in infos:
                self.feed(n, nm if len(ins) > 1 else "", t, info)
            for j, t in enumerate(outs):
                axis = infos[0][2].axis if t.dim() == x.dim() else (t.dim() - 1 if t.dim() >= 2 else None)
                self.emit(n, "" if len(outs) == 1 else f"[{j}]", t, axis, False)
            n["sub"] = f"{', '.join(p['shape'] for p in n['ins'])} → {', '.join(p['shape'] for p in n['outs'])}"

    def linear(self, x, o, din, dout, bias, **kw):
        info = self.need(x, -1)
        n = self.node("linear", "Linear", din=din, dout=dout, bias=bias, **kw)
        self.feed(n, "", x, info)
        self.emit(n, "", o, o.dim() - 1)

    def conv(self, x, o, kernel, stride, padding, dilation, groups, din, dout, bias, nd, transposed, **kw):
        info = self.need(x, 1)
        if x.dim() == nd + 1:      # 배치 축 없이 넣은 경우는 기록하지 않는 모양이라 그대로 둔다
            self.warnings.append("convolution 입력에 배치 축이 없다")
        cells = [["kernel", _axes(kernel, nd), 0]]
        for name, v, plain in (("stride", stride, 1), ("dilation", dilation, 1), ("padding", padding, 0)):
            text = _axes(v, nd)
            cells.append([name, text, 1 if text == _axes(plain, nd) else 0])
        if groups != 1:
            cells.append(["groups", str(groups), 0])
        n = self.node("tconv" if transposed else "conv", f"Conv{'Transpose' if transposed else ''}{nd}d", din=din, dout=dout, bias=bias, cells=cells,
                      size=[list(x.shape[2:]), list(o.shape[2:])], **kw)
        if groups != 1:
            n["groups"] = groups
        self.feed(n, "", x, info)
        self.emit(n, "", o, 1)

    def embedding(self, x, o, num, dim, **kw):
        info = self.need(x, None) if x.dim() >= 2 else self.find(x)
        n = self.node("emb", "Embedding", din=num, dout=dim, **kw)
        self.feed(n, "", x, info)
        self.emit(n, "", o, o.dim() - 1)

    def norm(self, title, x, o, affine, bias, **kw):
        channel = title.startswith(("BatchNorm", "GroupNorm", "InstanceNorm")) and x.dim() >= 2
        info = self.need(x, 1 if channel else -1)
        n = self.node("norm", title, affine=affine, bias=bias, **kw)
        self.feed(n, "", x, info)
        self.emit(n, "", o, info.axis)

    # 모양이 그대로인 층(activation, dropout)
    def plain(self, type_, title, x, o, **kw):
        info = self.find(x)
        n = self.node(type_, title, **kw)
        self.feed(n, "", x, info)
        self.emit(n, "", o, info.axis if o.dim() == x.dim() else o.dim() - 1, info.sure)

    # 모양을 바꾸는 연산: 앞 모양 -이름-> 뒤 모양
    def shaped(self, title, x, info, o, axis, sure=True, **kw):
        n = self.node("shape", title, **kw)
        self.feed(n, "", x, info)
        self.emit(n, "", o, axis if o.dim() >= 2 else None, sure)
        n["a"], n["b"] = n["ins"][0]["shape"], n["outs"][0]["shape"]
        return n

    # torch 연산 하나 ---------------------------------------------------------------

    def func(self, func, args, kwargs, out):
        name = _name_of(func)
        if name == "__setitem__":
            self.assign(args)
            return
        outs = [t for _, t in _tensors(out)]
        if not outs:
            return
        given = _tensors(list(args)) + _tensors(kwargs)
        live = [(nm, t) for nm, t in given if self.known(t)]
        fixed = [t for _, t in given if not self.known(t)]
        if not live:
            # 입력과 무관한 계산(가중치끼리, 새로 만든 텐서). 이름만 이어받는다
            label = next((self.const[id(t)] for t in fixed if self.const.get(id(t))), "")
            for o in outs:
                if not self.known(o):
                    self.const[id(o)] = label
                    self.keep.append(o)
            return
        o = outs[0]
        x = args[0] if args and isinstance(args[0], torch.Tensor) else live[0][1]
        first = self.known(x)
        if len(outs) == 1 and first:
            if name in IDENTITY and o.shape == x.shape:
                self.put(o, self.find(x))
                return
            if name in AXIS_MOVES:
                self.move_axes(func, name, x, args, kwargs, o)
                return
            if name == "__getitem__" and self.pick(x, args[1], o):
                return
            if name in RESHAPES:
                self.reshape(name, x, o)
                return
            if name in EXPANDS:
                info = self.find(x)
                if o.shape == x.shape:
                    self.put(o, info)
                else:
                    self.shaped("expand" if name.startswith("expand") else name, x, info, o, None if info.axis is None else o.dim() - x.dim() + info.axis, info.sure)
                return
            if name == "pad":
                self.pad(x, o, args[1] if len(args) > 1 else kwargs["pad"])
                return
        if name in ("cat", "concat", "concatenate") and self.concat(args, kwargs, o):
            return
        if name == "stack" and self.stack(args, kwargs, o):
            return
        if name in ("chunk", "split", "tensor_split", "split_with_sizes", "unbind") and first and self.split(name, x, args, kwargs, outs):
            return
        if name in REDUCES and first and len(live) == 1 and o.numel() < x.numel():
            self.reduce(name, x, args, kwargs, outs)
            return
        if name in CONVS and first:
            self.conv_func(name, x, args, kwargs, o)
            return
        if name == "linear" and first:
            w = args[1] if len(args) > 1 else kwargs["weight"]
            b = args[2] if len(args) > 2 else kwargs.get("bias")
            self.linear(x, o, w.shape[-1], w.shape[0], b is not None, params=w.numel() + (b.numel() if b is not None else 0))
            return
        if name == "embedding":
            idx, w = live[0][1], next((t for t in fixed if t.dim() == 2), None)
            if w is not None:
                self.embedding(idx, o, w.shape[0], w.shape[1], params=w.numel())
                return
        if name in ACT_FUNCS and first:
            title = ACT_FUNCS[name]
            slope = args[1] if len(args) > 1 else kwargs.get("negative_slope", 0.01)
            if name == "leaky_relu" and slope != 0.01:
                title += f"({slope:g})"
            self.plain("act", title, x, o)
            return
        if name in NORM_FUNCS and first:
            title = NORM_FUNCS[name]
            self.norm(title, x, o, bool(fixed) and name != "normalize", len(fixed) > 1)
            return
        if "dropout" in name and first:
            p = args[1] if len(args) > 1 else kwargs.get("p", 0.5)
            self.plain("drop", f"Dropout({p:g})", x, o)
            return
        if name in CALC:
            self.calc(name, args, kwargs, live, fixed, o)
            return
        self.other(name, args, live, fixed, outs)

    def assign(self, args):
        target, value = args[0], args[2] if len(args) > 2 else None
        if not self.known(target) and not (isinstance(value, torch.Tensor) and self.known(value)):
            return
        n = self.node("op", "[…] =")
        axis = target.dim() - 1 if target.dim() >= 2 else None
        if self.known(target):
            axis = self.find(target).axis
            self.feed(n, "", target)
        if isinstance(value, torch.Tensor) and self.known(value):
            self.feed(n, "값", value)
        self.emit(n, "", target, axis)

    def move_axes(self, func, name, x, args, kwargs, o):
        info = self.find(x)
        if info.axis is None or x.dim() < 2:
            self.put(o, info)
            return
        # 축마다 크기가 다른 빈 텐서에 같은 연산을 해 보면 축이 어디로 갔는지 알 수 있다
        probe = func(torch.empty([i + 2 for i in range(x.dim())]), *args[1:], **kwargs)
        self.put(o, _Info(info.segs, [d - 2 for d in probe.shape].index(info.axis), info.sure))

    # x[...] 이 유닛만 고르면 선에 남기고, 다른 축을 고르면 블록을 둔다. 텐서로 고르는 것은 다루지 않는다(False)
    def pick(self, x, idx, o) -> bool:
        idx = idx if isinstance(idx, tuple) else (idx,)
        if any(isinstance(i, (bool, list, torch.Tensor)) or not (i is None or i is Ellipsis or isinstance(i, (int, slice))) for i in idx):
            return False
        nd, real = x.dim(), sum(1 for i in idx if i is not None and i is not Ellipsis)
        full = []
        for i in idx:
            full.extend([slice(None)] * (nd - real) if i is Ellipsis else [i])
        full.extend([slice(None)] * (nd - sum(1 for i in full if i is not None)))
        info = self.find(x)
        segs, axis, at, new, rest = info.segs, None, 0, 0, []
        for i in full:
            if i is None:
                new += 1
                continue
            whole = isinstance(i, slice) and i.indices(x.shape[at]) == (0, x.shape[at], 1)
            if at == info.axis:
                if isinstance(i, slice):
                    a, b, step = i.indices(x.shape[at])
                    if step != 1:
                        return False
                    segs, axis = _cut(segs, a, max(a, b)), new
                    new += 1
                else:
                    segs = _cut(segs, i % x.shape[at], i % x.shape[at] + 1)
            else:
                if not whole:
                    rest.append((at, i))
                if isinstance(i, slice):
                    new += 1
            at += 1
        cut = _Info(segs, axis, info.sure)
        if not rest:
            self.put(o, cut)
            return True
        at, i = rest[0]
        shown = [("" if q == slice(None) else _index(q)) or ":" for q in full if q is not None]
        title = "last step" if len(rest) == 1 and i == -1 and at > 0 else f"[{', '.join(shown)}]"
        n = self.node("shape", title)
        self.feed(n, "", x, _Info(segs, info.axis, info.sure))
        if cut.axis is None or o.dim() < 2:
            n["outs"].append({"name": "", "w": 1, "shape": _shape(o, None)})
            self.put(o, _Info([(n["id"], 0, 0, 1)], None))
        else:
            self.emit(n, "", o, cut.axis, info.sure)
        if len(rest) == 1 and isinstance(i, slice) and i.start in (None, 0) and isinstance(i.stop, int) and i.stop < 0:
            n["trim"] = -i.stop
        n["a"], n["b"] = _shape(x, info.axis), n["outs"][0]["shape"]
        return True

    def reshape(self, name, x, o):
        title = {"view": "reshape", "view_as": "reshape", "reshape_as": "reshape"}.get(name, name)
        if id(x) in self.stacks:
            st = self.stacks[id(x)]
            if o.dim() == x.dim() - 1 and o.shape[-1] == x.shape[-1] * x.shape[-2] and o.shape[:-1] == x.shape[:-2]:
                self.put(o, _Info([s for t in st["items"] for s in self.find(t).segs], o.dim() - 1))
                return
        info = self.find(x)
        if o.shape == x.shape or (info.axis is None and o.numel() == x.numel() and o.shape[-1:] == (1,)):
            self.put(o, _Info(info.segs, info.axis if o.shape == x.shape else o.dim() - 1, info.sure))
            return
        # 값마다 하나뿐인 입력에 마지막 축을 새로 달면(mask.unsqueeze(-1)) 유닛 하나로 본다
        if name == "unsqueeze" and o.shape[-1] == 1 and o.shape[:-1] == x.shape and not info.sure:
            self.retag(x, None)
            self.put(o, _Info(self.find(x).segs, o.dim() - 1))
            return
        ax = info.axis
        if ax is not None:
            if ax == x.dim() - 1 and o.dim() >= 2 and o.shape[-1] == x.shape[-1]:
                self.put(o, _Info(info.segs, o.dim() - 1, info.sure))
                return
            if o.dim() > ax and o.shape[:ax + 1] == x.shape[:ax + 1] and ax > 0:
                self.put(o, _Info(info.segs, ax, info.sure))
                return
            # 크기 1 인 축만 빠지거나 생겼다
            if x.shape[ax] != 1 and [d for d in x.shape if d != 1] == [d for d in o.shape if d != 1]:
                nth = sum(1 for d in x.shape[:ax] if d != 1)
                self.put(o, _Info(info.segs, [i for i, d in enumerate(o.shape) if d != 1][nth], info.sure))
                return
            if x.shape[ax] == 1 and o.dim() == x.dim() - 1 and [d for i, d in enumerate(x.shape) if i != ax] == list(o.shape):
                self.put(o, _Info(info.segs, None, info.sure))
                return
        self.shaped(title, x, info, o, o.dim() - 1, False)

    def pad(self, x, o, amount):
        amount = tuple(amount) if isinstance(amount, (tuple, list)) else (amount, amount)
        pairs = [amount[i:i + 2] for i in range(0, len(amount), 2)]
        used = [p for p in pairs if any(p)]
        if len(used) == 1:
            a, b = used[0]
            text = f"pad 앞 {a}" if not b else f"pad 뒤 {b}" if not a else f"pad 양끝 {a}" if a == b else f"pad {a}, {b}"
        else:
            text = "pad"
        info = self.find(x)
        n = self.shaped(text, x, info, o, info.axis, info.sure)
        if len(used) == 1 and pairs[0] is not None and any(pairs[0]):
            n["pad"] = list(pairs[0])

    def concat(self, args, kwargs, o) -> bool:
        items = list(args[0] if args else kwargs["tensors"])
        dim = (args[1] if len(args) > 1 else kwargs.get("dim", kwargs.get("axis", 0))) % o.dim()
        if not any(self.known(t) for t in items):
            return False
        infos = [self.find(t) for t in items]
        for t, info in zip(items, infos):
            if info.axis != dim and not info.sure and o.dim() >= 2:
                self.retag(t, dim)
        infos = [self.find(t) for t in items]
        if o.dim() >= 2 and all(i.axis == dim for i in infos):
            self.put(o, _Info([s for i in infos for s in i.segs], dim))
            return True
        n = self.node("op", "concat")
        for t, info in zip(items, infos):
            self.feed(n, "", t, info)
        self.emit(n, "", o, infos[0].axis, infos[0].sure)
        n["sub"] = f"{', '.join(p['shape'] for p in n['ins'])} → {n['outs'][0]['shape']}"
        return True

    def stack(self, args, kwargs, o) -> bool:
        items = list(args[0] if args else kwargs["tensors"])
        dim = (args[1] if len(args) > 1 else kwargs.get("dim", 0)) % o.dim()
        infos = [self.find(t) for t in items]
        if dim == o.dim() - 1 and all(i.axis is None for i in infos):
            self.put(o, _Info([s for i in infos for s in i.segs], dim))
            return True
        if o.dim() >= 2 and dim == o.dim() - 2:
            self.stacks[id(o)] = {"items": items, "scope": self.scope}
            self.keep.append(o)
            return True
        n = self.node("op", "stack")
        for t, info in zip(items, infos):
            self.feed(n, "", t, info)
        ax = infos[0].axis
        self.emit(n, "", o, None if ax is None else ax + (dim <= ax), infos[0].sure)
        n["sub"] = f"{n['ins'][0]['shape']} → {n['outs'][0]['shape']}"
        return True

    def split(self, name, x, args, kwargs, outs) -> bool:
        dim = kwargs.get("dim", args[2] if len(args) > 2 and name != "unbind" else (args[1] if len(args) > 1 and name == "unbind" else 0)) % x.dim()
        info = self.find(x)
        if info.axis != dim:
            return False
        at = 0
        for t in outs:
            size = 1 if name == "unbind" else t.shape[dim]
            self.put(t, _Info(_cut(info.segs, at, at + size), None if name == "unbind" else dim, info.sure))
            at += size
        return True

    def reduce(self, name, x, args, kwargs, outs):
        info, o = self.find(x), outs[0]
        dims = kwargs.get("dim", kwargs.get("axis", args[1] if len(args) > 1 and not isinstance(args[1], torch.Tensor) else None))
        dims = list(range(x.dim())) if dims is None else [d % x.dim() for d in (dims if isinstance(dims, (tuple, list)) else [dims])]
        kept = o.dim() == x.dim()
        if info.axis is None or info.axis in dims:
            axis = (x.dim() - 1 if kept and x.dim() - 1 in dims else None)
            if axis is None and kept and info.axis is not None:
                axis = info.axis
        else:
            axis = info.axis if kept else info.axis - sum(1 for d in dims if d < info.axis)
        n = self.node("shape", name)
        self.feed(n, "", x, info)
        for j, t in enumerate(outs):
            self.emit(n, "" if j == 0 else "indices", t, axis if t.dim() >= 2 else None, info.sure)
        n["a"], n["b"] = n["ins"][0]["shape"], n["outs"][0]["shape"]

    def conv_func(self, name, x, args, kwargs, o):
        nd, transposed = CONVS[name]
        order = ["input", "weight", "bias", "stride", "padding"] + (["output_padding", "groups", "dilation"] if transposed else ["dilation", "groups"])
        a = {"bias": None, "stride": 1, "padding": 0, "dilation": 1, "groups": 1}
        a.update(zip(order, args))
        a.update(kwargs)
        w, b = a["weight"], a["bias"]
        din, dout = (w.shape[0], w.shape[1] * a["groups"]) if transposed else (w.shape[1] * a["groups"], w.shape[0])
        self.conv(x, o, tuple(w.shape[2:]), a["stride"], a["padding"], a["dilation"], a["groups"], din, dout, b is not None, nd, transposed,
                  params=w.numel() + (b.numel() if b is not None else 0))

    def calc(self, name, args, kwargs, live, fixed, o):
        sym = CALC[name]
        if len(live) == 2:
            n = self.node("calc", sym)
            pair = [live[1][1], live[0][1]] if name in REVERSED else [t for _, t in live]
        else:
            other = next((a for a in args if isinstance(a, (int, float)) and not isinstance(a, bool)), None)
            if fixed:
                label, right = self.const.get(id(fixed[0])) or "상수", _dims(fixed[0].shape) if fixed[0].dim() else ""
            else:
                label, right = (_num(other) if other is not None else ""), ""
            flip = name in REVERSED or (args and args[0] is not live[0][1] and sym in "−÷")
            n = self.node("op", f"{label} {sym}" if flip else f"{sym} {label}", right=right)
            pair = [live[0][1]]
            # x + x 처럼 같은 텐서 둘
            if len(args) > 1 and args[0] is args[1]:
                n["title"] = f"{sym} 자기 자신"
        infos = [self.find(t) for t in pair]
        for t, info in zip(pair, infos):
            self.feed(n, "", t, info)
        best = next((i for t, i in zip(pair, infos) if t.shape == o.shape), None)
        if best is None:
            best = next((i for t, i in zip(pair, infos) if t.dim() == o.dim() and i.axis is not None), _Info([], o.dim() - 1, False))
        self.emit(n, "", o, best.axis if o.dim() >= 2 else None, best.sure)

    def other(self, name, args, live, fixed, outs):
        title = {"__getitem__": "index", "scaled_dot_product_attention": "attention", "maximum": "max", "minimum": "min", "neg": "−x",
                 "bmm": "matmul", "mm": "matmul", "rmatmul": "matmul"}.get(name, name)
        names = [self.const[id(t)] for t in fixed if self.const.get(id(t))]
        if title == "matmul" and names:
            title, names = f"× {names[0]}", names[1:]
        nums = [f"{k}" for k in (a for a in args if isinstance(a, (int, float)) and not isinstance(a, bool))] if name in ("pow", "clamp", "roll") else []
        n = self.node("op", " ".join([title] + names + nums), eq=args[0] if name == "einsum" and args and isinstance(args[0], str) else None)
        seen = set()
        infos = []
        for _, t in live:
            if id(t) in seen:
                continue
            seen.add(id(t))
            infos.append((t, self.find(t)))
        for t, info in infos:
            self.feed(n, "", t, info)
        x, info = infos[0]
        for j, o in enumerate(outs):
            same = o.shape == x.shape
            self.emit(n, "" if len(outs) == 1 else f"[{j}]", o, info.axis if same else (o.dim() - 1 if o.dim() >= 2 else None), info.sure if same else False)
        a, b = [p["shape"] for p in n["ins"]], [p["shape"] for p in n["outs"]]
        if len(set(a + b)) > 1:
            n["sub"] = f"{', '.join(a)} → {', '.join(b)}"


def _cut(segs, a, b):
    out, off = [], 0
    for s, sg, s0, s1 in segs:
        lo, hi = max(a, off), min(b, off + s1 - s0)
        if lo < hi:
            out.append((s, sg, s0 + lo - off, s0 + hi - off))
        off += s1 - s0
    return out


def _index(i) -> str:
    if not isinstance(i, slice):
        return str(i)
    a, b = "" if i.start is None else i.start, "" if i.stop is None else i.stop
    return f"{a}:{b}" + ("" if i.step in (None, 1) else f":{i.step}")


# 모듈이 스스로 적어 둔 한 줄: extra_repr 을 직접 짰으면 그것, 아니면 docstring 첫 줄
def _describe(m: nn.Module) -> str:
    cls = type(m)
    text = ""
    if cls.extra_repr is not nn.Module.extra_repr:
        try:
            text = m.extra_repr()
        except Exception:
            text = ""
    if not text and cls.__doc__ and not cls.__module__.startswith("torch."):
        text = cls.__doc__.strip().splitlines()[0]
    return text.strip()


# 정리 --------------------------------------------------------------------------

# 아무 데로도 가지 않는 연산을 지운다(모양 계산, 쓰지 않은 값)
def _prune(nodes: dict, edges: list):
    while True:
        used = {e["s"] for e in edges}
        dead = {i for i, n in nodes.items() if i not in used and n["type"] not in ("gin", "gout")}
        if not dead:
            return
        for i in dead:
            del nodes[i]
        edges[:] = [e for e in edges if e["d"] not in dead]


# 앞에만 padding 을 두는 convolution 을 CausalConv 로 바꾼다
# - pad(앞) → Conv1d(padding 0)
# - Conv1d(padding p) → 뒤에서 p 칸 자르기
def _causal(nodes: dict, edges: list):
    ins, outs = {}, {}
    for e in edges:
        ins.setdefault(e["d"], []).append(e)
        outs.setdefault(e["s"], []).append(e)
    for n in list(nodes.values()):
        if n["type"] != "conv" or n["title"] != "Conv1d":
            continue
        cells = {c[0]: c for c in n["cells"]}
        before = ins.get(n["id"], [])
        p = nodes.get(before[0]["s"]) if len(before) == 1 else None
        if p and p.get("pad") and len(outs[p["id"]]) == 1 and cells["padding"][1] == "0":
            left, right = p["pad"]
            edges.remove(before[0])
            for e in ins.get(p["id"], []):
                e["d"] = n["id"]
            n["ins"], n["size"][0] = p["ins"], [n["size"][0][0] - left - right]
            del nodes[p["id"]]
            if left and not right:
                _mark_causal(n, left)
            else:
                cells["padding"][1:] = [f"양끝 {left}" if left == right else f"{left}, {right}", 0]
            continue
        after = outs.get(n["id"], [])
        q = nodes.get(after[0]["d"]) if len(after) == 1 else None
        need = (int(cells["kernel"][1]) - 1) * int(cells["dilation"][1])
        if q and q.get("trim") and str(q["trim"]) == cells["padding"][1] and q["trim"] == need and q["scope"] == n["scope"]:
            edges.remove(after[0])
            for e in edges:
                if e["s"] == q["id"]:
                    e["s"] = n["id"]
            n["outs"], n["size"][1] = q["outs"], [n["size"][1][0] - q["trim"]]
            del nodes[q["id"]]
            _mark_causal(n, q["trim"])


def _mark_causal(n: dict, left: int):
    n["type"], n["title"] = "causal", "CausalConv"
    for c in n["cells"]:
        if c[0] == "padding":
            c[1:] = [f"앞 {left}", 0]


# 들어온 유닛을 그대로 내보내는 노드(묶음의 입력, 출력)를 지우고 앞뒤를 바로 잇는다
def _bypass(nodes: dict, edges: list, pid: int):
    new = []
    for a in (e for e in edges if e["d"] == pid):
        for b in (e for e in edges if e["s"] == pid and e["sg"] == a["dg"]):
            lo, hi = max(a["d0"], b["s0"]), min(a["d1"], b["s1"])
            if lo < hi:
                new.append({"s": a["s"], "sg": a["sg"], "s0": a["s0"] + lo - a["d0"], "s1": a["s0"] + hi - a["d0"],
                            "d": b["d"], "dg": b["dg"], "d0": b["d0"] + lo - b["s0"], "d1": b["d0"] + hi - b["s0"]})
    edges[:] = [e for e in edges if e["s"] != pid and e["d"] != pid] + new
    del nodes[pid]


# 층이나 묶음 하나만 감싼 묶음은 테두리를 없앤다. 직접 짠 모듈이 연산 하나를 감쌌으면 이름을 보이려고 남긴다
def _dissolve(nodes: dict, edges: list, groups: dict):
    layers = {"linear", "conv", "causal", "tconv", "emb", "rnn", "attn", "norm", "act", "drop"}
    changed = True
    while changed:
        changed = False
        for path, g in list(groups.items()):
            if g["parent"] is None:
                continue
            inner = [n for n in nodes.values() if n["scope"] == path and n["type"] not in ("gin", "gout")]
            kids = [p for p, c in groups.items() if c["parent"] == path]
            if len(inner) + len(kids) > 1 or (inner and g["own"] and inner[0]["type"] not in layers and not inner[0].get("trim")):
                continue
            for n in inner:
                n["scope"] = g["parent"]
                n["path"] = n.get("path") or path
                n.setdefault("params", g["params"])
            for k in kids:
                groups[k]["parent"] = g["parent"]
                # Sequential 하나를 감싼 모듈은 감싼 모듈의 이름을 남긴다
                if groups[k]["container"] and not g["container"]:
                    groups[k].update(cls=g["cls"], name=g["name"], container=False)
            for side in ("gin", "gout"):
                if g[side] in nodes:
                    _bypass(nodes, edges, g[side])
            del groups[path]
            changed = True
            break


# 공개 함수 ------------------------------------------------------------------------

# torch 층 하나짜리 모델도 입력과 출력이 있는 도면이 되게 한 겹 감싼다
class _Wrap(nn.Module):
    def __init__(self, inner: nn.Module):
        super().__init__()
        self.add_module(type(inner).__name__, inner)
        self._nn_inner = inner

    def forward(self, *args, **kwargs):
        return self._nn_inner(*args, **kwargs)


def trace(model: nn.Module, *inputs, name: str = "", note: str = "", **kwinputs) -> dict:
    """model(*inputs) 를 한 번 실행해 도면을 돌려준다. 모델 출력은 버린다."""
    outer = _Wrap(model) if _Tracer.is_leaf(model) else model
    tr = _Tracer(outer)
    handles, modes = [], [(m, m.training) for m in outer.modules()]
    for m in outer.modules():
        handles.append(m.register_forward_pre_hook(tr.before, with_kwargs=True))
        handles.append(m.register_forward_hook(tr.after, with_kwargs=True))
    fast = torch.backends.mha.get_fastpath_enabled()
    torch.backends.mha.set_fastpath_enabled(False)      # 켜 두면 TransformerEncoderLayer 가 속의 층을 부르지 않는다
    outer.eval()
    try:
        with torch.no_grad(), _Mode(tr):
            outer(*inputs, **kwinputs)
    finally:
        torch.backends.mha.set_fastpath_enabled(fast)
        for h in handles:
            h.remove()
        for m, mode in modes:
            m.training = mode

    nodes, edges, groups = {n["id"]: n for n in tr.nodes}, tr.edges, tr.groups
    _prune(nodes, edges)
    _causal(nodes, edges)
    _dissolve(nodes, edges, groups)
    _causal(nodes, edges)
    _dissolve(nodes, edges, groups)
    root = next(p for p, g in groups.items() if g["parent"] is None)
    for n in nodes.values():
        n.pop("pad", None), n.pop("trim", None)
    for w in dict.fromkeys(tr.warnings):
        print(f"[nn_record 경고] {w}")
    return {
        "v": VERSION, "name": name or type(model).__name__, "note": note, "model": type(model).__name__,
        "params": sum(p.numel() for p in model.parameters()), "root": root, "groups": groups,
        "nodes": sorted(nodes.values(), key=lambda n: n["id"]), "edges": edges,
    }


def record(model: nn.Module, *inputs, name: str = "", note: str = "", root: str | Path = ".", **kwinputs) -> Path:
    """도면을 <root>/nnview/<name>.json 에 쓰고 그 경로를 돌려준다."""
    d = trace(model, *inputs, name=name, note=note, **kwinputs)
    folder = Path(root) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (re.sub(r'[\\/:*?"<>|\s]+', "-", d["name"]).strip("-.") + ".json")
    one = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    # 노드와 연결을 한 줄에 하나씩 써서 git 에서 바뀐 곳이 보이게 한다
    rows = [f'"{k}":{one(v)}' for k, v in d.items() if k not in ("groups", "nodes", "edges")]
    rows.append('"groups":{\n' + ",\n".join(f" {one(k)}:{one(v)}" for k, v in d["groups"].items()) + "}")
    rows += [f'"{k}":[\n' + ",\n".join(" " + one(v) for v in d[k]) + "]" for k in ("nodes", "edges")]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("{" + ",\n".join(rows) + "}\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return path
