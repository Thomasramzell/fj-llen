// CDLOD terrain: one shared grid mesh, displaced and geomorphed per node.
// Heights come from RG8 textures holding little-endian uint16 samples.
shader_type spatial;
render_mode cull_back;

// Position the LOD is computed from (the player camera, also during shadow passes).
global uniform vec3 terrain_lod_camera;

uniform sampler2D heightmap : filter_nearest, repeat_disable;
uniform ivec2 texel_offset;      // node's first texel inside its tile
uniform vec2 node_origin;        // world XZ of the node's south-west corner
uniform float spacing = 1.0;     // metres per texel at this level
uniform vec2 morph_range = vec2(100.0, 200.0);  // start, end distance in metres
uniform float height_offset = 200.0;
uniform float height_step = 0.02;
uniform int tile_quads = 512;
uniform int debug_level = -1;    // >= 0: tint by LOD level (F4 in the game)

varying float v_height;

float height_texel(ivec2 t) {
	t = clamp(t, ivec2(0), ivec2(tile_quads));
	vec2 rg = round(texelFetch(heightmap, t, 0).rg * 255.0);
	return height_offset + (rg.r + rg.g * 256.0) * height_step;
}

float height_at(vec2 g) {
	vec2 t = vec2(texel_offset) + g;
	ivec2 i = ivec2(floor(t));
	vec2 f = t - vec2(i);
	float h00 = height_texel(i);
	float h10 = height_texel(i + ivec2(1, 0));
	float h01 = height_texel(i + ivec2(0, 1));
	float h11 = height_texel(i + ivec2(1, 1));
	return mix(mix(h00, h10, f.x), mix(h01, h11, f.x), f.y);
}

vec2 to_world(vec2 g) {
	// Grid +x = east = world +X; grid +y = north = world -Z.
	return node_origin + vec2(g.x, -g.y) * spacing;
}

void vertex() {
	vec2 g = VERTEX.xz;
	vec2 w = to_world(g);
	float h = height_at(g);
	float d = distance(terrain_lod_camera, vec3(w.x, h, w.y));
	float morph = clamp((d - morph_range.x) / (morph_range.y - morph_range.x), 0.0, 1.0);
	// Collapse odd vertices onto their even neighbour as the coarser level takes over.
	vec2 gm = g - fract(g * 0.5) * 2.0 * morph;
	w = to_world(gm);
	h = height_at(gm);

	float hw = height_at(gm - vec2(1.0, 0.0));
	float he = height_at(gm + vec2(1.0, 0.0));
	float hs = height_at(gm - vec2(0.0, 1.0));
	float hn = height_at(gm + vec2(0.0, 1.0));
	float dhdx = (he - hw) / (2.0 * spacing);
	float dhdz = -(hn - hs) / (2.0 * spacing);
	NORMAL = normalize(vec3(-dhdx, 1.0, -dhdz));
	VERTEX = vec3(w.x, h, w.y);
	v_height = h;
}

void fragment() {
	// Placeholder shading until the snow shader (milestone step 4).
	vec3 world_n = (INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz;
	float slope = 1.0 - world_n.y;
	vec3 snow = vec3(0.80, 0.82, 0.86);
	vec3 rock = vec3(0.42, 0.42, 0.44);
	vec3 low = vec3(0.70, 0.74, 0.76);
	vec3 base = mix(low, snow, smoothstep(450.0, 800.0, v_height));
	ALBEDO = mix(base, rock, smoothstep(0.25, 0.45, slope));
	ROUGHNESS = 0.85;
	if (debug_level >= 0) {
		vec3 tints[7] = vec3[](vec3(1, 0.3, 0.3), vec3(1, 0.7, 0.2), vec3(1, 1, 0.3),
			vec3(0.4, 1, 0.4), vec3(0.3, 0.8, 1), vec3(0.5, 0.4, 1), vec3(1, 0.4, 1));
		ALBEDO *= tints[debug_level % 7];
	}
}
