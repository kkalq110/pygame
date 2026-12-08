#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
uniform mat3 p3d_NormalMatrix;
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec2 p3d_MultiTexCoord0;
out vec3 local_pos;
out vec3 eye_pos;
out vec3 eye_normal;
out vec2 uv;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    local_pos = p3d_Vertex.xyz;
    eye_pos = (p3d_ModelViewMatrix * p3d_Vertex).xyz;
    eye_normal = p3d_NormalMatrix * p3d_Normal;
    uv = p3d_MultiTexCoord0;
}
