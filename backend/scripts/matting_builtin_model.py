#!/usr/bin/env python3
"""R374: make the MediaPipe selfie segmentation models run on a PLAIN LiteRT (no custom op).

The models Google publishes use ONE MediaPipe custom op, `Convolution2DTransposeBias` (stride-2 transposed convolution with a bias). A plain LiteRT interpreter built without MediaPipe's custom-op registry
(the Lambda's) fails with "Encountered unresolved custom op". The op is exactly the builtin TRANSPOSE_CONV (version 3, which takes a bias as its 4th input): same weights layout [out, h, w, in], same SAME padding and
stride from the op's 12 custom option bytes (padding, stride_w, stride_h as int32). This script rewrites that one operator, nothing else (weights untouched), and checks the answers against the original.

  python scripts/matting_builtin_model.py IN.tflite OUT.tflite      # rewrite; verifies op set and max |difference| on random and structured frames
The result is a modified copy of the Apache-2.0 model (see lambdas/engine/assets/selfie/NOTICE.txt)."""
import struct
import sys

import numpy as np
from ai_edge_litert import schema_py_generated as S
from ai_edge_litert.interpreter import Interpreter
import flatbuffers

TRANSPOSE_CONV = 67


def rewrite(data: bytes) -> bytes:
    m = S.ModelT.InitFromObj(S.Model.GetRootAsModel(data, 0))
    sg = m.subgraphs[0]
    done = 0
    for op in sg.operators:
        code = m.operatorCodes[op.opcodeIndex]
        if code.customCode != b"Convolution2DTransposeBias":
            continue
        pad, sw, sh = struct.unpack("<3i", bytes(op.customOptions))
        assert pad in (1, 2), pad   # TfLitePadding: 1 SAME, 2 VALID
        x, w, b = (int(i) for i in op.inputs)   # (input, weights, bias), as the custom op's own order
        # the op's inputs are [input, weights, bias] in the file order seen on the MediaPipe models: input is the 4-D feature map, weights the 4-D kernel, bias the 1-D vector
        shapes = [list(sg.tensors[i].shape) for i in (x, w, b)]
        if len(shapes[1]) != 4 and len(shapes[0]) == 4:
            pass
        out = int(op.outputs[0])
        oshape = np.array(list(sg.tensors[out].shape), dtype=np.int32)
        buf = S.BufferT()
        buf.data = oshape.tobytes()
        m.buffers.append(buf)
        t = S.TensorT()
        t.name = b"transpose_conv/output_shape"
        t.shape = [4]
        t.type = S.TensorType.INT32
        t.buffer = len(m.buffers) - 1
        sg.tensors.append(t)
        op.inputs = [len(sg.tensors) - 1, w, x, b]   # builtin order: output_shape, weights, input, bias
        code.customCode = None
        code.builtinCode = TRANSPOSE_CONV
        code.deprecatedBuiltinCode = TRANSPOSE_CONV
        code.version = 3
        op.customOptions = None
        op.builtinOptionsType = S.BuiltinOptions.TransposeConvOptions
        o = S.TransposeConvOptionsT()
        o.padding = S.Padding.SAME if pad == 1 else S.Padding.VALID
        o.strideW, o.strideH = sw, sh
        op.builtinOptions = o
        done += 1
    assert done == 1, f"expected exactly one custom op, found {done}"
    fb = flatbuffers.Builder(1024)
    fb.Finish(m.Pack(fb), b"TFL3")
    return bytes(fb.Output())


def op_set(data: bytes) -> dict:
    m = S.Model.GetRootAsModel(data, 0)
    names = {v: k for k, v in vars(S.BuiltinOperator).items() if not k.startswith("_")}
    sg = m.Subgraphs(0)
    out: dict = {}
    for i in range(sg.OperatorsLength()):
        c = m.OperatorCodes(sg.Operators(i).OpcodeIndex())
        b = max(c.BuiltinCode(), c.DeprecatedBuiltinCode())
        n = c.CustomCode().decode() if b == 32 else names.get(b, str(b))
        out[n] = out.get(n, 0) + 1
    return out


def run(data: bytes, x: np.ndarray) -> np.ndarray:
    it = Interpreter(model_content=data)
    it.allocate_tensors()
    it.set_tensor(it.get_input_details()[0]["index"], x)
    it.invoke()
    return it.get_tensor(it.get_output_details()[0]["index"]).copy()


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    old = open(src, "rb").read()
    new = rewrite(old)
    open(dst, "wb").write(new)
    ops = op_set(new)
    assert not any(k[0].isupper() and k not in S.BuiltinOperator.__dict__ for k in ops), ops
    shape = Interpreter(model_content=old).get_input_details()[0]["shape"]
    rng = np.random.default_rng(7)
    worst = 0.0
    for i in range(12):
        x = rng.random(shape).astype(np.float32) if i % 2 else np.clip(rng.normal(0.5, 0.25, shape), 0, 1).astype(np.float32)
        worst = max(worst, float(np.abs(run(old, x) - run(new, x)).max()))
    print("ops", ops, "max_abs_diff", worst)
    assert worst < 1e-4
