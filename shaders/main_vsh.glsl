#version 330 core

// Entrées (provenant du VBO)
in vec3 in_vert;
in vec3 in_color;
in vec2 in_uv0;
in vec2 in_uv1;
in vec2 in_uv2;

// Sorties (vers le Fragment Shader)
out vec3 v_color;
out vec2 v_uv0;
out vec2 v_uv1;
out vec2 v_uv2;

// Matrices uniformes globales
uniform mat4 u_model;
uniform mat4 u_view;
uniform mat4 u_projection;

// Variables pour l'animation du vent
uniform float u_time;
uniform bool u_is_vegetation; // Activer le vent uniquement sur les arbres/herbe
uniform bool u_is_billboard;  // Activer le mode sprite 2D face caméra

void main() {
    v_color = in_color;
    v_uv0 = in_uv0;
    v_uv1 = in_uv1;
    v_uv2 = in_uv2;

    vec4 world_position;

    if (u_is_billboard) {
        // --- LOGIQUE BILLBOARD ---
        // On extrait la position de l'objet dans le monde
        vec3 object_int_world = vec3(u_model[3][0], u_model[3][1], u_model[3][2]);
        
        // On applique la vue de la caméra uniquement à la position centrale de l'objet
        vec4 view_space_pos = u_view * vec4(object_int_world, 1.0);
        
        // On ajoute les coordonnées locales du vertex directement en espace caméra
        // Cela annule toute rotation : le sprite fait face à l'écran
        view_space_pos.xy += in_vert.xy * vec2(u_model[0][0], u_model[1][1]); // Échelle globale
        
        gl_Position = u_projection * view_space_pos;
    } 
    else {
        // --- LOGIQUE MAILLAGE 3D STANDARD ---
        vec3 local_pos = in_vert;

        // --- ANIMATION DU VENT STYLE PS1 ---
        if (u_is_vegetation && local_pos.y > 0.2) { 
            // Plus le vertex est haut (y), plus il ondule
            float wave = sin(u_time * 3.0 + local_pos.x + local_pos.z) * 0.08;
            local_pos.x += wave * local_pos.y;
            local_pos.z += wave * local_pos.y;
        }

        world_position = u_model * vec4(local_pos, 1.0);
        
        // --- EFFET DE "JITTERING" PS1 (Optionnel, à la demande) ---
        // Pour un vrai rendu PS1, on pourrait "crantiser" gl_Position ici.
        
        gl_Position = u_projection * u_view * world_position;
    }
}