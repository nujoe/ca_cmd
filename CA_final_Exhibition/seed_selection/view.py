"""Borderless binary atlas and an exact six-times seed enlargement."""
import numpy as np


def background(seeds):
    if np.shape(seeds)!=(1024,36,36):
        raise ValueError('Expected the 1024 seed library')
    image=np.full((720,1280,4),255,np.uint8)
    pick=np.arange(20)*36//20
    for i,seed in enumerate(seeds):
        row,col=divmod(i,32)
        gray=255-np.asarray(seed,np.uint8)[pick[:,None],pick[None,:]]*255
        image[9+row*22:29+row*22,9+col*22:29+col*22,:3]=gray[:,:,None]
    return image


def render(seeds,index,confirmed=True,selected_seed=None,base=None,birth=(),survival=()):
    if index is not None and (type(index) is not int or not 0<=index<1024):
        raise ValueError('Library index must be in 0..1023')
    seed=np.asarray(selected_seed if selected_seed is not None else seeds[index],np.uint8)
    if seed.shape!=(36,36) or not np.isin(seed,[0,1]).all():
        raise ValueError('Selected seed must be binary 36x36')
    image=background(seeds) if base is None else base.copy()
    gray=np.repeat(np.repeat(255-seed*255,6,0),6,1)
    image[336:552,744:960,:3]=gray[:,:,None]
    image[224:225,744:1248,:3]=0
    if index is not None:
        x=744+int((index+.5)*504/1024)
        image[219:231,x:x+2,:3]=0
    for y,counts in [(448,birth),(538,survival)]:
        for i in range(9):
            image[y:y+8,1016+i*18:1024+i*18,:3]=0 if i in counts else 210
    if confirmed and index is not None:
        row,col=divmod(index,32)
        tile=image[9+row*22:29+row*22,9+col*22:29+col*22,:3]
        tile[:]=255-tile
    return image
