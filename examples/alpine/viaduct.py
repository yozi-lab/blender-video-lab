"""Meter-scale skew viaduct. All layers share one arch profile and spring line."""
from dataclasses import dataclass
from math import pi, cos, sin, sqrt, isfinite
from random import Random


@dataclass(frozen=True)
class Bridge:
    start: float = 50.
    spans: int = 13
    span: float = 10.05
    radius: float = 4.31
    width: float = 5.08
    top: float = -.70
    crown: float = -1.22
    skew: float = .91
    base: float = -24.

    def __post_init__(self):
        if (type(self.spans) is not int or not 1 <= self.spans <= 64
                or not all(isfinite(v) for v in vars(self).values())
                or self.radius < 1 or self.radius * 2 + 1 >= self.span
                or self.width <= .25 or self.top-self.crown < .48
                or self.base >= self.spring-.6):
            raise ValueError('检查拱跨、拱圈余量、桥宽与桥面标高')

    @property
    def spring(self):
        return self.crown - self.radius

    def center(self, i):
        return self.start + (i+.5)*self.span

    def lift(self, kind, upper_z):
        """Only the lower belt follows the new arch. The safety rail stays exposed."""
        if kind in ('Ice on spring ledge','Icicles') or (kind == 'Ledge' and upper_z < -1):
            return 1.63 + self.top
        return 0.

    def opening(self, z):
        return sqrt(max(0., self.radius**2 - max(0., z-self.spring)**2))


def pieces(b):
    """Yield closed skew prisms, first face in x/z, then its corresponding far face."""
    rng = Random(377)
    near, far = -b.width/2, b.width/2

    def prism(polygon, lo=near, hi=far):
        return tuple((x-b.skew*(y-near),y,z) for y in (lo,hi) for x,z in polygon)

    def quad(l,r,z,t):
        return [(l,z),(r,z),(r,t),(l,t)]

    def course(z,t,l0,r0,l1,r1):
        length = min(r0-l0, r1-l1)
        if length < .06:
            return
        count = max(1,round(length/rng.uniform(.48,.83)))
        for j in range(count):
            a, c = j/count,(j+1)/count
            yield 'face', prism([(l0+a*(r0-l0)+.007,z+.005),
                                 (l0+c*(r0-l0)-.007,z+.005),
                                 (l1+c*(r1-l1)-.007,t-.005),
                                 (l1+a*(r1-l1)+.007,t-.005)],
                                near-rng.uniform(.045,.078),near+.025)

    half = b.span/2-b.radius
    for j in range(b.spans+1):
        x = b.start + j*b.span
        yield 'pier',prism(quad(x-half,x+half,b.base,b.spring))
        yield 'spring',prism(quad(x-half-.13,x+half+.13,b.spring-.39,b.spring),near-.17,far+.17)
        z=b.spring-.39
        while z>b.base+.34:
            h=rng.uniform(.25,.34)
            yield from course(z-h,z,x-half,x+half,x-half,x+half)
            z-=h
        # Each pier carries half of each adjacent spandrel.
        z=b.spring
        while z<b.top-.001:
            t=min(z+rng.uniform(.23,.30),b.top)
            if b.top-t < .1:
                t=b.top
            a=b.span/2-b.opening(z)-.16
            c=b.span/2-b.opening(t)-.16
            yield from course(z,t,x-a if j else x-half,x+a if j<b.spans else x+half,
                              x-c if j else x-half,x+c if j<b.spans else x+half)
            z=t
        yield 'support',prism(quad(x-half,x+half,b.spring,b.top))

    for j in range(b.spans):
        x=b.center(j)
        def arc(a,r):
            return x+r*cos(a),b.spring+r*sin(a)
        for k in range(36):
            lo,hi=k*pi/36,(k+1)*pi/36
            p,q=arc(lo,b.radius),arc(hi,b.radius)
            yield 'vault',prism([p,q,(q[0],b.top),(p[0],b.top)])
            # Dressed voussoirs run through the barrel. Narrow joints expose the mortar.
            inner=b.radius-.095
            outer=b.radius+rng.uniform(.365,.407)
            a,c=lo+.0014,hi-.0014
            yield 'ring',prism([arc(a,inner),arc(c,inner),arc(c,outer),arc(a,outer)],
                               near-rng.uniform(.12,.15),far+.08)


def flake_factor(radius, depth, lens):
    """Upper bound on one particle radius, 0.55% of a 36 mm film gate."""
    return min(1., .0055*36*depth/(radius*lens))
