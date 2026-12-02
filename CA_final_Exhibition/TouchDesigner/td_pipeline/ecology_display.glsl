layout(location=0) out vec4 fragColor;
uniform vec4 uView; // age scale, history opacity, grid opacity, grid show
uniform vec4 uBackground;
void main() {
    ivec2 size=textureSize(sTD2DInputs[0],0);
    vec2 cell=vUV.st*vec2(size);
    ivec2 p=clamp(ivec2(cell),ivec2(0),size-1);
    vec4 state=texelFetch(sTD2DInputs[0],p,0);
    vec4 history=texelFetch(sTD2DInputs[1],p,0);
    bool live=state.r>0.5;
    float age=live?state.g:history.r;
    float opacity=live?1.0:clamp(history.g*uView.y,0.0,1.0);
    vec3 ink=texture(sTD2DInputs[2],vec2(clamp(age/max(uView.x,1.0),0.0,1.0),0.5)).rgb;
    vec3 color=mix(uBackground.rgb,ink,opacity);
    if(uView.w>0.5) {
        vec2 edge=min(fract(cell),1.0-fract(cell));
        float line=1.0-smoothstep(0.0,0.12,min(edge.x,edge.y));
        color=mix(color,vec3(0.45),line*uView.z);
    }
    fragColor=TDOutputSwizzle(vec4(color,1.0));
}
