"""Replace original hashed choices with measured R-distribution parameters.

The original drawing functions and their composition order are unchanged.
No CA, hash, ID, RNG, G/B, or time is used by seed_from_histogram.
"""
import math
import original_glyph_library as old

BASE_NAMES=['꺾쇠','Z 경로','가로획 사각틀','열린 사각틀','교차 꺾임','십자 + 원','원 + 세로획','계단','X + 세로획','오각 프레임','위아래 가로획','대각 사각틀','대각 연쇄','3단 가로획','이중 원','안쪽 굽힘']
SYMMETRY_NAMES=['원형','좌우 반전','상하 반전','180° 회전','90° 회전','270° 회전','대각 전치','반대 대각 전치']
HOLE_NAMES=['중앙 1칸','중앙 가로 3칸','중앙 세로 3칸','중앙 2×2칸']

def draw_parameters(params, *, layers=None):
    """Exact original generate_seed composition, with external choices."""
    base,stroke,hole,sym=(params[k] for k in ('base','stroke','hole','symmetry'))
    grid=old._base_structure(base,1+stroke%3)
    if layers is not None: layers.append(old._copy(grid))
    if stroke in {2,5,7}:
        grid=old._dilate(grid,1)
    if layers is not None: layers.append(old._copy(grid))
    grid=old._remove_hole(grid,hole)
    if layers is not None: layers.append(old._copy(grid))
    grid=old._symmetry(grid,sym)
    if layers is not None: layers.append(old._copy(grid))
    kind,offset=params['accent_kind'],params['accent_offset']
    if kind==0:
        old._line(grid,9,9+offset,26,9+offset,1)
    elif kind==1:
        old._line(grid,9+offset,9,9+offset,26,1)
    else:
        old._line(grid,10,25,18,10+offset,1)
    for index in range(36):
        for border in range(3):
            grid[border][index]=grid[35-border][index]=0
            grid[index][border]=grid[index][35-border]=0
    return grid

def parameters_from_histogram(h):
    if not isinstance(h,list) or len(h)!=256 or not all(type(n) is int and n>=0 for n in h):
        raise ValueError('256 nonnegative integer counts required')
    total=sum(h)
    if not total:
        raise ValueError('Empty R distribution')
    p=[n/total for n in h]
    mean=sum(r*n for r,n in enumerate(p))
    std=math.sqrt(sum(n*(r-mean)**2 for r,n in enumerate(p)))
    entropy=-sum(n*math.log2(n) for n in p if n)
    def q(fraction):
        s=0
        for r,n in enumerate(p):
            s+=n
            if s>=fraction-1e-12:
                return r
        return 255
    q10,q25,q50,q75,q90=[q(f) for f in (.1,.25,.5,.75,.9)]
    # Integer interval bins are visible, authored choices, not random hashes.
    base=q50//16
    # Distribution complexity chooses the historical stroke-variant index.
    # Historical variants are not a monotonic thickness scale; preserve that fact.
    stroke=min(7,int(entropy))
    # Mass below the global mean describes distribution balance, not body position.
    below=sum(n for r,n in enumerate(p) if r<mean)
    hole=min(3,int(below*4))
    # Fine position inside each 16-level R interval supplies an 8-way transform.
    # This is an authored numeric code, not an inferred spatial body orientation.
    symmetry=min(7,int((mean%16)//2))
    masses=[sum(p[:85]),sum(p[85:171]),sum(p[171:])]
    accent_kind=max(range(3),key=lambda i:masses[i])
    bins=5 if accent_kind==2 else 7
    accent_offset=min(bins-1,int((q90-q10)*bins/256))
    return {'base':base,'stroke':stroke,'hole':hole,'symmetry':symmetry,
            'accent_kind':accent_kind,'accent_offset':accent_offset,
            'measurements':{'total':total,'mean':mean,'std':std,'entropy':entropy,'fine_mean':mean%16,'q10':q10,'q25':q25,'q50':q50,'q75':q75,'q90':q90,'below_mean_mass':below,'range_masses':masses}}

def seed_from_histogram(h, *, layers=None):
    params=parameters_from_histogram(h)
    return draw_parameters(params,layers=layers),params
