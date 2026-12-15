"""CPU RRDBNet inference for official Real-ESRGAN 6B weights.

Architecture follows BasicSR/Real-ESRGAN (Xintao Wang, BSD-3-Clause).
See docs/third-party/BasicSR-LICENSE.txt. No runtime model downloader is used.
"""
import sys


def restore(model,source,target,tile,threads):
    import numpy as np
    import torch
    from torch import nn
    from torch.nn import functional as F
    from PIL import Image
    torch.set_num_threads(int(threads))
    class Dense(nn.Module):
        def __init__(self):
            super().__init__()
            for i in range(1,6):setattr(self,'conv'+str(i),nn.Conv2d(64+(i-1)*32,32 if i<5 else 64,3,1,1))
        def forward(self,x):
            states=[x]
            for i in range(1,5):states.append(F.leaky_relu(getattr(self,'conv'+str(i))(torch.cat(states,1)),.2))
            return x+.2*self.conv5(torch.cat(states,1))
    class RRDB(nn.Module):
        def __init__(self):super().__init__();self.rdb1=Dense();self.rdb2=Dense();self.rdb3=Dense()
        def forward(self,x):return x+.2*self.rdb3(self.rdb2(self.rdb1(x)))
    class Network(nn.Module):
        def __init__(self):
            super().__init__();self.conv_first=nn.Conv2d(3,64,3,1,1);self.body=nn.Sequential(*[RRDB() for _ in range(6)]);self.conv_body=nn.Conv2d(64,64,3,1,1);self.conv_up1=nn.Conv2d(64,64,3,1,1);self.conv_up2=nn.Conv2d(64,64,3,1,1);self.conv_hr=nn.Conv2d(64,64,3,1,1);self.conv_last=nn.Conv2d(64,3,3,1,1)
        def forward(self,x):
            first=self.conv_first(x);features=first+self.conv_body(self.body(first))
            features=F.leaky_relu(self.conv_up1(F.interpolate(features,scale_factor=2,mode='nearest')),.2)
            features=F.leaky_relu(self.conv_up2(F.interpolate(features,scale_factor=2,mode='nearest')),.2)
            return self.conv_last(F.leaky_relu(self.conv_hr(features),.2))
    package=torch.load(model,map_location='cpu',weights_only=True);network=Network().cpu().eval();network.load_state_dict(package.get('params_ema',package.get('params',package)),strict=True)
    with Image.open(source) as image:values=np.asarray(image.convert('RGB'),dtype=np.float32)/255
    height,width=values.shape[:2];tile=int(tile);border=10
    # Full output is the requested image, while activations are limited to tiles.
    result=np.empty((height*4,width*4,3),dtype=np.uint8)
    with torch.inference_mode():
        for y in range(0,height,tile):
            for x in range(0,width,tile):
                left=max(0,x-border);top=max(0,y-border);right=min(width,x+tile+border);bottom=min(height,y+tile+border)
                patch=torch.from_numpy(values[top:bottom,left:right].transpose(2,0,1).copy())[None]
                output=network(patch)[0].clamp(0,1).permute(1,2,0).numpy();w=min(tile,width-x);h=min(tile,height-y)
                pixels=output[(y-top)*4:(y-top+h)*4,(x-left)*4:(x-left+w)*4]
                result[y*4:(y+h)*4,x*4:(x+w)*4]=np.round(pixels*255).astype('uint8')
    Image.fromarray(result).save(target)


if __name__=='__main__':restore(*sys.argv[1:])
