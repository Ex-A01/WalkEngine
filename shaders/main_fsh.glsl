#version 330 core

in vec3 v_color;
in vec2 v_uv0;
in vec2 v_uv1;
in vec2 v_uv2;

out vec4 f_color;

// Les 3 textures max demandées
uniform sampler2D u_texture0; // Texture principale (Diffuse)
uniform sampler2D u_texture1; // Lightmap ou Overlay 1
uniform sampler2D u_texture2; // Overlay 2 / Effet spécial

uniform bool u_use_textures;

void main() {
    vec4 final_color = vec4(v_color, 1.0);

    if (u_use_textures) {
        vec4 tex0 = texture(u_texture0, v_uv0);
        vec4 tex1 = texture(u_texture1, v_uv1);
        vec4 tex2 = texture(u_texture2, v_uv2);

        // --- ALPHA CLIPPING (Vital pour les Billboards PS1) ---
        // Si le pixel du sprite a un alpha inférieur à 0.5, on ne le dessine pas.
        // Évite l'effet de bordure moche autour des sprites.
        if (tex0.a < 0.5) {
            discard;
        }

        // Combinaison basique : Diffuse * Lightmap * CouleurVertex
        // Vous pourrez ajuster l'influence de tex2 selon vos besoins.
        final_color = tex0 * tex1 * vec4(v_color, 1.0);
    }

    f_color = final_color;
}