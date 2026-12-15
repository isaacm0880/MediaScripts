"""Explicit manual aligned-face restoration; no implicit face model downloads."""
import sys


def restore(model,source,target,box,blend,threads):
    import numpy as np
    import onnxruntime as ort
    from PIL import Image,ImageFilter,ImageOps
    values=[int(v) for v in box.split(',')]
    if len(values)!=4:raise ValueError('Face crop must be x,y,width,height')
    x,y,w,h=values;blend=float(blend)
    with Image.open(source) as image:original=ImageOps.exif_transpose(image).convert('RGBA')
    if min(x,y)<0 or min(w,h)<32 or x+w>original.width or y+h>original.height or not 0<=blend<=1:raise ValueError('Face crop/strength is outside the image')
    crop=original.crop((x,y,x+w,y+h)).convert('RGB').resize((512,512),Image.Resampling.LANCZOS)
    tensor=(np.asarray(crop,dtype=np.float32)/127.5-1).transpose(2,0,1)[None]
    options=ort.SessionOptions();options.intra_op_num_threads=int(threads);options.inter_op_num_threads=1
    session=ort.InferenceSession(model,sess_options=options,providers=['CPUExecutionProvider']);input=session.get_inputs()[0]
    if input.shape[-2:] not in ([512,512],['height','width']):raise ValueError('Unexpected face-model input shape')
    outputs=session.run(None,{input.name:tensor});pixels=np.asarray(outputs[0])
    if pixels.shape!=(1,3,512,512):raise ValueError('Unexpected face-model output')
    restored=Image.fromarray(np.clip((pixels[0].transpose(1,2,0)+1)*127.5,0,255).astype('uint8')).resize((w,h),Image.Resampling.LANCZOS)
    mask=Image.new('L',(w,h),round(255*blend));border=max(1,round(min(w,h)*.05))
    from PIL import ImageDraw
    ImageDraw.Draw(mask).rectangle((0,0,w-1,h-1),outline=0,width=border);mask=mask.filter(ImageFilter.GaussianBlur(border))
    rgb=original.convert('RGB');rgb.paste(restored,(x,y),mask);rgb.putalpha(original.getchannel('A'));rgb.save(target)


if __name__=='__main__':restore(*sys.argv[1:])
