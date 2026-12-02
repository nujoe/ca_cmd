layout(location=0) out vec4 fragColor;
uniform vec4 uClock; // operation, advance, inject, copies
uniform vec4 uRule;  // birth mask, survival mask, sequence, unused

int alive(ivec2 p, ivec2 size) {
    if (any(lessThanEqual(p,ivec2(0))) || any(greaterThanEqual(p,size-1))) return 0;
    return texelFetch(sTD2DInputs[0],p,0).r > 0.5 ? 1 : 0;
}
void main() {
    ivec2 size=textureSize(sTD2DInputs[0],0);
    ivec2 p=ivec2(gl_FragCoord.xy);
    vec4 old=texelFetch(sTD2DInputs[0],p,0);
    if (old.b==uClock.x) {fragColor=TDOutputSwizzle(old); return;}
    bool live=old.r>0.5;
    float age=old.g;
    if (uClock.y>0.5) {
        int neighbors=0;
        for(int y=-1;y<=1;y++) for(int x=-1;x<=1;x++)
            if(x!=0 || y!=0) neighbors+=alive(p+ivec2(x,y),size);
        int mask=int(live ? uRule.y : uRule.x);
        bool next=(mask & (1<<neighbors))!=0;
        age=next ? (live ? min(age+1.0,65535.0) : 0.0) : 0.0;
        live=next;
    }
    if (uClock.z>0.5) {
        int sequence=int(uRule.z);
        for(int i=0;i<8;i++) {
            if(i>=int(uClock.w)) break;
            ivec2 origin=ivec2(1+(sequence*73+i*137)%(size.x-37),
                              1+(sequence*151+i*83)%(size.y-37));
            ivec2 q=p-origin;
            if(all(greaterThanEqual(q,ivec2(0))) && all(lessThan(q,ivec2(36)))) {
                if(texelFetch(sTD2DInputs[1],q,0).r>0.5 && !live) {live=true; age=0.0;}
            }
        }
    }
    if(any(lessThanEqual(p,ivec2(0))) || any(greaterThanEqual(p,size-1))) {live=false;age=0.0;}
    fragColor=TDOutputSwizzle(vec4(live?1.0:0.0,age,uClock.x,1.0));
}
