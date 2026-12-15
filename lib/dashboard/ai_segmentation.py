"""Local BiRefNet ONNX execution in the shared existing background/scene runtime."""
import sys


def remove(model,source,target,threads=4):
    import numpy as np
    import onnxruntime as ort
    from PIL import Image,ImageChops,ImageOps
    with Image.open(source) as image:rgba=ImageOps.exif_transpose(image).convert('RGBA')
    image=rgba.convert('RGB').resize((1024,1024),Image.Resampling.LANCZOS)
    values=np.asarray(image,dtype=np.float32)/255
    values=(values-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
    options=ort.SessionOptions();options.intra_op_num_threads=int(threads);options.inter_op_num_threads=1
    session=ort.InferenceSession(model,sess_options=options,providers=['CPUExecutionProvider'])
    result=session.run(None,{session.get_inputs()[0].name:values.transpose(2,0,1)[None]})[-1]
    logits=np.asarray(result)[0,0];mask=1/(1+np.exp(-np.clip(logits,-80,80)))
    alpha=Image.fromarray((mask*255).astype('uint8')).resize(rgba.size,Image.Resampling.LANCZOS)
    rgba.putalpha(ImageChops.multiply(rgba.getchannel('A'),alpha));rgba.save(target)


if __name__=='__main__':remove(*sys.argv[1:])
