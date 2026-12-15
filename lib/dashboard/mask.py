"""Run a trusted local U²-Net ONNX model without a download client."""

import sys
import os

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageChops, ImageOps


def remove(model, source, target):
    with Image.open(source) as image:
        rgba = ImageOps.exif_transpose(image).convert("RGBA")
    rgb = rgba.convert("RGB").resize((320, 320), Image.Resampling.BILINEAR)
    values = np.asarray(rgb, dtype=np.float32)
    values /= max(1.0, values.max())
    values -= np.array([0.485, 0.456, 0.406], dtype=np.float32)
    values /= np.array([0.229, 0.224, 0.225], dtype=np.float32)
    options=ort.SessionOptions()
    threads=int(os.getenv('MEDIA_AI_THREADS') or 0)
    if threads:options.intra_op_num_threads=max(1,min(16,threads));options.inter_op_num_threads=1
    session = ort.InferenceSession(model, sess_options=options, providers=["CPUExecutionProvider"])
    prediction = session.run(
        [session.get_outputs()[0].name],
        {session.get_inputs()[0].name: values.transpose(2, 0, 1)[None]},
    )
    mask = prediction[0][0, 0]
    mask = (mask - mask.min()) / max(float(np.ptp(mask)), 1e-7)
    alpha = Image.fromarray((255 * mask).astype("uint8")).resize(
        rgba.size, Image.Resampling.LANCZOS
    )
    rgba.putalpha(ImageChops.multiply(rgba.getchannel("A"), alpha))
    rgba.save(target)


if __name__ == "__main__":
    remove(*sys.argv[1:])
