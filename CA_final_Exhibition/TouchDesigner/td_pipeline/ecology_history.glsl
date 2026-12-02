layout(location=0) out vec4 fragColor;
uniform vec4 uHistory; // inject, retain, unused, unused
void main() {
    ivec2 p=ivec2(gl_FragCoord.xy);
    vec4 old=texelFetch(sTD2DInputs[0],p,0);
    vec4 state=texelFetch(sTD2DInputs[1],p,0);
    if(old.b==state.b) {fragColor=TDOutputSwizzle(old); return;}
    float intensity=old.g*(uHistory.x>0.5 ? uHistory.y : 1.0);
    float age=old.r;
    if(state.r>0.5) {age=state.g; intensity=1.0;}
    // Store age and opacity separately; editing the palette recolors all history.
    fragColor=TDOutputSwizzle(vec4(age,intensity,state.b,1.0));
}
